"""Run one native demo in a fresh SDK process with real loopback HTTP requests."""
from http.client import HTTPConnection
import importlib
from pathlib import Path
import sys
from threading import Thread
from wsgiref.simple_server import make_server

import triage


def exercise(framework):
    sys.path.insert(0, str(Path.cwd()))
    demo = importlib.import_module("app")
    if framework == "flask":
        application = demo.app
        demo.install(application)
        path = "/profile/test-user"
    else:
        application = demo.application
        demo.install()
        path = "/average/test-group/"

    with make_server("127.0.0.1", 0, application) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            for route, expected in [("/missing", 404)] + [(path, 500)] * 3:
                conn = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                try:
                    conn.request("GET", route)
                    response = conn.getresponse()
                    response.read()
                    assert response.status == expected, response.status
                finally:
                    conn.close()
        finally:
            server.shutdown()
            thread.join()
    assert triage.flush(timeout=5), "Telemetry delivery failed"


if __name__ == "__main__":
    exercise(sys.argv[1])
