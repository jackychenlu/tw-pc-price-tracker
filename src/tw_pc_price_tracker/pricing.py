"""What an item costs now, and what a whole build adds up to."""

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from .models import Build, Observation, Watchlist

_PRICE = re.compile(r"\d{1,3}(?:,\d{3})+(?![\d,])|\d+(?![\d,])")


def parse_price_text(text: str) -> int | None:
    """NT$12,900 / 12900元 / $1,000~1,200 (the lower end). None when it is not clearly a price."""
    text = re.sub(r"\s+", "", text)
    match = re.fullmatch(r"(?:NT\$|\$|NTD)?([\d,]+)(?:元)?(?:[~～\-](?:NT\$|\$)?([\d,]+)(?:元)?)?", text, re.I)
    if not match:
        return None
    values = [int(g.replace(",", "")) if _PRICE.fullmatch(g) else 0 for g in match.groups() if g]
    return min(values) if min(values) > 0 else None


@dataclass(frozen=True)
class Current:
    """The state of one item: a price, or the reason there is none."""

    # none, ok, out_of_stock, not_found or parse_error
    status: str
    price: int | None = None
    observation: Observation | None = None
    stale: bool = False


def current(history: Sequence[Observation], now: datetime, stale_after_hours: int) -> Current:
    """The lowest price among what each source said last. Old prices only count when there is no recent one, and a
    source that no longer has the item does not count with its earlier price."""
    latest: dict[str, Observation] = {}
    for o in history:
        if o.source not in latest or o.observed_at >= latest[o.source].observed_at:
            latest[o.source] = o
    if not latest:
        return Current("none")
    limit = now - timedelta(hours=stale_after_hours)
    priced = [o for o in latest.values() if o.price_twd is not None]
    if not priced:
        newest = max(latest.values(), key=lambda o: o.observed_at)
        return Current(newest.status, observation=newest)
    fresh = [o for o in priced if o.observed_at >= limit]
    if fresh:
        best = min(fresh, key=lambda o: (o.price_twd or 0, -o.observed_at.timestamp()))
    else:
        best = max(priced, key=lambda o: (o.observed_at, -(o.price_twd or 0)))
    return Current("ok", best.price_twd, best, stale=not fresh)


@dataclass
class Estimate:
    build: Build
    total: int = 0
    # chosen item, its price times the quantity, and whether the price is old
    parts: list[tuple[str, int, bool]] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)

    @property
    def complete(self) -> bool:
        return not self.missing

    @property
    def size(self) -> int:
        return len(self.parts) + len(self.missing)

    @property
    def stale(self) -> bool:
        return any(old for _, _, old in self.parts)

    @property
    def over_budget(self) -> int | None:
        """How much has to come off to reach the budget; negative when it is already below."""
        return self.total - self.build.budget if self.build.budget is not None and self.complete else None


def estimate(build: Build, watchlist: Watchlist, prices: dict[str, Current]) -> Estimate:
    """Adds up a build. A part without a price stays missing: nothing is filled in for it."""
    result = Estimate(build)

    def cost(item_id: str) -> tuple[int, str, bool] | None:
        now = prices[item_id]
        return None if now.price is None else (now.price * watchlist.item(item_id).quantity, item_id, now.stale)

    groups = [(i, (i,)) for i in build.item_ids] + [
        (f"{name}（{'／'.join(ids)}）", ids) for name, ids in build.alternatives
    ]
    for label, ids in groups:
        costs = [c for i in ids if (c := cost(i))]
        # a price that may be outdated does not win against a recent one
        if best := min(costs, key=lambda c: (c[2], c[0]), default=None):
            result.parts.append((best[1], best[0], best[2]))
            result.total += best[0]
        else:
            result.missing.append(label)
    return result
