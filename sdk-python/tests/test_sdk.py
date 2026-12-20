import asyncio
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from unittest.mock import patch

import triage
from triage.cli import archive
from triage.dedupe import Window
from triage.frames import extract_frames, _frame, _STDLIB
from triage.integrations.asgi import TriageMiddleware
from triage.scrub import scrub
from triage.transport import encode, Sender


def crash():
    raise KeyError("missing")


class SDK(unittest.TestCase):
    def test_frames(self):
        root = Path(__file__).resolve().parents[1]
        try:
            crash()
        except KeyError as exc:
            frames = extract_frames(exc, root)
        self.assertEqual([f["function"] for f in frames], ["crash", "test_frames"])
        self.assertEqual(frames[0]["file"], "tests/test_sdk.py")
        self.assertTrue(frames[0]["in_app"])
        for name in ("<string>", "<frozen foo>", root / "site-packages/x.py",
                     root / "dist-packages/x.py", root.parent / "other.py", _STDLIB / "os.py"):
            self.assertFalse(_frame(str(name), 1, "f", root)["in_app"])

    def test_scrub(self):
        result = scrub('a@foo.org Bearer abc ?api_key=hunter&key=x "password":"abc" ey1234567890.ABCDEFGHIJ.1234567890')
        self.assertEqual(result, '[EMAIL] Bearer [REDACTED] ?api_key=[REDACTED]&key=[REDACTED] "password":"[REDACTED]" [JWT]')

    def test_limits(self):
        big = "\x00" * 20000
        event = triage._event(ValueError(big), Path.cwd(), big, big, big, big)
        event.update(stack=big[:16000], frames=[dict(file=big[:500])] * 50)
        data = encode(event)
        self.assertLess(len(data), 65536)
        self.assertNotIn("\0", json.loads(data)["message"])
        for name, size in dict(message=2000, stack=16000, route=500, method=10,
                               environment=50, release=100, frames=50).items():
            self.assertLessEqual(len(json.loads(data)[name]), size)

    def test_batches(self):
        sent = []
        window = Window(1, 10)
        for _ in range(20):
            window.add(triage._event(ValueError("same"), Path.cwd()), 0, sent.append)
        self.assertEqual([e["count"] for e in sent], [1])
        window.drain(1, sent.append)
        self.assertEqual([e["count"] for e in sent], [1, 19])

    def test_excludes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("a.py", ".env", "b/.env.dev", "b/test.PEM", "b/a.key", "b/node_modules/y",
                         "b/dist/y", "b/build/y", ".venv/python", "b/.git/config", "b/ignored.txt",
                         "__pycache__/demo", "b/.gitignore", ".gitignore"):
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("")
            (root / ".gitignore").write_text("!.env\n")
            (root / "b/.gitignore").write_text("*.txt\n")
            with zipfile.ZipFile(io.BytesIO(archive(root))) as z:
                self.assertEqual(set(z.namelist()), {"a.py", ".gitignore", "b/.gitignore"})

    def test_middleware(self):
        async def broken(scope, receive, send):
            raise ValueError("boom")
        with patch("triage.integrations.asgi.capture_exception") as report:
            for kind in ["http", "websocket"]:
                with self.assertRaises(ValueError):
                    asyncio.run(TriageMiddleware(broken)({"type": kind}, None, None))
            report.assert_called_once()

    def test_hook_chaining_and_idempotence(self):
        subprocess.run([sys.executable, "-c", """
import triage, sys
called = []
sys.excepthook = lambda *args: called.append(1)
assert triage.init("test")
hook = sys.excepthook
assert triage.init("test") and hook is sys.excepthook
triage.capture_exception = lambda e: called.append(2)
triage.flush = lambda: called.append(3)
hook(ValueError, ValueError(), None)
assert called == [2, 3, 1]
"""], check=True, timeout=10)

    def test_network_failures(self):
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                if self.path.startswith("/hang"):
                    time.sleep(2)
                else:
                    self.send_response(500)
                    self.end_headers()

            def log_message(self, *args):
                pass

        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server, socket.socket() as closed:
            closed.bind(("127.0.0.1", 0))
            threading.Thread(target=server.serve_forever, daemon=True).start()
            url = f"http://127.0.0.1:{server.server_port}"
            for endpoint in [f"http://127.0.0.1:{closed.getsockname()[1]}", url, url + "/hang"]:
                sender = Sender(endpoint, "test")
                with patch.object(triage, "_sender", sender), patch.object(triage, "_config", dict(root=Path.cwd())):
                    start = time.monotonic()
                    self.assertTrue(triage.capture_exception(ValueError("demo")))
                    self.assertFalse(triage.flush(.2))
                    self.assertLess(time.monotonic() - start, 1)
            server.shutdown()
