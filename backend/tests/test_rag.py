"""
Tests for Feature 8 (Indexing Phase) — RAG Document Loader, Splitter, and pgvector Indexing.
"""
from __future__ import annotations

import os
import tempfile
import uuid
import zipfile
from unittest.mock import AsyncMock, patch

import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport

from app.main import app
from app.api.deps import get_current_user
from app.core.rag import extract_doc_files, split_text, EMBEDDING_DIM
from app.models.user import User
from app.models.project import Project
from app.models.snapshot import Snapshot


def test_split_text_overlap():
    text = "A" * 1000
    chunks = split_text(text, chunk_size=500, overlap=80)
    assert len(chunks) == 3
    assert len(chunks[0]) == 500
    assert len(chunks[1]) == 500
    assert len(chunks[2]) == 160


def test_extract_doc_files_filters_appropriately():
    with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as tmp:
        with zipfile.ZipFile(tmp, "w") as zf:
            zf.writestr("README.md", "# My Project\nUse AsyncSession.")
            zf.writestr("package.json", '{"name": "demo"}')
            zf.writestr("node_modules/pkg/README.md", "ignored")
            zf.writestr("src/index.js", "console.log('not a doc')")
        zip_path = tmp.name

    try:
        docs = extract_doc_files(zip_path)
        paths = [d[0] for d in docs]
        assert "README.md" in paths
        assert "package.json" in paths
        assert "node_modules/pkg/README.md" not in paths
        assert "src/index.js" not in paths
    finally:
        if os.path.exists(zip_path):
            os.remove(zip_path)


@pytest_asyncio.fixture
async def db_session(test_db):
    async with test_db() as session:
        yield session


@pytest_asyncio.fixture
async def user(db_session) -> User:
    u = User(email=f"rag_{uuid.uuid4().hex[:6]}@test.com", password_hash="x")
    db_session.add(u)
    await db_session.commit()
    await db_session.refresh(u)
    return u


@pytest_asyncio.fixture
async def other_user(db_session) -> User:
    u = User(email=f"other_rag_{uuid.uuid4().hex[:6]}@test.com", password_hash="x")
    db_session.add(u)
    await db_session.commit()
    await db_session.refresh(u)
    return u


@pytest_asyncio.fixture
async def project(db_session, user: User) -> Project:
    p = Project(name="rag-project", user_id=user.id)
    db_session.add(p)
    await db_session.commit()
    await db_session.refresh(p)
    return p


def make_client(current_user: User) -> AsyncClient:
    app.dependency_overrides[get_current_user] = lambda: current_user
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


@pytest.mark.asyncio
async def test_index_and_status(test_db, db_session, user, project):
    with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as tmp:
        with zipfile.ZipFile(tmp, "w") as zf:
            zf.writestr("README.md", "# Triage Demo\nAlways use api.ts for HTTP calls.")
            zf.writestr("package.json", '{"name": "demo", "version": "1.0.0"}')
        zip_path = tmp.name

    try:
        snap = Snapshot(
            id=str(uuid.uuid4()),
            project_id=project.id,
            sha256="rag123",
            file_count=2,
            total_bytes=100,
            tree=[{"path": "README.md", "size": 50}, {"path": "package.json", "size": 50}],
            archive_path=zip_path,
        )
        db_session.add(snap)
        await db_session.commit()

        fake_vec = [0.1] * EMBEDDING_DIM
        with patch("app.core.rag.embed_texts", new_callable=AsyncMock) as mock_embed:
            mock_embed.side_effect = lambda texts, **kwargs: [fake_vec for _ in texts]

            async with make_client(user) as client:
                resp = await client.post(f"/projects/{project.id}/rag/index")
                assert resp.status_code == 200, resp.text
                data = resp.json()
                assert data["files_indexed"] == 2
                assert data["chunks_indexed"] == 2

                status_resp = await client.get(f"/projects/{project.id}/rag/status")
                assert status_resp.status_code == 200
                s_data = status_resp.json()
                assert s_data["indexed_files"] == 2
                assert s_data["indexed_chunks"] == 2
                assert s_data["snapshot_id"] == snap.id
    finally:
        if os.path.exists(zip_path):
            os.remove(zip_path)


@pytest.mark.asyncio
async def test_rag_ownership_check(test_db, other_user, project):
    async with make_client(other_user) as client:
        resp = await client.post(f"/projects/{project.id}/rag/index")
        assert resp.status_code == 404


@pytest.mark.asyncio
async def test_rag_search_ranks_by_cosine_similarity(test_db, db_session, user, project):
    from app.models.doc_chunk import DocChunk

    snap = Snapshot(
        id=str(uuid.uuid4()),
        project_id=project.id,
        sha256="search123",
        file_count=1,
        total_bytes=100,
        tree=[{"path": "README.md", "size": 100}],
        archive_path="/tmp/nonexistent.zip",
    )
    db_session.add(snap)
    await db_session.flush()

    # Orthogonal vectors: vec_a = [1, 0, 0...], vec_b = [0, 1, 0...]
    vec_a = [1.0] + [0.0] * (EMBEDDING_DIM - 1)
    vec_b = [0.0, 1.0] + [0.0] * (EMBEDDING_DIM - 2)

    db_session.add_all([
        DocChunk(
            project_id=project.id,
            snapshot_id=snap.id,
            source_file="README.md",
            chunk_index=0,
            content="Database convention: always use AsyncSession.",
            embedding=vec_a,
        ),
        DocChunk(
            project_id=project.id,
            snapshot_id=snap.id,
            source_file="package.json",
            chunk_index=0,
            content="Frontend dependencies list.",
            embedding=vec_b,
        ),
    ])
    await db_session.commit()

    # Query vector matches vec_a
    with patch("app.core.rag.embed_texts", new_callable=AsyncMock, return_value=[vec_a]):
        async with make_client(user) as client:
            resp = await client.get(f"/projects/{project.id}/rag/search?q=database+session&k=2")
            assert resp.status_code == 200, resp.text
            data = resp.json()
            assert data["query"] == "database session"
            assert len(data["results"]) == 2
            assert data["results"][0]["source_file"] == "README.md"
            assert data["results"][0]["score"] > data["results"][1]["score"]

