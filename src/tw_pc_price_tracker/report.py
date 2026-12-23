"""Shows prices as a table, Markdown, CSV or JSON."""

import csv
import io
import json
import unicodedata
from collections.abc import Sequence
from datetime import datetime
from typing import Any

from .models import Build, Observation, WatchItem, Watchlist, iso, local, twd
from .pricing import Current, Estimate, current, estimate
from .storage import Store

FORMATS = ("table", "markdown", "csv", "json")
STATUS = {"none": "沒有紀錄", "out_of_stock": "缺貨", "not_found": "找不到", "parse_error": "讀不出價格"}
BARS = "▁▂▃▄▅▆▇█"


def _width(text: str) -> int:
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)


def _csv_cell(value: str) -> str:
    # product names come from outside; a spreadsheet would run these as formulas
    return f"'{value}" if value.startswith(("=", "+", "-", "@", "\t")) else value


def table(heads: Sequence[str], rows: Sequence[Sequence[str]], style: str) -> str:
    if style == "csv":
        out = io.StringIO()
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(heads)
        writer.writerows([_csv_cell(c) for c in row] for row in rows)
        return out.getvalue().rstrip("\n")
    if style == "markdown":
        lines = [heads, ["---"] * len(heads), *([c.replace("|", "\\|") for c in row] for row in rows)]
        return "\n".join(f"| {' | '.join(line)} |" for line in lines)
    widths = [max(_width(row[i]) for row in (heads, *rows)) for i in range(len(heads))]
    return "\n".join(
        "  ".join(c + " " * (w - _width(c)) for c, w in zip(row, widths, strict=True)).rstrip()
        for row in (heads, *rows)
    )


def _state(item: WatchItem, now: Current) -> str:
    if now.price is None:
        return STATUS[now.status]
    parts = []
    if item.target_price:
        parts.append("已達標" if now.price <= item.target_price else f"還差 {twd(now.price - item.target_price)}")
    if now.stale:
        parts.append("價格可能過期")
    return "，".join(parts)


def _item_data(item: WatchItem, now: Current) -> dict[str, Any]:
    seen = now.observation
    return {
        "item_id": item.id,
        "name": item.name,
        "category": item.category,
        "status": now.status,
        "price_twd": now.price,
        "target_price_twd": item.target_price,
        "quantity": item.quantity,
        "stale": now.stale,
        "source": seen.source if seen else None,
        "product_name": seen.product_name if seen else None,
        "url": seen.url if seen else None,
        "observed_at": iso(seen.observed_at) if seen else None,
    }


def _build_data(e: Estimate) -> dict[str, Any]:
    return {
        "build_id": e.build.id,
        "name": e.build.name,
        "total_twd": e.total,
        "complete": e.complete,
        "priced": len(e.parts),
        "parts_count": e.size,
        "parts": [{"item_id": i, "subtotal_twd": cost, "stale": old} for i, cost, old in e.parts],
        "missing": e.missing,
        "budget_twd": e.build.budget,
        "over_budget_twd": e.over_budget,
    }


def _build_text(e: Estimate, watchlist: Watchlist) -> list[str]:
    label = "總價" if e.complete else "目前合計（不完整）"
    lines = [f"{label} {twd(e.total)}，{e.size} 項中有 {len(e.parts)} 項有價格"]
    if e.missing:
        names = {i.id: i.name for i in watchlist.items}
        lines.append(f"缺價格：{'、'.join(names.get(m, m) for m in e.missing)}")
    if e.stale:
        lines.append("有些價格可能過期")
    if e.over_budget is not None and e.build.budget is not None:
        gap = e.over_budget
        lines.append(f"預算 {twd(e.build.budget)}，" + (f"超出 {twd(gap)}" if gap > 0 else f"剩下 {twd(-gap)}"))
    return lines


def render(watchlist: Watchlist, store: Store, now: datetime, style: str, build: Build | None = None) -> str:
    prices = {i.id: current(store.history(i.id), now, watchlist.stale_after_hours) for i in watchlist.items}
    items = [i for i in watchlist.items if build is None or i.id in build.all_ids]
    totals = [estimate(b, watchlist, prices) for b in ([build] if build else watchlist.builds)]
    if style == "json":
        data = {
            "generated_at": iso(now),
            "items": [_item_data(i, prices[i.id]) for i in items],
            "builds": [_build_data(e) for e in totals],
        }
        return json.dumps(data, ensure_ascii=False, indent=2)
    if style == "csv":
        # one table only, so that it can be opened as it is; the builds are in the other formats
        rows = [["" if v is None else str(v) for v in _item_data(i, prices[i.id]).values()] for i in items]
        return table(list(_item_data(items[0], prices[items[0].id])), rows, style)

    heads = ["項目", "價格", "目標價", "狀態", "來源", "時間", "商品"]
    rows = []
    for item in items:
        price, seen = prices[item.id], prices[item.id].observation
        amount = "—" if price.price is None else twd(price.price)
        rows.append([
            item.name + (f" ×{item.quantity}" if item.quantity > 1 else ""),
            amount,
            twd(item.target_price) if item.target_price else "—",
            _state(item, price),
            seen.source if seen else "",
            local(seen.observed_at) if seen else "",
            (seen.product_name or "") if seen else "",
        ])  # fmt: skip
    out = [table(heads, rows, style)]
    for e in totals:
        if style == "markdown":
            out.append(f"### {e.build.name}\n\n" + "\n".join(f"- {line}" for line in _build_text(e, watchlist)))
        else:
            out.append(f"{e.build.name}\n" + "\n".join(f"  {line}" for line in _build_text(e, watchlist)))
    if totals:
        out.append("總價是單品價格相加，不檢查零件是否相容，也不含運費和組裝費。")
    return "\n\n".join(out)


def sparkline(prices: Sequence[int]) -> str:
    low, high = min(prices), max(prices)
    if low == high:
        return BARS[3] * len(prices)
    return "".join(BARS[(p - low) * (len(BARS) - 1) // (high - low)] for p in prices)


def render_history(history: Sequence[Observation], style: str) -> str:
    if style == "json":
        data = [
            {
                "observed_at": iso(o.observed_at),
                "source": o.source,
                "status": o.status,
                "price_twd": o.price_twd,
                "product_name": o.product_name,
                "note": o.note,
            }
            for o in history
        ]
        return json.dumps(data, ensure_ascii=False, indent=2)
    rows = [
        [
            local(o.observed_at),
            o.source,
            STATUS.get(o.status, "有貨"),
            ("" if style == "csv" else "—")
            if o.price_twd is None
            else str(o.price_twd)
            if style == "csv"
            else twd(o.price_twd),
            o.product_name or "",
            o.note,
        ]
        for o in history
    ]
    text = table(["時間", "來源", "狀態", "價格", "商品", "備註"], rows, style)
    prices = [o.price_twd for o in history if o.price_twd is not None]
    if style == "table" and len(prices) > 1:
        text += f"\n\n{sparkline(prices[-60:])}  最低 {twd(min(prices))}，最高 {twd(max(prices))}"
    return text
