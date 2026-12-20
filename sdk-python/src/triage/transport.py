import json
import threading
import time
from collections import deque
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .dedupe import Window


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def post(url, key, body, content_type, timeout):
    request = Request(url, data=body, headers={"Content-Type": content_type, "X-API-Key": key})
    try:
        with build_opener(NoRedirect).open(request, timeout=timeout) as response:
            return response.read(65536)
    except HTTPError as exc:
        exc.close()
        raise


def encode(event):
    # PostgreSQL text cannot store NUL characters.
    event = {k: v.replace("\0", "\ufffd") if isinstance(v, str) else v for k, v in event.items()}
    event["frames"] = [{k: v.replace("\0", "\ufffd") if isinstance(v, str) else v
                        for k, v in frame.items()} for frame in event["frames"]]
    while True:
        body = json.dumps(event, ensure_ascii=False, separators=(",", ":")).encode("utf-8", "replace")
        if len(body) < 65536:
            return body
        if len(event["stack"]) > 512:
            event["stack"] = event["stack"][:len(event["stack"]) // 2]
        elif event["frames"]:
            event["frames"] = event["frames"][:len(event["frames"]) // 2]
        else:
            raise ValueError("Payload exceeds server limit")


class Sender:
    def __init__(self, url, key, window=1.0, capacity=100):
        self.url = url.rstrip("/") + "/ingest/error"
        self.key = key
        self.window = Window(window, capacity)
        self.queue = deque(maxlen=capacity)
        self.lock = threading.Condition()
        self.busy = False
        self.failed = False
        self.worker = threading.Thread(target=self._run, daemon=True, name="triage-sender")
        self.worker.start()

    def _enqueue(self, event):
        if len(self.queue) == self.queue.maxlen:
            self.failed = True
        self.queue.append(event)

    def submit(self, event):
        with self.lock:
            self.window.add(event, time.monotonic(), self._enqueue)
            self.lock.notify_all()

    def _run(self):
        while True:
            with self.lock:
                delay = self.window.drain(time.monotonic(), self._enqueue)
                if not self.queue:
                    self.lock.wait(delay)
                    continue
                self.busy = True
                event = self.queue.popleft()
            failed = False
            try:
                post(self.url, self.key, encode(event), "application/json", 1.5)
            except Exception:
                failed = True
            with self.lock:
                self.failed |= failed
                self.busy = False
                self.lock.notify_all()

    def flush(self, timeout):
        with self.lock:
            self.window.drain(float("inf"), self._enqueue)
            self.lock.notify_all()
            if not self.lock.wait_for(lambda: not self.busy and not self.queue, timeout):
                return False
            ok = not self.failed
            self.failed = False
            return ok
