"""Reads a copy of CoolPC's estimate page that the user saved with a browser."""

import re
from html.parser import HTMLParser
from pathlib import Path

from ..models import TrackerError, WatchItem
from . import COOLPC_URL
from .matching import Candidate, pick

NAME = "coolpc"
MAX_BYTES = 20_000_000  # the real page is about 1 MB

# the words in the page's section titles for each category; other categories are looked for everywhere
SECTIONS = {
    "cpu": ("處理器",),
    "motherboard": ("主機板",),
    "ram": ("記憶體",),
    "gpu": ("顯示卡",),
    "ssd": ("固態硬碟",),
    "hdd": ("傳統內接硬碟",),
    "psu": ("電源供應器",),
    "case": ("機殼(",),
    "cooler": ("散熱器", "水冷"),
    "monitor": ("螢幕",),
}

# "name, $46990↘$43900 ◆ ★": after an arrow comes the price that counts now
_OPTION = re.compile(r"^(?P<name>.+),\s*(?P<text>\$(?P<old>\d+)(?:\s*[↘↗]\s*\$?(?P<new>\d+))?)(?!\d)")


class _Page(HTMLParser):
    """Collects the options of every list. The page leaves many tags open, so a new option ends the one before."""

    def __init__(self) -> None:
        super().__init__()
        self.products: list[Candidate] = []
        self.sections: set[str] = set()
        self._section = ""
        self._title: list[str] | None = None
        self._option: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._end_option()
        self._end_title()
        values = dict(attrs)
        if tag == "td" and values.get("class") == "t":
            self._title = []
        elif tag == "option" and "disabled" not in values:
            self._option = []

    def handle_endtag(self, tag: str) -> None:
        if tag in ("option", "optgroup", "select"):
            self._end_option()
        self._end_title()

    def handle_data(self, data: str) -> None:
        if self._option is not None:
            self._option.append(data)
        elif self._title is not None:
            self._title.append(data)

    def close(self) -> None:
        super().close()
        self._end_option()

    def _end_title(self) -> None:
        if self._title is not None:
            self._section = "".join(self._title).strip()
            self.sections.add(self._section)
            self._title = None

    def _end_option(self) -> None:
        if self._option is None:
            return
        text = " ".join("".join(self._option).split())
        self._option = None
        match = _OPTION.match(text)
        if match and int(match["new"] or match["old"]) > 0:
            price = int(match["new"] or match["old"])
            self.products.append(Candidate(match["name"].strip(), price, match["text"], self._section))


def read(path: Path) -> bytes:
    """Never takes in more than the limit, whatever the file turns out to be."""
    with path.open("rb") as f:
        data = f.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise TrackerError(f"{path} 超過 {MAX_BYTES // 1_000_000} MB，不像是原價屋的估價頁。請確認選對檔案")
    return data


def decode(data: bytes) -> str:
    """Browsers save the page in its own encoding or in UTF-8, and say which in the page."""
    declared = re.search(rb"charset=[\"']?([\w-]+)", data[:4096], re.I)
    names = ["utf-8-sig", *([declared[1].decode().lower()] if declared else []), "cp950"]
    for name in names:
        try:
            return data.decode("cp950" if name == "big5" else name)
        except (UnicodeDecodeError, LookupError):
            continue
    return data.decode("cp950", "replace")


def parse(html: str) -> list[Candidate]:
    page = _Page()
    page.feed(html)
    page.close()
    if not page.products:
        raise TrackerError(
            f"檔案裡找不到商品價格。請用瀏覽器開 {COOLPC_URL}，選「另存新檔 → 網頁，僅 HTML」。"
            "如果存的就是這一頁，可能是網站改版了"
        )
    return page.products


def find(item: WatchItem, products: list[Candidate]) -> Candidate | None:
    words = SECTIONS.get(item.category)
    return pick(item, [p for p in products if words is None or any(w in p.section for w in words)])
