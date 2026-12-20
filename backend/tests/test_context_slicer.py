"""
Tests for Feature 7 — Runtime Correlation & AST Context Slicing.
"""
from __future__ import annotations

import io
import os
import tempfile
import uuid
import zipfile
from datetime import datetime, timezone

import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport

from app.main import app
from app.api.deps import get_current_user
from unittest.mock import patch

from app.core.context_slicer import match_snapshot_path, slice_code_context, normalize_raw_path
from app.models.user import User
from app.models.project import Project
from app.models.error_event import ErrorEvent
from app.models.snapshot import Snapshot
from app.models.scan import Scan
from app.models.finding import Finding


# ---------------------------------------------------------------------------
# Unit tests for path matching & AST slicing
# ---------------------------------------------------------------------------

def test_normalize_and_match_path():
    tree = [
        {"path": "server.js", "size": 1200},
        {"path": "public/Counter.jsx", "size": 800},
        {"path": "src/utils/helper.ts", "size": 400},
    ]

    assert normalize_raw_path(r"D:\code\demo-app\server.js") == "code/demo-app/server.js"
    assert match_snapshot_path(r"D:\code\demo-app\server.js", tree) == "server.js"
    assert match_snapshot_path("http://localhost:3001/public/Counter.jsx?t=123", tree) == "public/Counter.jsx"
    assert match_snapshot_path("/app/src/utils/helper.ts", tree) == "src/utils/helper.ts"
    assert match_snapshot_path("/app/nonexistent.js", tree) is None


def test_slice_code_context_js():
    sample_js = "\n".join([
        "const express = require('express')",
        "const app = express()",
        "",
        "app.get('/ok', (req, res) => {",
        "  res.send('ok')",
        "})",
        "",
        "app.get('/crash-reference-error', (req, res) => {",
        "  // Intentionally crash",
        "  nonExistentService.performAction()",
        "  res.send('Success')",
        "})",
    ])
    res = slice_code_context(sample_js, "server.js", 10)
    assert "const express = require('express')" in res["imports"]
    assert res["enclosing_symbol"] == "app.get('/crash-reference-error')"
    assert res["start_line"] == 8
    assert res["end_line"] == 12
    assert "> 10 |   nonExistentService.performAction()" in res["code_slice"]


def test_slice_code_context_python():
    sample_py = "\n".join([
        "import os",
        "from fastapi import FastAPI",
        "",
        "def healthy():",
        "    return True",
        "",
        "def crash_fn():",
        "    x = 1",
        "    return missing_var",
    ])
    res = slice_code_context(sample_py, "main.py", 9)
    assert "import os" in res["imports"]
    assert res["enclosing_symbol"] == "def crash_fn"
    assert res["start_line"] == 7
    assert "> 9 |     return missing_var" in res["code_slice"]


# ---------------------------------------------------------------------------
# Integration tests for GET /projects/{id}/incidents/{incident_id}/context
# ---------------------------------------------------------------------------

@pytest_asyncio.fixture
async def db_session(test_db):
    async with test_db() as session:
        yield session


@pytest_asyncio.fixture
async def user(db_session) -> User:
    u = User(email=f"ctx_{uuid.uuid4().hex[:6]}@test.com", password_hash="x")
    db_session.add(u)
    await db_session.commit()
    await db_session.refresh(u)
    return u


@pytest_asyncio.fixture
async def other_user(db_session) -> User:
    u = User(email=f"other_ctx_{uuid.uuid4().hex[:6]}@test.com", password_hash="x")
    db_session.add(u)
    await db_session.commit()
    await db_session.refresh(u)
    return u


@pytest_asyncio.fixture
async def project(db_session, user: User) -> Project:
    p = Project(name="ctx-project", user_id=user.id)
    db_session.add(p)
    await db_session.commit()
    await db_session.refresh(p)
    return p


def make_client(current_user: User) -> AsyncClient:
    app.dependency_overrides[get_current_user] = lambda: current_user
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


@pytest.mark.asyncio
async def test_get_incident_context_correlates_snapshot_and_findings(test_db, db_session, user, project):
    sample_js = "\n".join([
        "const express = require('express')",
        "app.get('/crash', (req, res) => {",
        "  nonExistentService.performAction()",
        "})",
    ])

    with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as tmp:
        with zipfile.ZipFile(tmp, "w") as zf:
            zf.writestr("server.js", sample_js)
        zip_path = tmp.name

    try:
        now = datetime.now(timezone.utc)
        snap = Snapshot(
            id=str(uuid.uuid4()),
            project_id=project.id,
            sha256="deadbeef",
            file_count=1,
            total_bytes=len(sample_js),
            tree=[{"path": "server.js", "size": len(sample_js)}],
            archive_path=zip_path,
        )
        db_session.add(snap)
        await db_session.flush()

        inc = ErrorEvent(
            project_id=project.id,
            fingerprint="fp-123",
            name="ReferenceError",
            message="nonExistentService is not defined",
            stack="ReferenceError: nonExistentService is not defined\n    at D:\\demo\\server.js:3:3",
            file=r"D:\demo\server.js",
            line=3,
            count=2,
            first_seen=now,
            last_seen=now,
        )
        db_session.add(inc)

        scan = Scan(
            id=str(uuid.uuid4()),
            project_id=project.id,
            snapshot_id=snap.id,
            status="completed",
            started_at=now,
            finished_at=now,
            files_analyzed=1,
            finding_count=1,
        )
        db_session.add(scan)
        await db_session.flush()

        finding = Finding(
            scan_id=scan.id,
            type="lint",
            severity="warning",
            rule="no-undef",
            file="server.js",
            line=3,
            column=3,
            message="'nonExistentService' is not defined",
            snippet="nonExistentService.performAction()",
        )
        db_session.add(finding)
        await db_session.commit()
        await db_session.refresh(inc)
        newer = Snapshot(project_id=project.id, sha256="different", file_count=0, total_bytes=0,
                         tree=[], archive_path=zip_path)
        db_session.add(newer)
        await db_session.commit()

        async with make_client(user) as client:
            with patch("app.api.routers.repair.run_finding_repair_loop") as generate:
                generate.return_value = dict(id="test", project_id=project.id, status="unverified",
                                             attempts=1, created_at=now)
                result = await client.post(f"/projects/{project.id}/findings/{finding.id}/repair")
                assert result.status_code == 201
                assert generate.await_args.args[2].id == snap.id
            resp = await client.get(f"/projects/{project.id}/incidents/{inc.id}/context", params={"snapshot_id": snap.id})

        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["snapshot_match"] == "manual"
        assert data["matched_file"] == "server.js"
        assert data["enclosing_symbol"] == "app.get('/crash')"
        assert "> 3 |   nonExistentService.performAction()" in data["code_slice"]
        assert "const express = require('express')" in data["imports"]
        assert len(data["correlated_findings"]) == 1
        assert data["correlated_findings"][0]["rule"] == "no-undef"
    finally:
        if os.path.exists(zip_path):
            os.remove(zip_path)


@pytest.mark.asyncio
async def test_get_incident_context_ownership_404(test_db, db_session, other_user, project):
    now = datetime.now(timezone.utc)
    inc = ErrorEvent(
        project_id=project.id,
        fingerprint="fp-404",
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
        resp = await client.get(f"/projects/{project.id}/incidents/{inc.id}/context")
    assert resp.status_code == 404
