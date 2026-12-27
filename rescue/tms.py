import json
import http.client
import random
import threading
import time
import urllib.error
import urllib.request
from collections import deque

BASE = "https://d2fx6o52qv8n2b.cloudfront.net"


class TmsError(Exception):
    pass


class Client:
    """One limiter per key, shared across polling and conversation requests."""
    _lock = threading.Lock()
    _windows = {}

    def __init__(self, key, base=BASE):
        self.key = key
        self.base = base.rstrip("/")

    def _reserve(self):
        while True:
            with self._lock:
                q = self._windows.setdefault(self.key, deque())
                now = time.monotonic()
                while q and now - q[0] >= 60:
                    q.popleft()
                if len(q) < 28:
                    q.append(now)
                    return
                delay = 60 - (now - q[0]) + 0.05
            time.sleep(delay)

    def request(self, path, payload=None, key=None):
        headers = {"Authorization": "Bearer " + self.key, "Accept": "application/json"}
        body = None
        if payload is not None:
            body = json.dumps(payload, ensure_ascii=False).encode()
            headers["Content-Type"] = "application/json"
            if not key:
                raise ValueError("Writes require a stable operation key")
            headers["Idempotency-Key"] = key
        for attempt in range(6):
            self._reserve()
            req = urllib.request.Request(self.base + path, data=body, headers=headers)
            try:
                with urllib.request.urlopen(req, timeout=20) as response:
                    return json.load(response)
            except urllib.error.HTTPError as exc:
                if exc.code != 429 and not 500 <= exc.code < 600:
                    raise TmsError("TMS rejected request (HTTP %s)" % exc.code) from None
                try:
                    retry = float(exc.headers.get("Retry-After", 0))
                except ValueError:
                    retry = 0
            except (OSError, ValueError, http.client.HTTPException):
                retry = 0
            if attempt < 5:
                time.sleep(max(retry, min(16, 0.5 * 2 ** attempt) + random.random() * 0.3))
        raise TmsError("TMS temporarily unavailable; retry the same operation")

    def events(self, awb=None):
        from urllib.parse import urlencode
        page = 1
        while page:
            params = {"status": "open", "page": page, "per_page": 50}
            if awb:
                params["awb"] = awb
            result = self.request("/v1/ndr?" + urlencode(params))
            yield from result["data"]
            page = result.get("next_page")
