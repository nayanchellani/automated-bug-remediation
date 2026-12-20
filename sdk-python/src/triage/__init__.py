"""Best-effort Python exception capture. No network I/O on the capture path."""
import asyncio
import atexit
import os
import sys
import threading
from pathlib import Path

from .frames import extract_frames
from .scrub import scrub
from .transport import Sender

_sender = None
_init_lock = threading.Lock()
_config = {}


def _event(exc, root, environment=None, release=None, route=None, method=None):
    frames = extract_frames(exc, root)
    name = type(exc).__name__[:200]
    message = scrub(str(exc))[:2000]
    # Do not include locals, source lines, or absolute filesystem paths.
    stack = "\n".join([f"{name}: {message}"] + [
        f'  File "{f["file"]}", line {f["line"]}, in {f["function"]}' for f in frames
    ])
    return dict(name=name, message=message, stack=stack[:16000], frames=frames,
                route=scrub(route or "")[:500] or None, method=(method or "")[:10] or None,
                environment=(environment or "")[:50] or None, release=(release or "")[:100] or None,
                count=1)


def capture_exception(exc=None, *, route=None, method=None):
    try:
        if exc is None:
            exc = sys.exc_info()[1]
        if _sender is None or not isinstance(exc, Exception):
            return False
        _sender.submit(_event(exc, **_config, route=route, method=method))
        return True
    except Exception:
        return False


def flush(timeout=2.0):
    """Drain pending batches and wait up to timeout seconds for delivery."""
    try:
        return _sender is None or _sender.flush(timeout)
    except Exception:
        return False


def _install_asyncio():
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    previous = loop.get_exception_handler()
    if getattr(previous, "_triage_handler", False):
        return

    def handler(loop, context):
        if context.get("exception") is not None:
            capture_exception(context["exception"])
        if previous:
            previous(loop, context)
        else:
            loop.default_exception_handler(context)

    handler._triage_handler = True
    loop.set_exception_handler(handler)


def init(api_key=None, *, url=None, project_root=None, environment=None, release=None,
         dedupe_window=1.0):
    """Initialize once per process. Call inside a running loop to hook asyncio tasks."""
    global _sender, _config
    try:
        with _init_lock:
            if _sender is None:
                key = api_key or os.getenv("TRIAGE_API_KEY")
                if not key:
                    return False
                endpoint = url or os.getenv("TRIAGE_URL") or "http://localhost:8000"
                _config = dict(root=Path(project_root or os.getcwd()).resolve(),
                               environment=environment, release=release)
                _sender = Sender(endpoint, key, max(0.0, float(dedupe_window)))
                previous = sys.excepthook
                previous_thread = threading.excepthook

                def hook(kind, exc, tb):
                    capture_exception(exc)
                    flush()
                    previous(kind, exc, tb)

                def thread_hook(args):
                    capture_exception(args.exc_value)
                    previous_thread(args)

                sys.excepthook = hook
                threading.excepthook = thread_hook
                atexit.register(flush)
            _install_asyncio()
            return True
    except Exception:
        return False
