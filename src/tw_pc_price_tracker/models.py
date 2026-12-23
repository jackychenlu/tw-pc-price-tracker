"""The shapes everything else works with. Prices are whole New Taiwan dollars, times are UTC."""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

# Taiwan has no daylight saving time, so no time zone database is needed
TAIPEI = timezone(timedelta(hours=8), "Asia/Taipei")

STATUSES = ("ok", "not_found", "out_of_stock", "parse_error")


class TrackerError(Exception):
    """Something the user can act on. The code becomes the exit code: 2 for input, 3 for the database."""

    def __init__(self, message: str, code: int = 2) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class WatchItem:
    id: str
    name: str
    category: str
    keywords: tuple[str, ...]
    exclude_keywords: tuple[str, ...] = ()
    target_price: int | None = None
    quantity: int = 1
    note: str = ""


@dataclass(frozen=True)
class Build:
    id: str
    name: str
    item_ids: tuple[str, ...]
    alternatives: tuple[tuple[str, tuple[str, ...]], ...] = ()
    budget: int | None = None

    @property
    def all_ids(self) -> set[str]:
        return {*self.item_ids, *(i for _, ids in self.alternatives for i in ids)}


@dataclass(frozen=True)
class Alerts:
    target_reached: bool = True
    drop_percent: float = 0
    drop_baseline: str = "previous"
    back_in_stock: bool = True
    cooldown_hours: int = 24


@dataclass(frozen=True)
class Watchlist:
    items: tuple[WatchItem, ...]
    builds: tuple[Build, ...] = ()
    alerts: Alerts = Alerts()
    stale_after_hours: int = 72
    notifiers: dict[str, dict[str, Any]] = field(default_factory=dict)

    def item(self, item_id: str) -> WatchItem:
        for item in self.items:
            if item.id == item_id:
                return item
        raise TrackerError(f"設定檔裡沒有項目 {item_id}。可以用的有：{'、'.join(i.id for i in self.items)}")


@dataclass(frozen=True)
class Observation:
    """What one source said about one item at one time. Only `ok` has a price, and then always."""

    item_id: str
    source: str
    status: str
    price_twd: int | None
    observed_at: datetime
    product_name: str | None = None
    url: str | None = None
    raw_price_text: str | None = None
    note: str = ""
    run_id: int | None = None

    def __post_init__(self) -> None:
        if self.status not in STATUSES:
            raise ValueError(f"unknown status {self.status}")
        valid = type(self.price_twd) is int and self.price_twd > 0
        if (self.status == "ok") != valid or (self.status != "ok" and self.price_twd is not None):
            raise ValueError("a price is required for the status ok and not allowed for any other")
        if self.observed_at.tzinfo is None:
            raise ValueError("observed_at needs a time zone")


@dataclass(frozen=True)
class AlertEvent:
    rule: str
    message: str
    payload: dict[str, Any]
    created_at: datetime
    item_id: str | None = None
    build_id: str | None = None


def iso(value: datetime) -> str:
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def local(value: datetime) -> str:
    return value.astimezone(TAIPEI).strftime("%Y-%m-%d %H:%M")


def parse_time(text: str) -> datetime:
    """ISO 8601. Without a time zone it is Taiwan time."""
    value = datetime.fromisoformat(text.strip())
    return (value.replace(tzinfo=TAIPEI) if value.tzinfo is None else value).astimezone(UTC)


def twd(value: int) -> str:
    return f"-NT${-value:,}" if value < 0 else f"NT${value:,}"
