import pytest
import yaml
from conftest import CONFIG

from tw_pc_price_tracker.config import load, parse
from tw_pc_price_tracker.models import TrackerError

ITEM = {"id": "a", "name": "甲", "keywords": ["x"]}


def errors(**changes):
    return parse({"version": 1, "items": [ITEM]} | changes)[1]


def test_minimal_and_full():
    assert errors() == []
    watchlist, problems, warnings = parse(yaml.safe_load(CONFIG))
    assert (problems, warnings) == ([], [])
    assert watchlist.items[2].quantity == 2
    assert watchlist.builds[0].alternatives == (("主機板", ("board-a", "board-b")),)
    assert watchlist.alerts.cooldown_hours == 24 and watchlist.stale_after_hours == 72


@pytest.mark.parametrize(
    ("change", "path"),
    [
        ({"version": 2}, "version"),
        ({"version": True}, "version"),
        ({"items": []}, "items"),
        ({"items": "x"}, "items"),
        ({"items": [5]}, "items[0]"),
        ({"items": [ITEM, ITEM]}, "items[1].id"),
        ({"items": [ITEM | {"id": "A b"}]}, "items[0].id"),
        ({"items": [ITEM | {"id": 5}]}, "items[0].id"),
        ({"items": [ITEM | {"name": None}]}, "items[0].name"),
        ({"items": [ITEM | {"keywords": []}]}, "items[0].keywords"),
        ({"items": [ITEM | {"keywords": [9700]}]}, "items[0].keywords[0]"),
        ({"items": [ITEM | {"target_price": -1}]}, "items[0].target_price"),
        ({"items": [ITEM | {"target_price": 1.5}]}, "items[0].target_price"),
        ({"items": [ITEM | {"target_price": "100"}]}, "items[0].target_price"),
        ({"items": [ITEM | {"quantity": 17}]}, "items[0].quantity"),
        ({"settings": {"currency": "USD"}}, "settings.currency"),
        ({"settings": {"stale_after_hours": 0}}, "settings.stale_after_hours"),
        ({"builds": [{"id": "b", "name": "乙", "item_ids": ["none"]}]}, "builds[0]"),
        ({"builds": [{"id": "b", "name": "乙", "item_ids": []}]}, "builds[0].item_ids"),
        ({"builds": [{"id": "b", "name": "乙", "item_ids": ["a", "a"]}]}, "builds[0]"),
        ({"builds": [{"id": "b", "name": "乙", "item_ids": ["a"], "budget": 0}]}, "builds[0].budget"),
        ({"builds": [{"id": "b", "name": "乙", "item_ids": ["a"], "alternatives": [{"group": "g", "item_ids": ["a"]}]}]}, "builds[0]"),
        ({"builds": [{"id": "b", "name": "乙", "alternatives": [{"group": "g"}]}]}, "builds[0].alternatives[0].item_ids"),
        ({"alerts": {"drop_percent": 100}}, "alerts.drop_percent"),
        ({"alerts": {"drop_baseline": "yesterday"}}, "alerts.drop_baseline"),
        ({"alerts": {"target_reached": "yes"}}, "alerts.target_reached"),
        ({"notifiers": {"webhook": {"url_env": "https://example.com/secret"}}}, "notifiers.webhook.url_env"),
    ],
)  # fmt: skip
def test_mistakes(change, path):
    found = errors(**change)
    assert any(e.startswith(path + "：") for e in found), found


def test_all_mistakes_at_once_and_unknown_names_only_warn():
    _, problems, warnings = parse({"version": 3, "items": [ITEM | {"quantity": 0, "colour": "red"}], "extra": 1})
    assert len(problems) == 2
    assert [w.split("：")[0] for w in warnings] == ["extra", "items[0].colour"]


def test_files(tmp_path):
    path = tmp_path / "w.yaml"
    with pytest.raises(TrackerError, match="init"):
        load(path)
    path.write_text("version: 1\nitems: [", encoding="utf-8")
    with pytest.raises(TrackerError, match="第 2 行"):
        load(path)
    path.write_text("!!python/object/apply:os.system ['true']", encoding="utf-8")
    with pytest.raises(TrackerError):
        load(path)
    path.write_bytes(b"\xff\xfe\x00")
    with pytest.raises(TrackerError):
        load(path)
    path.write_text("", encoding="utf-8")
    with pytest.raises(TrackerError, match="version"):
        load(path)
