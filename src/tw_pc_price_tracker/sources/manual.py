"""Prices the user typed in or keeps in a CSV file."""

import csv
from datetime import datetime, timedelta
from pathlib import Path

from ..models import Observation, TrackerError, parse_time
from ..pricing import parse_price_text

NAME = "manual"
COLUMNS = ("item_id", "price_twd", "observed_at", "note")


def check_time(value: datetime, now: datetime) -> datetime:
    if value > now + timedelta(minutes=5):
        raise ValueError("時間在未來")
    return value


def read_csv(path: Path, known: set[str], now: datetime) -> tuple[list[Observation], list[str]]:
    """The valid rows, and what is wrong with the others. A missing time means now."""
    try:
        with path.open(encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            names = reader.fieldnames or []
            if not {"item_id", "price_twd"} <= set(names) or not set(names) <= set(COLUMNS):
                raise TrackerError(f"{path} 的欄位要是 {','.join(COLUMNS)}，後兩個可以省略")
            found, problems = [], []
            for row in reader:
                try:
                    found.append(_row(row, known, now))
                except ValueError as e:
                    problems.append(f"第 {reader.line_num} 行：{e}")
            return found, problems
    except (OSError, UnicodeDecodeError, csv.Error) as e:
        raise TrackerError(f"{path} 讀不出來：{e}。請存成 UTF-8 的 CSV") from None


def _row(row: dict[str, str | None], known: set[str], now: datetime) -> Observation:
    if None in row or None in row.values():
        raise ValueError("欄位數量不對；金額有逗號時要用引號包起來")
    item_id = (row["item_id"] or "").strip()
    if item_id not in known:
        raise ValueError(f"設定檔裡沒有項目 {item_id or '（空白）'}")
    text = (row["price_twd"] or "").strip()
    price = parse_price_text(text)
    if price is None:
        raise ValueError(f"看不懂價格 {text or '（空白）'}")
    when = (row.get("observed_at") or "").strip()
    try:
        observed = check_time(parse_time(when), now) if when else now
    except ValueError as e:
        raise ValueError(f"時間 {when} 不正確，請寫成 2026-12-23 或 2026-12-23T12:00（{e}）") from None
    return Observation(item_id, NAME, "ok", price, observed, raw_price_text=text, note=(row.get("note") or "").strip())
