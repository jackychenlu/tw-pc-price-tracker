"""No test may leave this computer."""

import socket
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from tw_pc_price_tracker import cli
from tw_pc_price_tracker.models import Observation

FIXTURES = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 12, 23, 4, 0, tzinfo=UTC)

CONFIG = """
version: 1
items:
  - {id: cpu, name: 處理器, category: cpu, keywords: ["9700X"], target_price: 9000}
  - {id: gpu, name: 顯示卡, category: gpu, keywords: ["RTX 5060 Ti", "16GB"], target_price: 20000}
  - {id: ram, name: 記憶體, category: ram, keywords: ["32G"], quantity: 2}
  - {id: board-a, name: 主機板甲, category: motherboard, keywords: ["B850"]}
  - {id: board-b, name: 主機板乙, category: motherboard, keywords: ["B650"]}
builds:
  - id: pc
    name: 主機
    budget: 40000
    item_ids: [cpu, gpu, ram]
    alternatives: [{group: 主機板, item_ids: [board-a, board-b]}]
alerts: {drop_percent: 5}
"""


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    connect = socket.socket.connect

    def guarded(self, address):
        if self.family != getattr(socket, "AF_UNIX", None) and address[0] not in ("127.0.0.1", "::1"):
            raise AssertionError(f"a test tried to reach {address}")
        return connect(self, address)

    monkeypatch.setattr(socket.socket, "connect", guarded)


@pytest.fixture
def home(tmp_path, monkeypatch):
    """A folder with a watchlist, which is also the current folder."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "watchlist.yaml").write_text(CONFIG, encoding="utf-8")
    return tmp_path


@pytest.fixture
def run(home, capsys):
    """Runs a command `hours` after NOW and returns everything it printed."""

    def call(*args: object, code: int = 0, hours: float = 0) -> str:
        got = cli.main([str(a) for a in args], clock=lambda: NOW + timedelta(hours=hours))
        out = capsys.readouterr()
        assert got == code, out
        return out.out + out.err

    return call


def seen(
    price: int | None, hours_ago: float = 0, source: str = "manual", item: str = "cpu", status: str = ""
) -> Observation:
    when = NOW - timedelta(hours=hours_ago)
    return Observation(item, source, status or ("ok" if price else "out_of_stock"), price, when)
