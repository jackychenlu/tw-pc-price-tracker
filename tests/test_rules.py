import hashlib
import hmac
import json
import threading
from dataclasses import replace
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
import yaml
from conftest import CONFIG, NOW, seen

from tw_pc_price_tracker import notifiers, rules
from tw_pc_price_tracker.config import parse
from tw_pc_price_tracker.models import AlertEvent, Alerts, TrackerError
from tw_pc_price_tracker.notifiers.file import File
from tw_pc_price_tracker.notifiers.webhook import Webhook, is_exposed
from tw_pc_price_tracker.storage import Store

WATCHLIST = parse(yaml.safe_load(CONFIG))[0]


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "p.db", create=True)
    yield s
    s.close()


@pytest.fixture
def after(store):
    """The rules that fire when the last observation comes in after the others."""

    def call(*observations, watchlist=WATCHLIST, **alerts):
        watchlist = replace(watchlist, alerts=replace(Alerts(drop_percent=5), **alerts))
        for o in observations:
            run = store.start_run("test", NOW)
            store.add(o, run)
        return [e.rule for e in rules.evaluate(watchlist, store, run, {observations[-1].item_id}, NOW)]

    return call


@pytest.mark.parametrize(("price", "fires"), [(8999, True), (9000, True), (9001, False)])
def test_target(after, price, fires):
    assert after(seen(price)) == (["target_reached"] if fires else [])


@pytest.mark.parametrize(("price", "fires"), [(19000, True), (19001, False), (21000, False)])
def test_drop_exactly_at_the_limit(after, price, fires):
    assert ("price_drop" in after(seen(20000, 5), seen(price))) == fires


def test_drop_is_measured_from_the_price_before(after):
    assert after(seen(20000, 9), seen(10000, 5), seen(9900)) == []


def test_drop_after_being_out_of_stock(after):
    assert after(seen(20000, 9), seen(None, 5), seen(15000)) == ["price_drop", "back_in_stock"]


def test_median_needs_three_prices(after):
    assert after(seen(20000, 9), seen(20000, 8), seen(15000), drop_baseline="median_7d") == []


def test_median(after):
    history = [seen(p, h) for p, h in ((99999, 24 * 8), (20000, 30), (30000, 20), (20000, 10))]
    assert after(*history, seen(19000), drop_baseline="median_7d") == ["price_drop"]


def test_median_leaves_out_the_new_price(after):
    assert after(seen(20000, 30), seen(20000, 20), seen(20000, 10), seen(19001), drop_baseline="median_30d") == []


@pytest.mark.parametrize("status", ["out_of_stock", "not_found"])
def test_back(after, status):
    assert after(seen(None, 5, status=status), seen(10000)) == ["back_in_stock"]


def test_not_back_when_it_was_never_away(after):
    assert after(seen(None, 5), seen(10000, 4, "coolpc"), seen(10000)) == []
    assert after(seen(10000, item="ram")) == []


def test_switched_off(after):
    off = {"target_reached": False, "drop_percent": 0, "back_in_stock": False}
    assert after(seen(20000, 9), seen(None, 5), seen(10), **off) == []


def test_prices_from_the_past_are_not_news(after):
    assert after(seen(10000, 1), seen(100, 5)) == []
    assert after(seen(100, 100, item="gpu")) == []


def test_build(after):
    others = [seen(1000, 2, item=i) for i in ("gpu", "ram", "board-a")]
    assert after(*others, seen(36000)) == ["build_under_budget"]
    assert after(seen(36001, -0.01)) == []


def test_incomplete_or_old_build(after):
    assert after(seen(100, item="ram")) == []
    old = [seen(1000, 100, item=i) for i in ("gpu", "cpu", "board-a")]
    assert after(*old, seen(100, -0.01, item="ram")) == []


# --- sending ----------------------------------------------------------------------------------------------------------


def event(hours=0, item="cpu"):
    return AlertEvent(
        "target_reached", "到價", {"event": "target_reached", "message": "到價"}, NOW + timedelta(hours=hours), item
    )


class Fake:
    name = "fake"

    def __init__(self, works=True):
        self.works, self.got = works, []

    def send(self, e):
        self.got.append(e)
        return self.works


def test_cooldown(store):
    target = Fake()
    for hours in (0, 23, 24):
        notifiers.dispatch(store, [event(hours)], [target], 24)
    notifiers.dispatch(store, [event(24, "gpu")], [target], 24)
    assert [(e.item_id, (e.created_at - NOW).seconds // 3600) for e in target.got] == [
        ("cpu", 0),
        ("cpu", 0),
        ("gpu", 0),
    ]
    rows = store.alerts(NOW + timedelta(hours=25), 7)
    assert [(r["suppressed"], r["delivered"]) for r in rows] == [(0, 1), (1, 0), (0, 1), (0, 1)]
    assert json.loads(rows[1]["payload_json"])["suppressed"] is True


def test_failed_delivery(store, capsys):
    notifiers.dispatch(store, [event()], [Fake(works=False)], 24)
    assert store.alerts(NOW, 7)[0]["delivered"] == 0
    assert "沒有送出" in capsys.readouterr().err
    notifiers.dispatch(store, [event(30)], [Fake(works=False), Fake()], 24)
    assert store.alerts(NOW + timedelta(hours=30), 7)[1]["delivered"] == 1


def test_file(tmp_path):
    target = File(tmp_path / "a.jsonl")
    assert target.send(event()) and target.send(event())
    assert [json.loads(x)["message"] for x in (tmp_path / "a.jsonl").read_text("utf-8").splitlines()] == ["到價"] * 2
    assert not File(tmp_path).send(event())


@pytest.fixture
def server():
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            s.got.append((dict(self.headers), self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(s.status)
            self.send_header("Location", f"http://127.0.0.1:{s.server_port}/other")
            self.end_headers()

        do_GET = do_POST

        def log_message(self, *args):
            pass

    s = HTTPServer(("127.0.0.1", 0), Handler)
    s.got, s.status = [], 204
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s
    s.shutdown()
    s.server_close()


def test_webhook(server):
    url = f"http://127.0.0.1:{server.server_port}/hook"
    assert Webhook(url, "made-up").send(event())
    headers, body = server.got[0]
    assert json.loads(body) == event().payload
    expected = hmac.new(b"made-up", body, hashlib.sha256).hexdigest()
    assert headers["X-Tw-Pc-Price-Signature"] == f"sha256={expected}"
    assert Webhook(url).send(event()) and "X-Tw-Pc-Price-Signature" not in server.got[1][0]
    for status in (500, 302, 307):
        server.status = status
        assert not Webhook(url).send(event())
    assert len(server.got) == 5
    assert not Webhook("http://127.0.0.1:9/").send(event())
    assert not Webhook("http://[bad").send(event())


def test_webhook_settings(monkeypatch, capsys):
    settings = {k: dict(v) for k, v in WATCHLIST.notifiers.items()}
    settings["webhook"]["enabled"] = settings["file"]["enabled"] = True
    watchlist = replace(WATCHLIST, notifiers=settings)
    monkeypatch.delenv("TW_PC_PRICE_WEBHOOK_URL", raising=False)
    with pytest.raises(TrackerError, match="TW_PC_PRICE_WEBHOOK_URL"):
        notifiers.enabled(watchlist)
    monkeypatch.setenv("TW_PC_PRICE_WEBHOOK_URL", "secret-value")
    with pytest.raises(TrackerError) as e:
        notifiers.enabled(watchlist)
    assert "secret-value" not in str(e.value)
    monkeypatch.setenv("TW_PC_PRICE_WEBHOOK_URL", "https://example.com/x")
    assert [n.name for n in notifiers.enabled(watchlist)] == ["console", "file", "webhook"]
    assert capsys.readouterr().err == ""
    monkeypatch.setenv("TW_PC_PRICE_WEBHOOK_URL", "http://example.com/secret-value")
    assert len(notifiers.enabled(watchlist)) == 3
    shown = capsys.readouterr().err
    assert "https" in shown and "secret-value" not in shown


@pytest.mark.parametrize(
    ("url", "exposed"),
    [
        ("http://example.com/x", True),
        ("HTTP://example.com/x", True),
        ("http://192.168.1.5:8123/x", True),
        ("http://localhost.example.com/", True),
        ("https://example.com/x", False),
        ("http://localhost:8000/x", False),
        ("http://127.0.0.1/x", False),
        ("http://[::1]:8000/x", False),
        ("http://[bad", False),
    ],
)
def test_unencrypted_addresses(url, exposed):
    assert is_exposed(url) == exposed
