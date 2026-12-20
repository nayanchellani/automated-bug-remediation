"""The live test requires the sibling SDK and demo mounted alongside the backend."""
import asyncio
import importlib.util
import os
from pathlib import Path
import socket
import secrets

import httpx
import pytest
import uvicorn

from app.main import app
from app.schemas.ingest import ErrorIn


def test_python_contract():
    event = ErrorIn.model_validate_json(Path(__file__).with_name("python_event.json").read_bytes())
    assert event.frames[0].in_app and event.frames[0].file == "app.py"
    assert event.release == "python-demo-1"


@pytest.mark.skipif(os.getenv("TRIAGE_LIVE_DEMO") != "1", reason="Opt-in Gemini call")
@pytest.mark.asyncio
async def test_live_demo(test_db, monkeypatch):
    root = Path(__file__).resolve().parents[2]
    monkeypatch.syspath_prepend(str(root / "sdk-python" / "src"))
    import triage
    from triage.cli import push

    directory = root / "demo-app-python"
    spec = importlib.util.spec_from_file_location("python_demo", directory / "app.py")
    demo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(demo)
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    url = f"http://127.0.0.1:{sock.getsockname()[1]}"
    server = uvicorn.Server(uvicorn.Config(app, log_level="error", lifespan="off"))
    running = asyncio.create_task(server.serve(sockets=[sock]))
    try:
        for _ in range(100):
            if server.started:
                break
            await asyncio.sleep(.05)
        assert server.started
        async with httpx.AsyncClient(base_url=url, timeout=120) as client:
            user = {"email": "sdk@example.com", "password": secrets.token_urlsafe()}
            assert (await client.post("/auth/register", json=user)).status_code == 201
            token = (await client.post("/auth/login", json=user)).json()["access_token"]
            client.headers["Authorization"] = f"Bearer {token}"
            pid = (await client.get("/projects")).json()[0]["id"]
            project = f"/projects/{pid}"
            monkeypatch.setenv("TRIAGE_URL", url)
            monkeypatch.setenv("TRIAGE_RELEASE", "python-demo-1")
            for scope, variable in [("upload", "TRIAGE_UPLOAD_KEY"), ("telemetry", "TRIAGE_API_KEY")]:
                key = (await client.post(f"{project}/api-keys?scope={scope}")).json()["raw_key"]
                monkeypatch.setenv(variable, key)
            await asyncio.to_thread(push, directory, "python-demo-1")
            transport = httpx.ASGITransport(app=demo.app, raise_app_exceptions=False)
            async with demo.lifespan(demo.app), httpx.AsyncClient(transport=transport, base_url="http://demo") as local:
                for _ in range(20):
                    assert (await local.get("/key")).status_code == 500
                assert (await local.get("/attribute")).status_code == 500
                assert (await local.get("/manual")).json()["queued"]
                assert (await local.get("/task")).status_code == 200
                await asyncio.sleep(.2)
                assert await asyncio.to_thread(triage.flush, 5)
            incidents = (await client.get(f"{project}/incidents")).json()
            print([(i["name"], i["count"], i["file"], i["line"]) for i in incidents])
            assert len(incidents) == 4
            assert {i["name"] for i in incidents} == {"KeyError", "AttributeError", "ValueError", "RuntimeError"}
            key_error = next(i for i in incidents if i["name"] == "KeyError")
            assert key_error["count"] == 20 and key_error["file"] == "app.py"
            assert 'profile["email"]' in (directory / "app.py").read_text().splitlines()[key_error["line"] - 1]
            target = f"{project}/incidents/{key_error['id']}"
            context = (await client.get(f"{target}/context")).json()
            assert context["snapshot_match"] == "release" and context["matched_file"] == "app.py"
            result = (await client.post(f"{target}/repair")).json()
            print(result.get("status"), result.get("attempts"), result.get("diff"), result.get("error"))
            assert result["status"] == "static_passed"
    finally:
        server.should_exit = True
        await running
        sock.close()
