"""Prints alerts."""

from ..models import AlertEvent


class Console:
    name = "console"

    def send(self, event: AlertEvent) -> bool:
        print(f"★ {event.message}")
        return True
