"""The live test requires the sibling SDK and demo mounted alongside the backend."""
import asyncio
import importlib.util
import os
import secrets
import socket
import subprocess
import sys
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import pytest
import uvicorn
from sqlalchemy import select

from app.main import app
from app.models.error_event import ErrorEvent
from app.schemas.ingest import ErrorIn


def test_python_contract():
    event = ErrorIn.model_validate_json(Path(__file__).with_name("python_event.json").read_bytes())
    assert event.frames[0].in_app and event.frames[0].file == "app.py"
    assert event.release == "python-demo-1"


LIVE = pytest.mark.skipif(os.getenv("TRIAGE_LIVE_DEMO") != "1", reason="Opt-in Gemini call")
ROOT = Path(__file__).resolve().parents[2]


@asynccontextmanager
async def live_project(monkeypatch, directory, release):
    monkeypatch.syspath_prepend(str(ROOT / "sdk-python" / "src"))
    from triage.cli import push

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
            monkeypatch.setenv("TRIAGE_RELEASE", release)
            for scope, variable in [("upload", "TRIAGE_UPLOAD_KEY"), ("telemetry", "TRIAGE_API_KEY")]:
                key = (await client.post(f"{project}/api-keys?scope={scope}")).json()["raw_key"]
                monkeypatch.setenv(variable, key)
            await asyncio.to_thread(push, directory, release)
            yield client, project
    finally:
        server.should_exit = True
        await running
        sock.close()


@LIVE
@pytest.mark.asyncio
async def test_live_demo(test_db, monkeypatch):
    directory = ROOT / "demo-app-python"
    async with live_project(monkeypatch, directory, "python-demo-1") as (client, project):
        import triage

        spec = importlib.util.spec_from_file_location("python_demo", directory / "app.py")
        demo = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(demo)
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


@LIVE
@pytest.mark.asyncio
@pytest.mark.parametrize("framework,error,route,expression", [
    ("flask", "KeyError", "/profile/<username>", 'user["email"]'),
    ("django", "ZeroDivisionError", "/average/<slug:category>/", "sum(scores) / len(scores)"),
])
async def test_native_demo(test_db, monkeypatch, framework, error, route, expression):
    directory = ROOT / f"demo-app-{framework}"
    release = f"{framework}-demo-1"
    async with live_project(monkeypatch, directory, release) as (client, project):
        # Each SDK owns its process hooks. Give the demo only its public reporting credentials.
        env = {name: os.environ[name] for name in ("TRIAGE_URL", "TRIAGE_RELEASE", "TRIAGE_API_KEY")}
        env["PYTHONPATH"] = str(ROOT / "sdk-python" / "src")
        await asyncio.to_thread(
            subprocess.run, [sys.executable, ROOT / "sdk-python/tests/exercise_wsgi.py", framework],
            env=env, cwd=directory, check=True, timeout=30,
        )
        incidents = (await client.get(f"{project}/incidents")).json()
        assert len(incidents) == 1
        incident = incidents[0]
        assert incident["name"] == error and incident["count"] == 3
        assert incident["file"] == "app.py" and incident["release"] == release
        source = (directory / "app.py").read_text().splitlines()
        assert expression in source[incident["line"] - 1]
        async with test_db() as session:
            event = (await session.execute(select(ErrorEvent))).scalar_one()
            assert event.method == "GET" and event.route == route

        target = f"{project}/incidents/{incident['id']}"
        context = (await client.get(f"{target}/context")).json()
        assert context["snapshot_match"] == "release" and context["matched_file"] == "app.py"
        response = await client.post(f"{target}/repair")
        assert response.status_code == 201
        result = response.json()
        print(framework, error, incident["line"], result["status"], result["attempts"],
              result.get("diff"), result.get("error"), result.get("verification_logs"))
        assert result["status"] == "static_passed"
        assert result["snapshot_id"] == context["snapshot_id"]
        assert result["patched_file"] == "app.py" and expression in result["diff"]
        history = (await client.get(f"{target}/repairs")).json()
        assert history[0]["id"] == result["id"] and history[0]["diff"] == result["diff"]
