"""Appends alerts to a file, one JSON object per line."""

import json
from pathlib import Path

from ..models import AlertEvent


class File:
    name = "file"

    def __init__(self, path: Path) -> None:
        self.path = path

    def send(self, event: AlertEvent) -> bool:
        try:
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(event.payload, ensure_ascii=False) + "\n")
        except OSError:
            return False
        return True
