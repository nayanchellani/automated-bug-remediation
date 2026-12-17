"""
Integration tests for Feature 9 — AI Repair Loop & Sandbox Verification.
"""
from __future__ import annotations

import os
import tempfile
import uuid
import zipfile
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport

from app.main import app
from app.api.deps import get_current_user
from app.models.user import User
from app.models.project import Project
from app.models.error_event import ErrorEvent
from app.models.snapshot import Snapshot


@pytest_asyncio.fixture
async def db_session(test_db):
    async with test_db() as session:
        yield session


@pytest_asyncio.fixture
async def user(db_session) -> User:
    u = User(email=f"rep_{uuid.uuid4().hex[:6]}@test.com", password_hash="x")
    db_session.add(u)
    await db_session.commit()
    await db_session.refresh(u)
    return u


@pytest_asyncio.fixture
async def other_user(db_session) -> User:
    u = User(email=f"other_rep_{uuid.uuid4().hex[:6]}@test.com", password_hash="x")
    db_session.add(u)
    await db_session.commit()
    await db_session.refresh(u)
    return u


@pytest_asyncio.fixture
async def project(db_session, user: User) -> Project:
    p = Project(name="repair-project", user_id=user.id)
    db_session.add(p)
    await db_session.commit()
    await db_session.refresh(p)
    return p


def make_client(current_user: User) -> AsyncClient:
    app.dependency_overrides[get_current_user] = lambda: current_user
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


@pytest.mark.asyncio
async def test_repair_loop_verifies_on_retry(test_db, db_session, user, project):
    original_js = "\n".join([
        "const express = require('express')",
        "const app = express()",
        "app.get('/crash', (req, res) => {",
        "  nonExistentService.performAction()",
        "  res.send('ok')",
        "})",
    ])
    bad_patch = "const x = ;"  # syntax error -> fails attempt 1
    good_patch = "\n".join([
        "const express = require('express')",
        "const app = express()",
        "app.get('/crash', (req, res) => {",
        "  res.send('ok')",
        "})",
    ])

    with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as tmp:
        with zipfile.ZipFile(tmp, "w") as zf:
            zf.writestr("server.js", original_js)
        zip_path = tmp.name

    try:
        now = datetime.now(timezone.utc)
        snap = Snapshot(
            id=str(uuid.uuid4()),
            project_id=project.id,
            sha256="rep123",
            file_count=1,
            total_bytes=len(original_js),
            tree=[{"path": "server.js", "size": len(original_js)}],
            archive_path=zip_path,
        )
        db_session.add(snap)

        inc = ErrorEvent(
            project_id=project.id,
            fingerprint="fp-rep",
            name="ReferenceError",
            message="nonExistentService is not defined",
            stack="ReferenceError\n  at server.js:4:3",
            file="server.js",
            line=4,
            count=1,
            first_seen=now,
            last_seen=now,
        )
        db_session.add(inc)
        await db_session.commit()
        await db_session.refresh(inc)

        with patch("app.core.repair.call_gemini_repair", new_callable=AsyncMock) as mock_ai:
            mock_ai.side_effect = [
                {"root_cause": "bad try", "patched_code": bad_patch},
                {"root_cause": "Removed undefined nonExistentService call", "patched_code": good_patch},
            ]

            async with make_client(user) as client:
                resp = await client.post(f"/projects/{project.id}/incidents/{inc.id}/repair")
                assert resp.status_code == 201, resp.text
                data = resp.json()
                assert data["status"] == "verified"
                assert data["attempts"] == 2
                assert data["patched_file"] == "server.js"
                assert "-  nonExistentService.performAction()" in data["diff"]

                hist = await client.get(f"/projects/{project.id}/incidents/{inc.id}/repairs")
                assert hist.status_code == 200
                assert len(hist.json()) == 1
    finally:
        if os.path.exists(zip_path):
            os.remove(zip_path)


@pytest.mark.asyncio
async def test_repair_ownership_check(test_db, db_session, other_user, project):
    now = datetime.now(timezone.utc)
    inc = ErrorEvent(
        project_id=project.id,
        fingerprint="fp-rep-403",
        name="Error",
        message="boom",
        stack="Error: boom",
        count=1,
        first_seen=now,
        last_seen=now,
    )
    db_session.add(inc)
    await db_session.commit()
    await db_session.refresh(inc)

    async with make_client(other_user) as client:
        resp = await client.post(f"/projects/{project.id}/incidents/{inc.id}/repair")
        assert resp.status_code == 403
