import json
import os
import re
import sqlite3
from pathlib import Path

import pytest
from conftest import FIXTURES, NOW

import tw_pc_price_tracker
from tw_pc_price_tracker import cli
from tw_pc_price_tracker.report import sparkline
from tw_pc_price_tracker.storage import MIGRATIONS, Store


def test_first_steps(run, home):
    assert "已經存在" in run("init", code=2)
    run("init", "--force")
    assert "沒有問題：7 個項目，1 組整機" in run("validate")


def test_prices_to_report(run, home):
    csv = home / "p.csv"
    csv.write_text("item_id,price_twd\ncpu,8800\ngpu,20500\nram,3000\nboard-a,5000\nboard-b,4000\n", encoding="utf-8")
    out = run("import-csv", csv)
    assert "匯入 5 筆" in out
    assert "★ 處理器 已達目標價：NT$8,800（目標 NT$9,000）" in out
    assert "★ 主機 總價 NT$39,300，在預算 NT$40,000 以內" in out
    out = run("report")
    assert "還差 NT$500" in out and "記憶體 ×2" in out and "總價 NT$39,300，4 項中有 4 項有價格" in out
    assert "剩下 NT$700" in out and "2026-12-23 12:00" in out
    data = json.loads(run("report", "--format", "json", hours=100))
    assert data["builds"][0]["total_twd"] == 39300 and all(i["stale"] for i in data["items"])
    assert "| 處理器 | NT$8,800 |" in run("report", "--format", "markdown", "--build", "pc")
    assert run("report", "--format", "csv").splitlines()[1].startswith("cpu,處理器,cpu,ok,8800,9000,1,False,manual")
    assert "可能過期" in run("report", hours=100)


def test_missing_prices(run):
    run("add-price", "--item", "cpu", "--price", 10000)
    out = run("report")
    assert "不完整" in out and "缺價格：顯示卡、記憶體、主機板（board-a／board-b）" in out and "沒有紀錄" in out


def test_history_and_alerts(run):
    run("add-price", "--item", "cpu", "--price", 12000, "--at", "2026-12-20")
    run("add-price", "--item", "cpu", "--out-of-stock", "--at", "2026-12-21", "--note", "門市")
    out = run("add-price", "--item", "cpu", "--price", 10000)
    assert "降價 16.7%：NT$10,000（原本 NT$12,000）" in out and "又有貨了" in out
    out = run("history", "--item", "cpu")
    assert "缺貨" in out and "█▁  最低 NT$10,000，最高 NT$12,000" in out
    assert len(json.loads(run("history", "--item", "cpu", "--format", "json"))) == 3
    assert run("history", "--item", "cpu", "--days", 1, "--format", "csv").count("\n") == 2
    assert run("alerts").count("已送出") == 2
    assert "冷卻中" not in run("alerts")
    run("add-price", "--item", "cpu", "--price", 8000, hours=1)
    run("add-price", "--item", "cpu", "--price", 7000, hours=2)
    assert run("alerts", hours=2).count("冷卻中沒有送") == 3
    assert "沒有通知" in run("alerts", hours=24 * 30)
    assert "沒有紀錄" in run("history", "--item", "gpu")


def test_page(run, home):
    page = home / "page.html"
    page.write_bytes((FIXTURES / "coolpc_synthetic.html").read_text("utf-8").encode("cp950"))
    os.utime(page, (NOW.timestamp() - 3600,) * 2)
    assert "只是試查" in run("import-page", page, "--dry-run") and not (home / "prices.db").exists()
    out = run("import-page", page)
    assert "顯示卡：NT$20,500  ｛虛構 PRIME-RTX5060TI-O16G｝" in out
    assert "記憶體：找不到" in out and "價格時間 2026-12-23 11:00" in out
    assert "以前匯入過" in run("import-page", page, hours=1)
    assert "時間不正確" in run("import-page", page, "--at", "2030-01-01", code=2)
    assert "讀不到" in run("import-page", home / "none.html", code=2)


def test_links(run):
    out = run("links", "--item", "gpu")
    assert "coolpc.com.tw/evaluate.php" in out and "處理器" not in out
    assert "處理器" in run("links")


def test_csv_is_all_or_nothing(run, home):
    csv = home / "p.csv"
    csv.write_text("item_id,price_twd\ncpu,8800\ncpu,abc\n", encoding="utf-8")
    assert "第 3 行" in run("import-csv", csv, code=2) and not (home / "prices.db").exists()
    assert "匯入 1 筆，0 筆以前匯入過，略過 1 行" in run("import-csv", csv, "--skip-invalid")


def test_mistakes(run, home, monkeypatch):
    assert "沒有項目 x" in run("add-price", "--item", "x", "--price", 5, code=2)
    assert "找不到價格資料庫" in run("report", code=3)
    assert "不正確" in run("add-price", "--item", "cpu", "--price", 5, "--at", "明天", code=2)
    run("add-price", "--item", "cpu", "--price", 5)
    assert "已經有一筆" in run("add-price", "--item", "cpu", "--price", 5, code=2)
    assert "沒有整機" in run("report", "--build", "x", code=2)
    with pytest.raises(SystemExit) as e:
        cli.main(["add-price", "--item", "cpu", "--price", "0"])
    assert e.value.code == 2
    config = home / "watchlist.yaml"
    config.write_text(config.read_text("utf-8") + "notifiers: {webhook: {enabled: true}}\n", "utf-8")
    monkeypatch.delenv("TW_PC_PRICE_WEBHOOK_URL", raising=False)
    assert "TW_PC_PRICE_WEBHOOK_URL" in run("add-price", "--item", "cpu", "--price", 6, code=2, hours=1)
    assert "NT$6" not in run("history", "--item", "cpu", hours=2)


def test_damaged_and_newer_database(run, home):
    db = home / "prices.db"
    db.write_bytes(b"not a database, but long enough to look like a file" * 30)
    size = db.stat().st_size
    assert "備份" in run("report", code=3) and db.stat().st_size == size
    db.unlink()
    connection = sqlite3.connect(db)
    connection.execute(f"PRAGMA user_version = {len(MIGRATIONS) + 1}")
    connection.close()
    assert "升級" in run("report", code=3)


def test_older_database_is_upgraded(run, home, monkeypatch):
    run("add-price", "--item", "cpu", "--price", 5)
    more = (*MIGRATIONS, "ALTER TABLE observations ADD COLUMN extra TEXT;")
    monkeypatch.setattr("tw_pc_price_tracker.storage.MIGRATIONS", more)
    store = Store(home / "prices.db")
    assert store.history("cpu")[0].price_twd == 5
    assert store.db.execute("PRAGMA user_version").fetchone()[0] == len(more)
    store.close()


def test_sparkline():
    assert sparkline([1, 1]) == "▄▄"
    assert sparkline([10, 20, 15]) == "▁█▄"


def test_only_the_webhook_uses_the_network():
    for path in Path(tw_pc_price_tracker.__file__).parent.rglob("*.py"):
        found = re.search(
            r"(?m)^\s*(import|from) (socket|http|urllib\.request|requests|httpx)", path.read_text("utf-8")
        )
        assert not found or path.name == "webhook.py", path
