"""Posts alerts as JSON to an address of the user's own. The only part of the program that uses the network."""

import hashlib
import hmac
import json
import urllib.error
import urllib.request
from http.client import HTTPException, HTTPMessage
from ipaddress import ip_address
from typing import IO
from urllib.parse import urlsplit

from .. import __version__
from ..models import AlertEvent

TIMEOUT = 10


def is_exposed(url: str) -> bool:
    """Whether the alerts would leave this computer without encryption."""
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
    except ValueError:
        return False  # not an address at all: sending will fail
    if parts.scheme != "http" or host == "localhost":
        return False
    try:
        return not ip_address(host).is_loopback
    except ValueError:
        return True


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """The address was chosen by the user; another one was not."""

    def redirect_request(
        self, req: urllib.request.Request, fp: IO[bytes], code: int, msg: str, headers: HTTPMessage, newurl: str
    ) -> None:
        return None


class Webhook:
    name = "webhook"

    def __init__(self, url: str, secret: str = "") -> None:
        self._url = url
        self._secret = secret

    def send(self, event: AlertEvent) -> bool:
        body = json.dumps(event.payload, ensure_ascii=False).encode()
        headers = {"Content-Type": "application/json", "User-Agent": f"tw-pc-price-tracker/{__version__}"}
        if self._secret:
            digest = hmac.new(self._secret.encode(), body, hashlib.sha256).hexdigest()
            headers["X-Tw-Pc-Price-Signature"] = f"sha256={digest}"
        try:
            request = urllib.request.Request(self._url, body, headers)
            with urllib.request.build_opener(_NoRedirect).open(request, timeout=TIMEOUT) as response:
                return 200 <= int(response.status) < 300
        except (OSError, ValueError, HTTPException):
            # the error can contain the address, so it is not shown
            return False
