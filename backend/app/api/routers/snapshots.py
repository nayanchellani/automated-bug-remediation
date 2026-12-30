import hashlib
import io
import os
import zipfile
import zlib
from pathlib import PurePosixPath
from datetime import datetime, timezone
from typing import List

from fastapi import BackgroundTasks, APIRouter, Depends, HTTPException, UploadFile, File, Form, status
from starlette.concurrency import run_in_threadpool
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.api.deps import get_db, get_upload_project, get_current_user
from app.models.user import User
from app.models.project import Project
from app.models.snapshot import Snapshot
from app.models.error_event import ErrorEvent
from app.models.dependency import Dependency
from app.schemas.snapshot import SnapshotOut, SnapshotListItem, SnapshotSummary, DependencyOut
from app.core.manifest_parser import MANIFEST_NAMES, MAX_MANIFEST_BYTES, parse_manifests
from app.core.index_jobs import enqueue, ensure_index
from app.core.rag import clean_cache

router = APIRouter()

MAX_ARCHIVE = 20 * 1024 * 1024          # 20 MB compressed limit
MAX_UNCOMPRESSED = 100 * 1024 * 1024    # 100 MB zip-bomb guard
MAX_FILES = 5000                         # 5,000 files limit
MAX_SNAPSHOTS_TO_KEEP = 3               # Keep latest 3 snapshots per project
STORAGE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "storage"))

BLOCKED = (".env", ".pem", ".key", "id_rsa", ".p12", ".pfx")

def _filter_archive(data: bytes):
    # 2. Verify valid zip format
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except (zipfile.BadZipFile, ValueError, EOFError):
        raise HTTPException(status_code=422, detail="Invalid archive file")

    # 3. Zip bomb & file count check
    infos = [i for i in zf.infolist() if not i.is_dir()]
    if len(infos) > MAX_FILES or sum(i.file_size for i in infos) > MAX_UNCOMPRESSED:
        raise HTTPException(status_code=413, detail="Uncompressed size or file count exceeds safety limits")

    # Rebuild even clean archives. Comments, extra fields and trailing data
    # in the original container must never reach permanent storage.
    tree = []
    manifests = {}
    total_uncompressed_bytes = 0
    clean = io.BytesIO()
    seen = set()
    try:
        with zf, zipfile.ZipFile(clean, "w") as output:
            for info in infos:
                path = info.filename.replace("\\", "/")
                p = PurePosixPath(path)
                if (p.is_absolute() or ".." in p.parts or ":" in path
                        or str(p) != path or path in seen or path == "."):
                    raise HTTPException(422, "Unsafe path or duplicate entry in archive")
                seen.add(path)
                if any(part.lower().rstrip(" .").startswith(BLOCKED)
                       or part.lower().rstrip(" .").endswith(BLOCKED) for part in p.parts):
                    continue
                content = zf.read(info)
                output.writestr(zipfile.ZipInfo(path), content, compress_type=zipfile.ZIP_DEFLATED)
                tree.append({"path": path, "size": len(content)})
                total_uncompressed_bytes += len(content)
                if p.name in MANIFEST_NAMES and len(content) < MAX_MANIFEST_BYTES:
                    manifests[path] = content.decode("utf-8", "ignore")
    except (RuntimeError, ValueError, EOFError, zipfile.BadZipFile, zlib.error) as exc:
        raise HTTPException(422, "Invalid archive entry") from exc
    data = clean.getvalue()
    if len(data) > MAX_ARCHIVE:
        raise HTTPException(413, "Filtered archive exceeds 20 MiB")
    archive_sha = hashlib.sha256(data).hexdigest()
    return data, archive_sha, tree, manifests, total_uncompressed_bytes


@router.post("/snapshots", status_code=status.HTTP_201_CREATED, response_model=SnapshotOut)
async def upload_snapshot(
    background: BackgroundTasks,
    file: UploadFile = File(...),
    release: str | None = Form(None, max_length=100),
    project: Project = Depends(get_upload_project),
    db: AsyncSession = Depends(get_db)
):
    # 1. Read archive with size cap
    data = await file.read(MAX_ARCHIVE + 1)
    if len(data) > MAX_ARCHIVE:
        raise HTTPException(status_code=413, detail="Archive exceeds 20MB limit")

    data, archive_sha, tree, manifests, total_uncompressed_bytes = await run_in_threadpool(_filter_archive, data)
    # 5. Parse dependencies server-side
    parsed_deps = await run_in_threadpool(parse_manifests, manifests)

    # 6. Save archive safely to storage directory
    project_storage = os.path.join(STORAGE_DIR, str(project.id))
    os.makedirs(project_storage, exist_ok=True)
    archive_file_path = os.path.join(project_storage, f"{archive_sha}.zip")
    with open(archive_file_path, "wb") as f:
        f.write(data)

    now = datetime.now(timezone.utc)
    snapshot = Snapshot(
        project_id=project.id,
        created_at=now,
        release=(release or "").strip() or None,
        sha256=archive_sha,
        file_count=len(tree),
        total_bytes=total_uncompressed_bytes,
        tree=tree,
        archive_path=archive_file_path,
    )
    project = await db.get(Project, project.id, with_for_update=True, populate_existing=True)
    enqueue(snapshot, project)
    db.add(snapshot)
    await db.flush()

    for dep_data in parsed_deps:
        dep = Dependency(
            snapshot_id=snapshot.id,
            ecosystem=dep_data["ecosystem"],
            name=dep_data["name"],
            version=dep_data["version"],
            is_dev=dep_data["is_dev"],
            source_file=dep_data["source_file"],
            kind=dep_data["kind"],
            incomplete_lock=dep_data["incomplete_lock"],
        )
        db.add(dep)

    # 7. Prune older snapshots beyond retention limit
    past_snapshots_res = await db.execute(
        select(Snapshot)
        .where(Snapshot.project_id == project.id)
        .order_by(Snapshot.created_at.desc(), Snapshot.id.desc())
    )
    past_snapshots = past_snapshots_res.scalars().all()
    if len(past_snapshots) > MAX_SNAPSHOTS_TO_KEEP:
        # Identical re-pushes share one {sha}.zip: never delete a file a kept snapshot still uses
        kept_paths = {s.archive_path for s in past_snapshots[:MAX_SNAPSHOTS_TO_KEEP]}
        for old_snap in past_snapshots[MAX_SNAPSHOTS_TO_KEEP:]:
            try:
                if old_snap.archive_path not in kept_paths and os.path.exists(old_snap.archive_path):
                    os.remove(old_snap.archive_path)
            except Exception:
                pass
            await db.delete(old_snap)

        await db.flush()
        await clean_cache(db, project.id)

    await db.commit()
    await db.refresh(snapshot)
    if snapshot.index_status == "pending":
        background.add_task(ensure_index, db.bind, snapshot.project_id, snapshot.id)
    return snapshot

async def resolve_incident_snapshot(
    db: AsyncSession, incident: ErrorEvent, snapshot_id: str | None,
) -> tuple[Snapshot | None, str]:
    query = select(Snapshot).where(Snapshot.project_id == incident.project_id)
    if snapshot_id is not None:
        result = await db.execute(query.where(Snapshot.id == snapshot_id))
        snapshot = result.scalar_one_or_none()
        if not snapshot:
            raise HTTPException(status_code=404, detail="Snapshot not found")
        match = "manual"
    else:
        if not incident.release_scoped:
            return None, "ambiguous"
        if not incident.release:
            return None, "unmatched"
        result = await db.execute(query.where(Snapshot.release == incident.release).limit(2))
        candidates = result.scalars().all()
        if not candidates:
            return None, "unmatched"
        if len(candidates) > 1:
            return None, "ambiguous"
        snapshot = candidates[0]
        match = "release"
    if not os.path.isfile(snapshot.archive_path):
        return None, "unavailable"
    return snapshot, match


@router.get("/projects/{project_id}/snapshots", response_model=List[SnapshotListItem])
async def list_snapshots(
    project_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    owner = await db.scalar(
        select(Project.id).where(Project.id == project_id, Project.user_id == current_user.id)
    )
    if owner is None:
        raise HTTPException(status_code=404, detail="Project not found")
    result = await db.execute(
        select(Snapshot).where(Snapshot.project_id == project_id)
        .order_by(Snapshot.created_at.desc(), Snapshot.id.desc())
    )
    return [
        SnapshotListItem(
            **SnapshotSummary.model_validate(snap).model_dump(),
            available=os.path.isfile(snap.archive_path),
        )
        for snap in result.scalars()
    ]


@router.get("/projects/{project_id}/snapshots/latest", response_model=SnapshotOut)
async def get_latest_snapshot(
    project_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    # Verify project ownership
    res = await db.execute(
        select(Project).where(Project.id == project_id, Project.user_id == current_user.id)
    )
    project = res.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    snap_res = await db.execute(
        select(Snapshot)
        .where(Snapshot.project_id == project.id)
        .order_by(Snapshot.created_at.desc(), Snapshot.id.desc())
        .limit(1)
    )
    latest_snapshot = snap_res.scalar_one_or_none()
    if not latest_snapshot:
        raise HTTPException(status_code=404, detail="No snapshots found for this project")

    return latest_snapshot

@router.get("/projects/{project_id}/dependencies", response_model=List[DependencyOut])
async def get_latest_dependencies(
    project_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    # Verify project ownership
    res = await db.execute(
        select(Project).where(Project.id == project_id, Project.user_id == current_user.id)
    )
    project = res.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    # Get latest snapshot
    snap_res = await db.execute(
        select(Snapshot)
        .where(Snapshot.project_id == project.id)
        .order_by(Snapshot.created_at.desc())
        .limit(1)
    )
    latest_snapshot = snap_res.scalar_one_or_none()
    if not latest_snapshot:
        return []

    deps_res = await db.execute(
        select(Dependency)
        .where(Dependency.snapshot_id == latest_snapshot.id)
        .order_by(Dependency.name.asc())
    )
    return deps_res.scalars().all()
