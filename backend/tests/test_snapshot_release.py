"""Offline checks for release matching and incident grouping."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException, Request

from app.api.routers.ingest import ingest_error
from app.api.routers.snapshots import resolve_incident_snapshot
from app.schemas.ingest import ErrorIn


@pytest.mark.asyncio
async def test_release_grouping():
    async def fingerprint(release):
        db = AsyncMock()
        payload = ErrorIn(name="Error", message="boom", stack="trace", release=release)
        request = Request({"type": "http", "headers": [], "path": "/ingest/error"})
        await ingest_error(request=request, payload=payload, project=SimpleNamespace(id=1), db=db)
        params = db.execute.await_args.args[0].compile().params
        assert params["release_scoped"]
        return params["fingerprint"]

    assert await fingerprint("v1") == await fingerprint(" v1 ")
    assert len({await fingerprint(v) for v in ("v1", "v2", None)}) == 3


@pytest.mark.asyncio
async def test_snapshot_selection(tmp_path):
    db = AsyncMock()
    incident = SimpleNamespace(project_id=4, release=None, release_scoped=True)
    assert await resolve_incident_snapshot(db, incident, None) == (None, "unmatched")
    incident.release = "v1"
    incident.release_scoped = False
    assert await resolve_incident_snapshot(db, incident, None) == (None, "ambiguous")
    db.execute.assert_not_awaited()

    incident.release_scoped = True
    result = MagicMock()
    db.execute.return_value = result
    archive = tmp_path / "archive.zip"
    snap = SimpleNamespace(archive_path=archive)
    result.scalars.return_value.all.return_value = [snap]
    assert await resolve_incident_snapshot(db, incident, None) == (None, "unavailable")
    archive.touch()
    assert await resolve_incident_snapshot(db, incident, None) == (snap, "release")
    assert db.execute.await_args.args[0].compile().params["project_id_1"] == 4
    assert db.execute.await_args.args[0].compile().params["release_1"] == "v1"

    result.scalars.return_value.all.return_value = [snap, snap]
    assert await resolve_incident_snapshot(db, incident, None) == (None, "ambiguous")
    result.scalar_one_or_none.return_value = snap
    assert await resolve_incident_snapshot(db, incident, "chosen") == (snap, "manual")
    assert db.execute.await_args.args[0].compile().params == {"id_1": "chosen", "project_id_1": 4}

    result.scalar_one_or_none.return_value = None
    with pytest.raises(HTTPException) as exc:
        await resolve_incident_snapshot(db, incident, "pruned")
    assert exc.value.status_code == 404


def test_hidden_file_cannot_alias_allowed_source(tmp_path):
    from zipfile import ZipFile
    from app.core.context_slicer import match_snapshot_path, read_file_from_snapshot

    path = tmp_path / "source.zip"
    with ZipFile(path, "w") as z:
        z.writestr(".env.js", "hidden")
        z.writestr("env.js", "public")
    assert read_file_from_snapshot(path, "env.js") == "public"
    assert match_snapshot_path("app.js", [{"path": "a/app.js"}, {"path": "b/app.js"}]) is None
