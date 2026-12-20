import asyncio
import io
import zipfile

import pytest
from httpx import AsyncClient, ASGITransport
from limits import RateLimitItemPerMinute

from app.main import app
from app.core import request_guard


@pytest.mark.asyncio
async def test_registration_race_and_key_permissions(test_db):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        body = {"email": "race@example.com", "password": "sample-only"}
        replies = await asyncio.gather(*(client.post("/auth/register", json=body) for _ in range(2)))
        assert sorted(r.status_code for r in replies) == [201, 400]
        token = (await client.post("/auth/login", json=body)).json()["access_token"]
        auth = {"Authorization": "Bearer " + token}
        projects = (await client.get("/projects", headers=auth)).json()
        assert len(projects) == 1
        url = f"/projects/{projects[0]['id']}/api-keys"
        telemetry = (await client.post(url, headers=auth)).json()
        upload = (await client.post(url + "?scope=upload", headers=auth)).json()
        assert telemetry["scope"] == "telemetry" and upload["scope"] == "upload"
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("app.py", "x = 1")
        response = await client.post("/snapshots", headers={"X-API-Key": telemetry["raw_key"]},
                                     files={"file": ("test.zip", buf.getvalue())})
        assert response.status_code == 403
        response = await client.post("/ingest/error", headers={"X-API-Key": upload["raw_key"]},
                                     json={"name": "Error", "message": "test", "stack": ""})
        assert response.status_code == 403


@pytest.mark.asyncio
async def test_origins_and_sizes():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        demo = {"Origin": "http://localhost:3000"}
        response = await client.post("/auth/refresh", headers=demo)
        assert response.status_code == 403
        assert "access-control-allow-origin" not in response.headers
        response = await client.options("/ingest/error", headers={
            **demo, "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "X-API-Key"})
        assert response.headers["access-control-allow-origin"] == demo["Origin"]
        assert "access-control-allow-credentials" not in response.headers
        response = await client.post("/auth/refresh", headers={"Origin": "http://localhost:5173"})
        assert response.headers["access-control-allow-credentials"] == "true"
        assert (await client.post("/snapshots", headers={"Content-Length": str(22 << 20)})).status_code == 413

        async def chunks():
            yield b'--abc\r\nContent-Disposition: form-data; name="file"; filename="project.zip"\r\n\r\n'
            for _ in range(21):
                yield b"x" * (1 << 20)
            pytest.fail("read past limit")

        response = await client.post("/snapshots", content=chunks(),
                                     headers={"Content-Type": "multipart/form-data; boundary=abc"})
        assert response.status_code == 413


@pytest.mark.asyncio
async def test_ip_limit_before_lookup(test_db, monkeypatch):
    monkeypatch.setattr(request_guard, "ip_limit", RateLimitItemPerMinute(2))
    transport = ASGITransport(app=app, client=("192.0.2.1", 1234))
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        responses = [await client.get("/sdk/validate", headers={"X-API-Key": str(n)}) for n in range(3)]
        assert [r.status_code for r in responses] == [401, 401, 429]
