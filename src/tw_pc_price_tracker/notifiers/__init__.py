"""Where alerts go. Each alert is stored first, then handed to every enabled notifier."""

import os
import sys
from collections.abc import Sequence
from datetime import timedelta
from pathlib import Path
from typing import Protocol

from ..models import AlertEvent, TrackerError, Watchlist
from ..storage import Store
from .console import Console
from .file import File
from .webhook import Webhook, is_exposed


class Notifier(Protocol):
    name: str

    def send(self, event: AlertEvent) -> bool:
        """Whether it worked. Never raises for a failed delivery."""
        ...


def enabled(watchlist: Watchlist) -> list[Notifier]:
    """Raises before anything is written when the webhook is switched on without its address."""
    settings = watchlist.notifiers
    found: list[Notifier] = []
    if settings["console"]["enabled"]:
        found.append(Console())
    if settings["file"]["enabled"]:
        found.append(File(Path(settings["file"]["path"])))
    if settings["webhook"]["enabled"]:
        name, secret = settings["webhook"]["url_env"], settings["webhook"]["secret_env"]
        url = os.environ.get(name, "").strip()
        if not url:
            raise TrackerError(f"webhook 已啟用，但環境變數 {name} 沒有設定")
        if not url.startswith(("https://", "http://")):
            raise TrackerError(f"環境變數 {name} 的內容不是網址")
        if is_exposed(url):
            print(f"警告：環境變數 {name} 是 http 網址，通知內容會不加密傳送，請改用 https", file=sys.stderr)
        found.append(Webhook(url, os.environ.get(secret, "").strip()))
    return found


def dispatch(store: Store, events: Sequence[AlertEvent], notifiers: Sequence[Notifier], cooldown_hours: int) -> int:
    """Returns how many alerts went out. The same alert within the cooldown is stored but not sent."""
    sent = 0
    for event in events:
        last = store.last_sent(event)
        suppressed = last is not None and event.created_at - last < timedelta(hours=cooldown_hours)
        alert_id = store.add_alert(event, suppressed=suppressed)
        if suppressed:
            continue
        sent += 1
        results = []
        for notifier in notifiers:
            results.append(notifier.send(event))
            if not results[-1]:
                print(f"通知沒有送出（{notifier.name}），可以用 alerts 指令查看內容", file=sys.stderr)
        if any(results):
            store.mark_delivered(alert_id)
    return sent
