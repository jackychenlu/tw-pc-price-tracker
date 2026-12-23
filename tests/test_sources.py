import pytest
from conftest import FIXTURES, NOW

from tw_pc_price_tracker.models import TrackerError, WatchItem
from tw_pc_price_tracker.sources import coolpc, links, manual
from tw_pc_price_tracker.sources.matching import Candidate, contains, pick

PAGE = (FIXTURES / "coolpc_synthetic.html").read_text(encoding="utf-8")


def item(*keywords, category="other", exclude=()):
    return WatchItem("a", "甲", category, keywords, exclude)


@pytest.mark.parametrize(
    ("name", "keyword", "expected"),
    [
        ("｛AMD R7 9700X｝盒裝", "9700X", True),
        ("AMD R7 9700X3D", "9700X3D", True),
        ("RTX5060Ti 16G", "RTX 5060 Ti", True),
        ("RTX 5060 TI", "rtx5060ti", True),
        ("PRIME-RTX5060TI-O16G", "16GB", True),
        ("SSD 1TB", "1T", True),
        ("雙通16G*2", "16G*2", True),
        ("記憶體 132G", "32G", False),
        ("D5-15600", "5600", False),
        ("PCIe 5.16", "16", False),
        ("RTX5060", "RTX5060Ti", False),
        ("ＲＴＸ５０６０", "RTX5060", True),
        ("任何", " ", False),
    ],
)
def test_keywords(name, keyword, expected):
    assert contains(name, keyword) == expected


def test_picking():
    def c(name, price):
        return Candidate(name, price, "")

    found = [c("卡 16G 長名字", 100), c("卡 16G", 100), c("卡 16G 白", 120), c("【展示品】卡 16G", 10), c("卡 8G", 5)]
    assert pick(item("卡", "16G"), found) == found[1]
    assert pick(item("卡", "16G", exclude=("長", "卡 16G")), found) is None
    assert pick(item("展示品", "16G"), found) == found[3]
    assert pick(item("沒有"), found) is None


def test_page():
    products = coolpc.parse(PAGE)
    assert len(products) == 7
    cpu = coolpc.find(item("9700X", category="cpu", exclude=("9700X3D",)), products)
    assert (cpu.price, cpu.raw_price_text, cpu.section) == (9900, "$10800↘$9900", "處理器 CPU")
    assert coolpc.find(item("9700X3D", category="cpu"), products).price == 14000
    gpu = coolpc.find(item("RTX 5060 Ti", "16GB", category="gpu"), products)
    assert (gpu.price, gpu.name) == (20500, "｛虛構 PRIME-RTX5060TI-O16G｝")
    assert coolpc.find(item("9700X", category="ram"), products) is None


def test_page_as_browsers_save_it():
    assert len(coolpc.parse(coolpc.decode(PAGE.encode("cp950")))) == 7
    assert len(coolpc.parse(coolpc.decode(PAGE.encode("utf-8")))) == 7
    # with every tag closed and every attribute quoted
    saved = '<table><tr><td class="t">處理器 CPU</td><td><select><option value="2" class="g">虛構, $500 ★</option></select></td></tr></table>'
    assert coolpc.parse(saved) == [Candidate("虛構", 500, "$500", "處理器 CPU")]


@pytest.mark.parametrize(
    "page", ["", "<html>別的網頁</html>", "<option>沒有價格</option>", "<option>免費, $0</option>"]
)
def test_other_pages(page):
    with pytest.raises(TrackerError, match="找不到商品價格"):
        coolpc.parse(page)


def test_too_big(tmp_path):
    path = tmp_path / "video.html"
    with path.open("wb") as f:
        f.truncate(coolpc.MAX_BYTES)
    assert len(coolpc.read(path)) == coolpc.MAX_BYTES
    with path.open("wb") as f:
        f.truncate(coolpc.MAX_BYTES * 1000)
    with pytest.raises(TrackerError, match="20 MB"):
        coolpc.read(path)


def test_links():
    assert "RTX%205060%2616G" in links(item("RTX 5060&16G"))[1][1]


def test_csv(tmp_path):
    path = tmp_path / "p.csv"
    path.write_text(
        "\ufeffitem_id,price_twd,observed_at,note\n"
        'a,"12,900",2026-12-20,門市\n'
        "a,100,,\n"
        "b,100,,\n"
        "a,abc,,\n"
        "a,100,2030-01-01,\n"
        "a,100,昨天,\n"
        "a,12,900,,\n",
        encoding="utf-8",
    )
    found, problems = manual.read_csv(path, {"a"}, NOW)
    assert [(o.price_twd, o.note) for o in found] == [(12900, "門市"), (100, "")]
    assert found[0].observed_at.isoformat() == "2026-12-19T16:00:00+00:00" and found[1].observed_at == NOW
    assert [p.split("：")[0] for p in problems] == [f"第 {n} 行" for n in (4, 5, 6, 7, 8)]


@pytest.mark.parametrize("data", [b"", b"a,b\n1,2\n", b"item_id,price_twd,extra\n", "品名".encode("utf-16")])
def test_wrong_csv(tmp_path, data):
    path = tmp_path / "p.csv"
    path.write_bytes(data)
    with pytest.raises(TrackerError):
        manual.read_csv(path, {"a"}, NOW)
