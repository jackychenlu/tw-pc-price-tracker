"""The tw-pc-price command."""

import argparse
import sqlite3
import sys
from collections.abc import Callable, Sequence
from datetime import UTC, datetime, timedelta
from importlib.resources import files
from pathlib import Path

from . import __version__, notifiers, report, rules
from .config import load
from .models import Observation, TrackerError, Watchlist, local, parse_time, twd
from .sources import COOLPC_URL, coolpc, links, manual
from .storage import Store

Clock = Callable[[], datetime]


def _load(args: argparse.Namespace) -> Watchlist:
    watchlist, warnings = load(args.config)
    for warning in warnings:
        print(f"注意 {warning}", file=sys.stderr)
    return watchlist


def _record(
    args: argparse.Namespace, watchlist: Watchlist, found: Sequence[Observation], trigger: str, now: datetime
) -> int:
    """Stores observations and sends the alerts they cause. Returns how many were new."""
    targets = notifiers.enabled(watchlist)
    store = Store(args.db, create=True)
    try:
        with store.transaction():
            run_id = store.start_run(trigger, now)
            added = [o.item_id for o in found if store.add(o, run_id)]
        events = rules.evaluate(watchlist, store, run_id, set(added), now)
        notifiers.dispatch(store, events, targets, watchlist.alerts.cooldown_hours)
    finally:
        store.close()
    return len(added)


def _init(args: argparse.Namespace, now: datetime) -> int:
    if args.output.exists() and not args.force:
        raise TrackerError(f"{args.output} 已經存在，沒有覆寫。確定要換成範例的話，加上 --force")
    args.output.write_text(files(__package__).joinpath("watchlist.example.yaml").read_text("utf-8"), "utf-8")
    print(f"已產生 {args.output}，改成你要的零件和目標價")
    return 0


def _validate(args: argparse.Namespace, now: datetime) -> int:
    watchlist = _load(args)
    print(f"設定檔沒有問題：{len(watchlist.items)} 個項目，{len(watchlist.builds)} 組整機")
    return 0


def _add_price(args: argparse.Namespace, now: datetime) -> int:
    watchlist = _load(args)
    item = watchlist.item(args.item)
    try:
        when = manual.check_time(parse_time(args.at), now) if args.at else now
    except ValueError as e:
        raise TrackerError(f"時間 {args.at} 不正確，請寫成 2026-12-23 或 2026-12-23T12:00（{e}）") from None
    status = "out_of_stock" if args.out_of_stock else "ok"
    seen = Observation(item.id, manual.NAME, status, args.price, when, note=args.note)
    if not _record(args, watchlist, [seen], "manual", now):
        raise TrackerError(f"{item.name} 在這個時間已經有一筆手動紀錄")
    print(f"已記下 {item.name}：{'缺貨' if args.price is None else twd(args.price)}")
    return 0


def _import_csv(args: argparse.Namespace, now: datetime) -> int:
    watchlist = _load(args)
    found, problems = manual.read_csv(args.file, {i.id for i in watchlist.items}, now)
    for problem in problems:
        print(problem, file=sys.stderr)
    if problems and not args.skip_invalid:
        raise TrackerError(f"{len(problems)} 行有問題，全部都沒有匯入。修正後重試，或加上 --skip-invalid 略過這些行")
    added = _record(args, watchlist, found, "import", now)
    print(f"匯入 {added} 筆，{len(found) - added} 筆以前匯入過，略過 {len(problems)} 行")
    return 0


def _import_page(args: argparse.Namespace, now: datetime) -> int:
    watchlist = _load(args)
    try:
        data = coolpc.read(args.file)
        saved = datetime.fromtimestamp(args.file.stat().st_mtime, UTC).replace(microsecond=0)
        when = manual.check_time(parse_time(args.at) if args.at else saved, now)
    except OSError as e:
        raise TrackerError(f"讀不到 {args.file}：{e.strerror}") from None
    except ValueError as e:
        raise TrackerError(f"時間不正確，請寫成 2026-12-23T12:00（{e}）") from None
    products = coolpc.parse(coolpc.decode(data))
    found = []
    for item in watchlist.items:
        if best := coolpc.find(item, products):
            found.append(
                Observation(item.id, coolpc.NAME, "ok", best.price, when, best.name, COOLPC_URL, best.raw_price_text)
            )
            print(f"{item.name}：{twd(best.price)}  {best.name}")
        else:
            found.append(Observation(item.id, coolpc.NAME, "not_found", None, when, url=COOLPC_URL))
            print(f"{item.name}：找不到符合關鍵字的商品")
    if args.dry_run:
        print("只是試查，沒有記錄")
        return 0
    added = _record(args, watchlist, found, "page", now)
    if not added:
        print("這個檔案以前匯入過，沒有新增")
    else:
        print(f"記下 {added} 筆，價格時間 {local(when)}。請核對品名，挑錯的話調整 keywords 或 exclude_keywords")
    return 0


def _links(args: argparse.Namespace, now: datetime) -> int:
    watchlist = _load(args)
    for item in [watchlist.item(args.item)] if args.item else watchlist.items:
        print(item.name)
        for name, url in links(item):
            print(f"  {name}  {url}")
    return 0


def _report(args: argparse.Namespace, now: datetime) -> int:
    watchlist = _load(args)
    build = None
    if args.build:
        build = next((b for b in watchlist.builds if b.id == args.build), None)
        if build is None:
            raise TrackerError(f"設定檔裡沒有整機 {args.build}")
    store = Store(args.db)
    try:
        print(report.render(watchlist, store, now, args.format, build))
    finally:
        store.close()
    return 0


def _history(args: argparse.Namespace, now: datetime) -> int:
    store = Store(args.db)
    try:
        found = store.history(args.item, since=now - timedelta(days=args.days))
    finally:
        store.close()
    if not found:
        print(f"{args.item} 最近 {args.days} 天沒有紀錄", file=sys.stderr)
        return 0
    print(report.render_history(found, args.format))
    return 0


def _alerts(args: argparse.Namespace, now: datetime) -> int:
    store = Store(args.db)
    try:
        found = store.alerts(now, args.days)
    finally:
        store.close()
    for a in found:
        state = "冷卻中沒有送" if a["suppressed"] else "已送出" if a["delivered"] else "沒有送出"
        print(f"{local(parse_time(a['created_at']))}  {state}  {a['message']}")
    if not found:
        print(f"最近 {args.days} 天沒有通知")
    return 0


def _positive(text: str) -> int:
    value = int(text)
    if value < 1:
        raise ValueError
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="tw-pc-price", description="記錄電腦零件價格，和目標價、整機預算比較。")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True, metavar="指令")

    def add(name: str, run: Callable[[argparse.Namespace, datetime], int], text: str, *, config: bool = True,
            db: bool = True) -> argparse.ArgumentParser:  # fmt: skip
        p = commands.add_parser(name, help=text, description=text)
        p.set_defaults(run=run)
        if config:
            p.add_argument("--config", type=Path, default=Path("watchlist.yaml"), help="設定檔，預設 watchlist.yaml")
        if db:
            p.add_argument("--db", type=Path, default=Path("prices.db"), help="價格資料庫，預設 prices.db")
        return p

    p = add("init", _init, "產生範例設定檔", config=False, db=False)
    p.add_argument("--output", type=Path, default=Path("watchlist.yaml"))
    p.add_argument("--force", action="store_true", help="覆寫已經存在的檔案")
    add("validate", _validate, "檢查設定檔", db=False)

    p = add("add-price", _add_price, "手動記一筆價格")
    p.add_argument("--item", required=True, help="項目的 id")
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--price", type=_positive, help="新台幣整數")
    group.add_argument("--out-of-stock", action="store_true", help="缺貨")
    p.add_argument("--at", help="時間，預設現在；沒寫時區就是台灣時間")
    p.add_argument("--note", default="")

    p = add("import-csv", _import_csv, "從 CSV 匯入價格")
    p.add_argument("file", type=Path)
    p.add_argument("--skip-invalid", action="store_true", help="略過有問題的行")

    p = add("import-page", _import_page, "從自己存下來的原價屋估價頁找價格")
    p.add_argument("file", type=Path, help="用瀏覽器另存的 HTML 檔")
    p.add_argument("--at", help="價格的時間，預設是檔案的儲存時間")
    p.add_argument("--dry-run", action="store_true", help="只看比對結果，不記錄")

    p = add("links", _links, "列出可以自己開來看價格的網頁", db=False)
    p.add_argument("--item", help="只看一個項目")

    p = add("report", _report, "目前價格和整機總價")
    p.add_argument("--build", help="只看一組整機")
    p.add_argument("--format", choices=report.FORMATS, default="table")

    p = add("history", _history, "一個項目的歷史價格", config=False)
    p.add_argument("--item", required=True)
    p.add_argument("--days", type=_positive, default=30)
    p.add_argument("--format", choices=report.FORMATS, default="table")

    p = add("alerts", _alerts, "最近的通知", config=False)
    p.add_argument("--days", type=_positive, default=7)
    return parser


def main(argv: Sequence[str] | None = None, clock: Clock = lambda: datetime.now(UTC).replace(microsecond=0)) -> int:
    args = build_parser().parse_args(argv)
    try:
        return int(args.run(args, clock()))
    except TrackerError as e:
        print(f"錯誤：{e}", file=sys.stderr)
        return e.code
    except sqlite3.Error as e:
        print(f"錯誤：價格資料庫 {args.db} 無法使用（{e}）。請先備份這個檔案再處理", file=sys.stderr)
        return 3
    except OSError as e:
        print(f"錯誤：{e}", file=sys.stderr)
        return 2
