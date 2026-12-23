from datetime import timedelta

import pytest
import yaml
from conftest import CONFIG, NOW, seen

from tw_pc_price_tracker.config import parse
from tw_pc_price_tracker.models import Observation, parse_time
from tw_pc_price_tracker.pricing import Current, current, estimate, parse_price_text

WATCHLIST = parse(yaml.safe_load(CONFIG))[0]


@pytest.mark.parametrize(
    ("text", "price"),
    [
        ("12900", 12900), ("12,900", 12900), ("NT$12,900", 12900), ("$ 990 元", 990), ("NTD 1,234,567", 1234567),
        ("1,000~1,200", 1000), ("$1,200 - $1,000", 1000), ("1000～1200元", 1000),
        ("", None), ("0", None), ("洽詢", None), ("1,23", None), ("12,3456", None), ("-5", None), ("12.5", None),
        ("$0~100", None), ("100 200 元起", None), ("1e5", None),
    ],
)  # fmt: skip
def test_price_text(text, price):
    assert parse_price_text(text) == price


def test_observation_rules():
    for status, price in (("ok", None), ("ok", 0), ("ok", 1.5), ("not_found", 5), ("whatever", None)):
        with pytest.raises(ValueError):
            Observation("a", "manual", status, price, NOW)
    with pytest.raises(ValueError):
        Observation("a", "manual", "ok", 5, NOW.replace(tzinfo=None))


def test_times():
    assert parse_time("2026-12-23T12:00") == NOW
    assert parse_time("2026-12-23T04:00:00Z") == NOW


def now(*history):
    c = current(history, NOW, 72)
    return c.status, c.price, c.stale


def test_current_price():
    assert now() == ("none", None, False)
    assert now(seen(100, 5), seen(120, 1)) == ("ok", 120, False)
    assert now(seen(100, 72)) == ("ok", 100, False)
    assert now(seen(100, 73)) == ("ok", 100, True)


def test_several_sources():
    assert now(seen(100, 5), seen(90, 6, "coolpc")) == ("ok", 90, False)
    # an old bargain does not beat a recent price
    assert now(seen(100, 5), seen(50, 100, "coolpc")) == ("ok", 100, False)
    assert now(seen(100, 90), seen(50, 100, "coolpc")) == ("ok", 100, True)


def test_no_longer_available():
    assert now(seen(100, 5), seen(None, 1)) == ("out_of_stock", None, False)
    assert now(seen(100, 5), seen(None, 1), seen(110, 3, "coolpc")) == ("ok", 110, False)


def total(**prices):
    table = {i.id: Current("none") for i in WATCHLIST.items}
    for name, price in prices.items():
        table[name.replace("_", "-")] = price if isinstance(price, Current) else Current("ok", price)
    return estimate(WATCHLIST.builds[0], WATCHLIST, table)


def test_build():
    e = total(cpu=9000, gpu=20000, ram=3000, board_a=5000, board_b=4000)
    assert (e.total, e.complete, e.over_budget) == (9000 + 20000 + 3000 * 2 + 4000, True, -1000)
    assert ("board-b", 4000, False) in e.parts


def test_missing_parts_are_not_filled_in():
    e = total(cpu=9000, ram=3000)
    assert (e.total, e.complete, e.over_budget, e.size) == (15000, False, None, 4)
    assert e.missing == ["gpu", "主機板（board-a／board-b）"]


def test_old_prices_in_a_build():
    e = total(cpu=1, gpu=1, ram=1, board_a=5000, board_b=Current("ok", 100, stale=True))
    assert ("board-a", 5000, False) in e.parts and not e.stale
    assert total(cpu=Current("ok", 1, stale=True), gpu=1, ram=1, board_a=1).stale


def test_dates_stay_in_order():
    assert parse_time("2026-12-23") == NOW - timedelta(hours=12)
