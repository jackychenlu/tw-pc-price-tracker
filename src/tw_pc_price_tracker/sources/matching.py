"""Picks the product that an item on the watchlist means from a list of products."""

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass

from ..models import WatchItem

# not the plain part on its own: deposits, preorders, used goods and prices that need another purchase
ALWAYS_EXCLUDED = (
    "訂金",
    "預購",
    "福利品",
    "展示品",
    "展示機",
    "二手",
    "整新",
    "拆封",
    "加購",
    "搭購",
    "套裝",
    "限搭機",
)


@dataclass(frozen=True)
class Candidate:
    name: str
    price: int
    raw_price_text: str
    section: str = ""


def _plain(text: str) -> str:
    """Without case and width, and with 16GB written as 16G: shops use both."""
    text = " ".join(unicodedata.normalize("NFKC", text).lower().split())
    return re.sub(r"(\d) ?([gt])b(?![a-z])", r"\1\2", text)


def contains(name: str, keyword: str) -> bool:
    """Whether the keyword is in the name, wherever the shop puts its spaces: RTX 5060 Ti is RTX5060Ti.

    A number must be the whole number: 32G is not in 132G, and R7 9700X has 9700X."""
    word = _plain(keyword).replace(" ", "")
    if not word:
        return False
    pattern = re.escape(word[0])
    for left, right in zip(word, word[1:], strict=False):
        # digits belong together, so a space is not skipped between them
        pattern += ("" if left.isdigit() and right.isdigit() else r"\s*") + re.escape(right)
    before = r"(?<!\d)(?<!\d\.)" if word[0].isdigit() else ""
    after = r"(?!\d)(?!\.\d)" if word[-1].isdigit() else ""
    return re.search(before + pattern + after, _plain(name)) is not None


def pick(item: WatchItem, candidates: Sequence[Candidate]) -> Candidate | None:
    """The cheapest product with every keyword and none of the excluded ones; of equal ones the shortest name."""
    excluded = (*item.exclude_keywords, *(w for w in ALWAYS_EXCLUDED if w not in item.keywords))
    found = [
        c
        for c in candidates
        if all(contains(c.name, k) for k in item.keywords) and not any(contains(c.name, k) for k in excluded)
    ]
    return min(found, key=lambda c: (c.price, len(c.name)), default=None)
