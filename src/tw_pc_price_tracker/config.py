"""Reads watchlist.yaml. Every mistake is reported at once, each with its place in the file."""

import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import yaml

from .models import Alerts, Build, TrackerError, WatchItem, Watchlist

ID = re.compile(r"[a-z0-9][a-z0-9-]*")
BASELINES = ("previous", "median_7d", "median_30d")
NOTIFIERS: dict[str, dict[str, Any]] = {
    "console": {"enabled": True},
    "file": {"enabled": False, "path": "alerts.jsonl"},
    "webhook": {
        "enabled": False,
        "url_env": "TW_PC_PRICE_WEBHOOK_URL",
        "secret_env": "TW_PC_PRICE_WEBHOOK_SECRET",
    },
}


class _Reader:
    """Collects errors and warnings while values are read out of plain YAML data."""

    def __init__(self) -> None:
        self.errors: list[str] = []
        self.warnings: list[str] = []

    def error(self, path: str, text: str) -> None:
        self.errors.append(f"{path}：{text}")

    def mapping(self, value: Any, path: str, known: tuple[str, ...]) -> dict[str, Any]:
        if value is None:
            return {}
        if not isinstance(value, dict):
            self.error(path, "必須是一組「名稱: 值」")
            return {}
        for key in value:
            if key not in known:
                self.warnings.append(f"{path + '.' if path else ''}{key}：不認得這個設定，已忽略")
        return value

    def list(self, value: Any, path: str) -> list[Any]:
        if value is None:
            return []
        if not isinstance(value, list):
            self.error(path, "必須是清單")
            return []
        return value

    def value(
        self, data: dict[str, Any], key: str, path: str, default: Any, ok: Callable[[Any], bool], need: str
    ) -> Any:
        if key not in data or data[key] is None:
            return default
        if not ok(data[key]):
            self.error(f"{path}.{key}", need)
            return default
        return data[key]

    def text(self, data: dict[str, Any], key: str, path: str, default: str | None = "") -> str:
        """Without a default the text is required."""
        value = self.value(data, key, path, default, lambda v: isinstance(v, str) and bool(v.strip()), "必須是文字")
        if value is None:
            if data.get(key) is None:
                self.error(f"{path}.{key}", "必填")
            return ""
        return str(value).strip()

    def texts(self, data: dict[str, Any], key: str, path: str) -> tuple[str, ...]:
        values = self.list(data.get(key), f"{path}.{key}")
        for n, value in enumerate(values):
            if not isinstance(value, str) or not value.strip():
                self.error(f"{path}.{key}[{n}]", "必須是文字，純數字請加引號")
        return tuple(v.strip() for v in values if isinstance(v, str) and v.strip())

    def flag(self, data: dict[str, Any], key: str, path: str, default: bool) -> bool:
        return bool(self.value(data, key, path, default, lambda v: isinstance(v, bool), "必須是 true 或 false"))

    def whole(self, data: dict[str, Any], key: str, path: str, default: int | None, low: int = 1,
              high: int = 100_000_000) -> int | None:  # fmt: skip
        need = "必須為正整數" if low == 1 and high == 100_000_000 else f"必須是 {low} 到 {high} 的整數"
        value: int | None = self.value(data, key, path, default, lambda v: type(v) is int and low <= v <= high, need)
        return value


def parse(data: Any) -> tuple[Watchlist, list[str], list[str]]:
    """The watchlist with its errors and warnings. It is only usable when there are no errors."""
    r = _Reader()
    top = r.mapping(data, "", ("version", "settings", "items", "builds", "alerts", "notifiers"))
    if type(top.get("version")) is not int or top["version"] != 1:
        r.error("version", "必填，而且必須是 1")

    settings = r.mapping(top.get("settings"), "settings", ("currency", "stale_after_hours"))
    r.value(settings, "currency", "settings", "TWD", lambda v: v == "TWD", "目前只支援 TWD")
    stale = r.whole(settings, "stale_after_hours", "settings", 72, 1, 8760)

    items = [_item(r, value, f"items[{n}]") for n, value in enumerate(r.list(top.get("items"), "items"))]
    if not items:
        r.error("items", "至少要有一個項目")
    _unique(r, [i.id for i in items], "items")
    known = {i.id for i in items}
    builds = [_build(r, value, f"builds[{n}]", known) for n, value in enumerate(r.list(top.get("builds"), "builds"))]
    _unique(r, [b.id for b in builds], "builds")

    watchlist = Watchlist(
        items=tuple(items),
        builds=tuple(builds),
        alerts=_alerts(r, top.get("alerts")),
        stale_after_hours=stale or 72,
        notifiers=_notifiers(r, top.get("notifiers")),
    )
    return watchlist, r.errors, r.warnings


def _id(r: _Reader, data: dict[str, Any], path: str) -> str:
    value = data.get("id")
    if not isinstance(value, str) or not ID.fullmatch(value):
        r.error(f"{path}.id", "必填，只能用英文小寫、數字和連字號，開頭不能是連字號")
        return ""
    return value


def _unique(r: _Reader, ids: list[str], path: str) -> None:
    for n, value in enumerate(ids):
        if value and value in ids[:n]:
            r.error(f"{path}[{n}].id", f"{value} 重複")


def _item(r: _Reader, value: Any, path: str) -> WatchItem:
    known = ("id", "name", "category", "keywords", "exclude_keywords", "target_price", "quantity", "note")
    data = r.mapping(value, path, known)
    keywords = r.texts(data, "keywords", path)
    if not keywords:
        r.error(f"{path}.keywords", "至少要有一個關鍵字")
    return WatchItem(
        id=_id(r, data, path),
        name=r.text(data, "name", path, None),
        category=r.text(data, "category", path, "other"),
        keywords=keywords,
        exclude_keywords=r.texts(data, "exclude_keywords", path),
        target_price=r.whole(data, "target_price", path, None),
        quantity=r.whole(data, "quantity", path, 1, 1, 16) or 1,
        note=r.text(data, "note", path),
    )


def _build(r: _Reader, value: Any, path: str, known: set[str]) -> Build:
    data = r.mapping(value, path, ("id", "name", "budget", "item_ids", "alternatives"))
    groups = []
    for n, entry in enumerate(r.list(data.get("alternatives"), f"{path}.alternatives")):
        where = f"{path}.alternatives[{n}]"
        group = r.mapping(entry, where, ("group", "item_ids"))
        ids = r.texts(group, "item_ids", where)
        if not ids:
            r.error(f"{where}.item_ids", "至少要有一個項目")
        groups.append((r.text(group, "group", where, None), ids))
    build = Build(
        id=_id(r, data, path),
        name=r.text(data, "name", path, None),
        item_ids=r.texts(data, "item_ids", path),
        alternatives=tuple(groups),
        budget=r.whole(data, "budget", path, None),
    )
    used = [*build.item_ids, *(i for _, ids in groups for i in ids)]
    if not used:
        r.error(f"{path}.item_ids", "至少要有一個項目")
    for item_id in dict.fromkeys(used):
        if item_id not in known:
            r.error(path, f"沒有這個項目：{item_id}")
        if used.count(item_id) > 1:
            r.error(path, f"{item_id} 出現不只一次。要買兩個請用 quantity")
    return build


def _alerts(r: _Reader, value: Any) -> Alerts:
    path, d = "alerts", Alerts()
    data = r.mapping(value, path, tuple(Alerts.__dataclass_fields__))

    def percent(v: Any) -> bool:
        return type(v) in (int, float) and 0 <= v < 100

    return Alerts(
        target_reached=r.flag(data, "target_reached", path, d.target_reached),
        drop_percent=r.value(data, "drop_percent", path, d.drop_percent, percent, "必須是 0 到 100 的數字"),
        drop_baseline=r.value(
            data, "drop_baseline", path, d.drop_baseline, lambda v: v in BASELINES, f"只能是 {'、'.join(BASELINES)}"
        ),
        back_in_stock=r.flag(data, "back_in_stock", path, d.back_in_stock),
        cooldown_hours=int(r.whole(data, "cooldown_hours", path, d.cooldown_hours, 0, 8760) or 0),
    )


def _notifiers(r: _Reader, value: Any) -> dict[str, dict[str, Any]]:
    given = r.mapping(value, "notifiers", tuple(NOTIFIERS))
    result = {}
    for name, defaults in NOTIFIERS.items():
        path = f"notifiers.{name}"
        data = r.mapping(given.get(name), path, tuple(defaults))
        result[name] = {
            key: r.flag(data, key, path, default) if key == "enabled" else r.text(data, key, path, default)
            for key, default in defaults.items()
        }
    for key in ("url_env", "secret_env"):
        # a pasted address or token would otherwise stay in the file and look as if it worked
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", str(result["webhook"][key])):
            r.error(f"notifiers.webhook.{key}", "要填環境變數的名稱，不是網址或密鑰本身")
    return result


def load(path: Path) -> tuple[Watchlist, list[str]]:
    """The watchlist and its warnings. Raises with every error in the file."""
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise TrackerError(f"找不到設定檔 {path}。可以用 tw-pc-price init 產生一份") from None
    except (OSError, UnicodeDecodeError) as e:
        raise TrackerError(f"設定檔 {path} 讀不出來：{e}") from None
    except yaml.YAMLError as e:
        mark = getattr(e, "problem_mark", None)
        where = f"第 {mark.line + 1} 行第 {mark.column + 1} 個字" if mark else ""
        raise TrackerError(f"設定檔 {path} 的 YAML 格式不正確：{where} {getattr(e, 'problem', '') or ''}") from None
    watchlist, errors, warnings = parse(data)
    if errors:
        raise TrackerError(f"設定檔 {path} 有 {len(errors)} 個問題：\n" + "\n".join(f"  {e}" for e in errors))
    return watchlist, warnings
