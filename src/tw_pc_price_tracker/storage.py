"""The price history in one SQLite file. Observations are only ever added."""

import json
import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from .models import AlertEvent, Observation, TrackerError, iso, parse_time

# one entry per version of the file; opening an older file runs the ones it lacks
MIGRATIONS = (
    """
    CREATE TABLE fetch_runs (
        id INTEGER PRIMARY KEY,
        started_at TEXT NOT NULL,
        trigger TEXT NOT NULL
    );
    CREATE TABLE observations (
        id INTEGER PRIMARY KEY,
        run_id INTEGER NOT NULL REFERENCES fetch_runs(id),
        item_id TEXT NOT NULL,
        source TEXT NOT NULL,
        status TEXT NOT NULL,
        price_twd INTEGER,
        product_name TEXT,
        url TEXT,
        raw_price_text TEXT,
        note TEXT NOT NULL DEFAULT '',
        observed_at TEXT NOT NULL,
        CHECK ((status = 'ok') = (price_twd IS NOT NULL AND price_twd > 0)),
        UNIQUE (item_id, source, observed_at)
    );
    CREATE INDEX idx_obs_item_time ON observations(item_id, observed_at DESC);
    CREATE TABLE alert_events (
        id INTEGER PRIMARY KEY,
        item_id TEXT,
        build_id TEXT,
        rule TEXT NOT NULL,
        message TEXT NOT NULL,
        payload_json TEXT NOT NULL,
        created_at TEXT NOT NULL,
        suppressed INTEGER NOT NULL DEFAULT 0,
        delivered INTEGER NOT NULL DEFAULT 0
    );
    CREATE INDEX idx_alert_time ON alert_events(rule, created_at DESC);
    """,
)


class Store:
    def __init__(self, path: Path, *, create: bool = False) -> None:
        if not create and not path.exists():
            raise TrackerError(f"找不到價格資料庫 {path}。先用 add-price、import-csv 或 import-page 記下第一筆價格", 3)
        try:
            self.db = sqlite3.connect(path, isolation_level=None, timeout=5)
            self.db.row_factory = sqlite3.Row
            self.db.execute("PRAGMA foreign_keys = ON")
            self._migrate(path)
        except sqlite3.DatabaseError as e:
            raise TrackerError(
                f"價格資料庫 {path} 打不開（{e}）。可能損毀，或正被其他程式使用。請先備份這個檔案再處理", 3
            ) from e

    def _migrate(self, path: Path) -> None:
        version = self.db.execute("PRAGMA user_version").fetchone()[0]
        if version > len(MIGRATIONS):
            raise TrackerError(f"價格資料庫 {path} 是較新版本的程式建立的，請升級 tw-pc-price-tracker", 3)
        for number, script in enumerate(MIGRATIONS[version:], version + 1):
            self.db.executescript(f"BEGIN; {script} PRAGMA user_version = {number}; COMMIT;")

    def close(self) -> None:
        self.db.close()

    @contextmanager
    def transaction(self) -> Iterator[None]:
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            self.db.execute("ROLLBACK")
            raise
        self.db.execute("COMMIT")

    def start_run(self, trigger: str, now: datetime) -> int:
        cursor = self.db.execute("INSERT INTO fetch_runs (started_at, trigger) VALUES (?, ?)", (iso(now), trigger))
        assert cursor.lastrowid is not None
        return cursor.lastrowid

    def add(self, o: Observation, run_id: int) -> bool:
        """False when this source already has an observation of the item at this time."""
        cursor = self.db.execute(
            "INSERT OR IGNORE INTO observations (run_id, item_id, source, status, price_twd, product_name, url,"
            " raw_price_text, note, observed_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (run_id, o.item_id, o.source, o.status, o.price_twd, o.product_name, o.url, o.raw_price_text, o.note,
             iso(o.observed_at)),
        )  # fmt: skip
        return cursor.rowcount == 1

    def _observations(self, where: str, args: Sequence[object]) -> list[Observation]:
        rows = self.db.execute(f"SELECT * FROM observations WHERE {where} ORDER BY observed_at, id", args)
        return [
            Observation(
                item_id=r["item_id"],
                source=r["source"],
                status=r["status"],
                price_twd=r["price_twd"],
                observed_at=parse_time(r["observed_at"]),
                product_name=r["product_name"],
                url=r["url"],
                raw_price_text=r["raw_price_text"],
                note=r["note"],
                run_id=r["run_id"],
            )
            for r in rows
        ]

    def history(self, item_id: str, since: datetime | None = None, before_run: int | None = None) -> list[Observation]:
        """Oldest first. With `before_run`, as it was before that run."""
        where, args = "item_id = ?", [item_id]
        if since:
            where, args = where + " AND observed_at >= ?", [*args, iso(since)]
        if before_run is not None:
            where, args = where + " AND run_id < ?", [*args, before_run]  # type: ignore[list-item]
        return self._observations(where, args)

    def last_sent(self, event: AlertEvent) -> datetime | None:
        """When the same alert last went out, not counting the ones held back."""
        row = self.db.execute(
            "SELECT max(created_at) FROM alert_events"
            " WHERE rule = ? AND item_id IS ? AND build_id IS ? AND suppressed = 0",
            (event.rule, event.item_id, event.build_id),
        ).fetchone()
        return parse_time(row[0]) if row[0] else None

    def add_alert(self, event: AlertEvent, *, suppressed: bool) -> int:
        payload = event.payload | ({"suppressed": True} if suppressed else {})
        cursor = self.db.execute(
            "INSERT INTO alert_events (item_id, build_id, rule, message, payload_json, created_at, suppressed)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (event.item_id, event.build_id, event.rule, event.message,
             json.dumps(payload, ensure_ascii=False), iso(event.created_at), suppressed),
        )  # fmt: skip
        assert cursor.lastrowid is not None
        return cursor.lastrowid

    def mark_delivered(self, alert_id: int) -> None:
        self.db.execute("UPDATE alert_events SET delivered = 1 WHERE id = ?", (alert_id,))

    def alerts(self, now: datetime, days: int) -> list[dict[str, Any]]:
        rows = self.db.execute(
            "SELECT * FROM alert_events WHERE created_at >= ? ORDER BY created_at, id",
            (iso(now - timedelta(days=days)),),
        )
        return [dict(r) for r in rows]
