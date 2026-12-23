"""Where prices come from. Nothing here opens a connection: no shop is asked automatically."""

from urllib.parse import quote

from ..models import WatchItem

COOLPC_URL = "https://www.coolpc.com.tw/evaluate.php"


def links(item: WatchItem) -> list[tuple[str, str]]:
    """Pages for the user to open and look at."""
    words = " ".join(item.keywords)
    return [("原價屋 線上估價", COOLPC_URL), ("欣亞 搜尋", f"https://www.sinya.com.tw/search/0?keyword={quote(words)}")]
