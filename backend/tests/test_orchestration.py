"""
Integration tests for Feature 6 — Scan Orchestration & SSE Streaming.
"""
from __future__ import annotations

import json
import uuid
from unittest.mock import AsyncMock, patch

import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport

from app.main import app
from app.api.deps import get_current_user
from app.models.user import User
from app.models.project import Project
from app.models.snapshot import Snapshot
from app.models.dependency import Dependency
from app.core.osv import AuditResult, OSVVuln
from app.core.orchestrator import calculate_health_score


@pytest_asyncio.fixture
async def db_session(test_db):
    async with test_db() as session:
        yield session


@pytest_asyncio.fixture
async def user(db_session) -> User:
    u = User(
        email=f"orch_{uuid.uuid4().hex[:6]}@test.com",
        password_hash="x",
    )
    db_session.add(u)
    await db_session.commit()
    await db_session.refresh(u)
    return u


@pytest_asyncio.fixture
async def other_user(db_session) -> User:
    u = User(
        email=f"other_orch_{uuid.uuid4().hex[:6]}@test.com",
        password_hash="x",
    )
    db_session.add(u)
    await db_session.commit()
    await db_session.refresh(u)
    return u


@pytest_asyncio.fixture
async def project(db_session, user: User) -> Project:
    p = Project(name="orch-project", user_id=user.id)
    db_session.add(p)
    await db_session.commit()
    await db_session.refresh(p)
    return p


@pytest_asyncio.fixture
async def snapshot_with_deps(db_session, project: Project) -> Snapshot:
    snap = Snapshot(
        id=str(uuid.uuid4()),
        project_id=project.id,
        sha256="abc123",
        file_count=1,
        total_bytes=100,
        tree=[],
        archive_path="/tmp/nonexistent.zip",
    )
    db_session.add(snap)
    await db_session.flush()
    db_session.add(
        Dependency(
            snapshot_id=snap.id,
            ecosystem="npm",
            name="express",
            version="4.17.1",
            is_dev=False,
            source_file="package.json",
        )
    )
    await db_session.commit()
    await db_session.refresh(snap)
    return snap


def make_client(current_user: User) -> AsyncClient:
    app.dependency_overrides[get_current_user] = lambda: current_user
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def test_calculate_health_score_bounds():
    assert calculate_health_score([], []) == 100

    vulns = [
        OSVVuln("1", "a", "npm", "1.0", "2.0", "CRITICAL", "s", None),
        OSVVuln("2", "b", "npm", "1.0", "2.0", "HIGH", "s", None),
    ]
    findings = [{"type": "syntax", "severity": "error"}]
    # 100 - 20 - 10 - 10 = 60
    assert calculate_health_score(vulns, findings) == 60

    # Floor at 0
    many_critical = [OSVVuln(str(i), "a", "npm", "1.0", "2.0", "CRITICAL", "s", None) for i in range(10)]
    assert calculate_health_score(many_critical, []) == 0


@pytest.mark.asyncio
async def test_orchestration_sse_stream_and_history(test_db, user, project, snapshot_with_deps):
    mock_vulns = [
        OSVVuln("GHSA-1", "express", "npm", "4.17.1", "4.18.2", "HIGH", "vuln", None)
    ]
    mock_findings = [
        {
            "type": "lint",
            "severity": "warning",
            "rule": "no-undef",
            "file": "index.js",
            "line": 1,
            "column": 1,
            "message": "'x' is not defined",
            "snippet": "x = 1",
        }
    ]

    with patch("app.core.orchestrator.batch_query", new_callable=AsyncMock, return_value=AuditResult(mock_vulns)), \
         patch("app.core.orchestrator.run_analysis", return_value=(1, mock_findings, None)):
        async with make_client(user) as client:
            resp = await client.post(f"/projects/{project.id}/orchestration/run")
            assert resp.status_code == 200
            assert "text/event-stream" in resp.headers.get("content-type", "")
            body = resp.text
            assert "event: stage_start" in body
            assert "event: stage_complete" in body
            assert "event: scan_complete" in body

            # Latest endpoint should return persisted record
            latest = await client.get(f"/projects/{project.id}/orchestration/latest")
            assert latest.status_code == 200
            data = latest.json()
            assert data["status"] == "completed"
            assert data["total_findings"] == 2
            assert data["health_score"] == 87  # 100 - 10 (HIGH) - 3 (warning)

            # History endpoint
            hist = await client.get(f"/projects/{project.id}/orchestration/history")
            assert hist.status_code == 200
            assert len(hist.json()) == 1


@pytest.mark.asyncio
async def test_orchestration_ownership_check(test_db, other_user, project, snapshot_with_deps):
    async with make_client(other_user) as client:
        resp = await client.post(f"/projects/{project.id}/orchestration/run")
        assert resp.status_code == 404
