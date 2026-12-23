"""Decides what is worth telling the user after new prices came in."""

from collections.abc import Sequence
from datetime import datetime, timedelta
from fractions import Fraction
from statistics import median
from typing import Any

from .models import AlertEvent, Observation, WatchItem, Watchlist, iso, twd
from .pricing import Current, current, estimate
from .storage import Store

MIN_SAMPLES = 3


def baseline(history: Sequence[Observation], before: Current, kind: str, now: datetime) -> Fraction | None:
    """The price a drop is measured from, using only what was known before the new one."""
    if kind == "previous":
        prices = [o.price_twd for o in history if o.price_twd is not None]
        return Fraction(before.price) if before.price else Fraction(prices[-1]) if prices else None
    since = now - timedelta(days=int(kind.removeprefix("median_").removesuffix("d")))
    sample = [Fraction(o.price_twd) for o in history if o.price_twd is not None and o.observed_at >= since]
    return median(sample) if len(sample) >= MIN_SAMPLES else None


def evaluate(watchlist: Watchlist, store: Store, run_id: int, item_ids: set[str], now: datetime) -> list[AlertEvent]:
    """The alerts for the items observed in this run, and for the builds they belong to."""
    events: list[AlertEvent] = []
    changed: set[str] = set()
    for item in watchlist.items:
        if item.id not in item_ids:
            continue
        history = store.history(item.id, before_run=run_id)
        before = current(history, now, watchlist.stale_after_hours)
        after = current(store.history(item.id), now, watchlist.stale_after_hours)
        # a price from the past that was added later is history, not news
        if after.price is None or after.stale or after.observation is None or after.observation.run_id != run_id:
            continue
        changed.add(item.id)
        events += _item_events(watchlist, item, history, before, after, now)

    for build in watchlist.builds:
        if not build.all_ids & changed or build.budget is None:
            continue
        prices = {i: current(store.history(i), now, watchlist.stale_after_hours) for i in build.all_ids}
        total = estimate(build, watchlist, prices)
        if total.complete and not total.stale and total.total <= build.budget:
            message = f"{build.name} 總價 {twd(total.total)}，在預算 {twd(build.budget)} 以內"
            payload = {
                "event": "build_under_budget",
                "build_id": build.id,
                "build_name": build.name,
                "total_twd": total.total,
                "budget_twd": build.budget,
                "observed_at": iso(now),
                "message": message,
            }
            events.append(AlertEvent("build_under_budget", message, payload, now, build_id=build.id))
    return events


def _item_events(
    watchlist: Watchlist,
    item: WatchItem,
    history: Sequence[Observation],
    before: Current,
    after: Current,
    now: datetime,
) -> list[AlertEvent]:
    alerts, price, seen = watchlist.alerts, after.price, after.observation
    assert price is not None and seen is not None

    def event(rule: str, message: str, **more: Any) -> AlertEvent:
        payload = {
            "event": rule,
            "item_id": item.id,
            "item_name": item.name,
            "source": seen.source,
            "price_twd": price,
            "target_price_twd": item.target_price,
            "product_name": seen.product_name,
            "url": seen.url,
            "observed_at": iso(seen.observed_at),
            "message": message,
        }
        return AlertEvent(rule, message, payload | more, now, item_id=item.id)

    events = []
    if alerts.target_reached and item.target_price and price <= item.target_price:
        events.append(event("target_reached", f"{item.name} 已達目標價：{twd(price)}（目標 {twd(item.target_price)}）"))
    base = baseline(history, before, alerts.drop_baseline, now) if alerts.drop_percent else None
    if base and (base - price) * 100 >= Fraction(str(alerts.drop_percent)) * base:
        percent = float((base - price) * 100 / base)
        text = f"{item.name} 降價 {percent:.1f}%：{twd(price)}（原本 {twd(round(base))}）"
        events.append(event("price_drop", text, baseline_twd=round(base), drop_percent=round(percent, 1)))
    if alerts.back_in_stock and before.status in ("out_of_stock", "not_found"):
        events.append(event("back_in_stock", f"{item.name} 又有貨了：{twd(price)}"))
    return events
