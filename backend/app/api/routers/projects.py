import logging
import os
import shutil
from datetime import datetime, timezone
from typing import List
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy import func
from starlette.concurrency import run_in_threadpool

from app.api.deps import get_db, get_current_user
from app.models.user import User
from app.models.project import Project
from typing import Literal
from app.models.api_key import ApiKey
from app.models.error_event import ErrorEvent
from app.api.routers import snapshots
from app.api.routers.snapshots import resolve_incident_snapshot
from app.models.scan import Scan
from app.models.finding import Finding
from app.schemas.project import ProjectCreate, ProjectOut
from app.schemas.api_key import ApiKeyOut, ApiKeyCreatedOut
from app.schemas.ingest import IncidentOut, IncidentContextOut
from app.core.security import generate_api_key
from app.core.context_slicer import match_snapshot_path, read_file_from_snapshot, slice_code_context, normalize_raw_path
from app.core.llm import ProviderError
from app.core.rag import retrieve_relevant_docs

router = APIRouter()

MAX_ACTIVE_KEYS_PER_PROJECT = 5

@router.get("", response_model=List[ProjectOut])
async def list_projects(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    result = await db.execute(
        select(Project).where(Project.user_id == current_user.id).order_by(Project.created_at.asc())
    )
    return result.scalars().all()

@router.post("", response_model=ProjectOut, status_code=status.HTTP_201_CREATED)
async def create_project(
    project_in: ProjectCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    project = Project(name=project_in.name.strip(), user_id=current_user.id)
    db.add(project)
    await db.commit()
    await db.refresh(project)
    return project

@router.get("/{project_id}", response_model=ProjectOut)
async def get_project(
    project_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    result = await db.execute(
        select(Project).where(Project.id == project_id, Project.user_id == current_user.id)
    )
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    return project

@router.delete("/{project_id}", status_code=status.HTTP_200_OK)
async def delete_project(
    project_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    result = await db.execute(
        select(Project).where(Project.id == project_id, Project.user_id == current_user.id)
    )
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    await db.delete(project)
    await db.commit()
    # After the commit, so a failed delete never loses archives that are still referenced
    try:
        await run_in_threadpool(shutil.rmtree, os.path.join(snapshots.STORAGE_DIR, str(project_id)))
    except FileNotFoundError:
        pass
    except OSError:
        logging.getLogger(__name__).exception("Archive cleanup failed for deleted project %s", project_id)
    return {"message": "Project deleted successfully", "id": project_id}

@router.post("/{project_id}/api-keys", response_model=ApiKeyCreatedOut, status_code=status.HTTP_201_CREATED)
async def create_api_key(
    project_id: int,
    scope: Literal["telemetry", "upload"] = "telemetry",
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    # Verify project ownership and lock row to serialize concurrent key creations
    result = await db.execute(
        select(Project)
        .where(Project.id == project_id, Project.user_id == current_user.id)
        .with_for_update()
    )
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    # Limit active keys per project (max 5)
    active_count_res = await db.execute(
        select(func.count(ApiKey.id)).where(
            ApiKey.project_id == project.id,
            ApiKey.revoked_at.is_(None)
        )
    )
    active_count = active_count_res.scalar() or 0
    if active_count >= MAX_ACTIVE_KEYS_PER_PROJECT:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Active API key limit reached (maximum {MAX_ACTIVE_KEYS_PER_PROJECT} active keys per project). Revoke an existing key first."
        )

    raw_key, prefix, key_hash = generate_api_key()
    api_key = ApiKey(
        scope=scope,
        project_id=project.id,
        prefix=prefix,
        key_hash=key_hash,
    )
    db.add(api_key)
    await db.commit()
    await db.refresh(api_key)

    return ApiKeyCreatedOut(
        id=api_key.id,
        project_id=api_key.project_id,
        prefix=api_key.prefix,
        raw_key=raw_key,
        scope=api_key.scope,
        created_at=api_key.created_at,
    )

@router.get("/{project_id}/api-keys", response_model=List[ApiKeyOut])
async def list_api_keys(
    project_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    # Verify project ownership
    result = await db.execute(
        select(Project).where(Project.id == project_id, Project.user_id == current_user.id)
    )
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    keys_result = await db.execute(
        select(ApiKey)
        .where(ApiKey.project_id == project.id)
        .order_by(ApiKey.created_at.desc())
    )
    return keys_result.scalars().all()

@router.delete("/{project_id}/api-keys/{key_id}")
async def revoke_api_key(
    project_id: int,
    key_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    # Verify project ownership
    result = await db.execute(
        select(Project).where(Project.id == project_id, Project.user_id == current_user.id)
    )
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    # Verify key belongs to this project
    key_result = await db.execute(
        select(ApiKey).where(ApiKey.id == key_id, ApiKey.project_id == project.id)
    )
    api_key = key_result.scalar_one_or_none()
    if not api_key:
        raise HTTPException(status_code=404, detail="API key not found")

    if not api_key.revoked_at:
        api_key.revoked_at = datetime.now(timezone.utc)
        await db.commit()

    return {"message": "API key revoked successfully", "id": key_id}

@router.get("/{project_id}/incidents", response_model=List[IncidentOut])
async def list_project_incidents(
    project_id: int,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    # Verify project ownership
    result = await db.execute(
        select(Project).where(Project.id == project_id, Project.user_id == current_user.id)
    )
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    incidents_res = await db.execute(
        select(ErrorEvent)
        .where(ErrorEvent.project_id == project.id)
        .order_by(ErrorEvent.last_seen.desc())
        .limit(limit)
        .offset(offset)
    )
    return incidents_res.scalars().all()


@router.get("/{project_id}/incidents/{incident_id}/context", response_model=IncidentContextOut)
async def get_incident_context(
    project_id: int,
    incident_id: int,
    snapshot_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    result = await db.execute(
        select(Project).where(Project.id == project_id, Project.user_id == current_user.id)
    )
    project = result.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    inc_res = await db.execute(
        select(ErrorEvent).where(ErrorEvent.id == incident_id, ErrorEvent.project_id == project.id)
    )
    incident = inc_res.scalar_one_or_none()
    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")

    snapshot, match = await resolve_incident_snapshot(db, incident, snapshot_id)
    if snapshot is None:
        return IncidentContextOut(incident=incident, stack=incident.stack, snapshot_match=match)

    matched_file = None
    enclosing_symbol = None
    start_line = None
    end_line = None
    imports: List[str] = []
    code_slice = None

    if incident.file:
        matched_file = match_snapshot_path(incident.file, snapshot.tree or [])
        if matched_file:
            code = read_file_from_snapshot(snapshot.archive_path, matched_file)
            if code is not None:
                sliced = slice_code_context(code, matched_file, incident.line)
                enclosing_symbol = sliced["enclosing_symbol"]
                start_line = sliced["start_line"]
                end_line = sliced["end_line"]
                imports = sliced["imports"]
                code_slice = sliced["code_slice"]

    # Correlate with latest static scan findings
    correlated_findings: List[Finding] = []
    scan_res = await db.execute(
        select(Scan)
        .where(Scan.project_id == project.id, Scan.snapshot_id == snapshot.id, Scan.status == "completed")
        .order_by(Scan.started_at.desc())
        .limit(1)
    )
    latest_scan = scan_res.scalar_one_or_none()
    target_match = matched_file or normalize_raw_path(incident.file)
    if latest_scan and target_match:
        findings_res = await db.execute(
            select(Finding).where(Finding.scan_id == latest_scan.id)
        )
        all_findings = findings_res.scalars().all()
        for f in all_findings:
            f_norm = normalize_raw_path(f.file) or ""
            if f_norm == target_match or target_match.endswith("/" + f_norm) or f_norm.endswith("/" + target_match):
                if incident.line is None or abs(f.line - incident.line) <= 10:
                    correlated_findings.append(f)

    query = f"{incident.name}: {incident.message} in {target_match or ''}".strip()
    try:
        related_docs = await retrieve_relevant_docs(
            project.id, query, db, top_k=3, snapshot_id=snapshot.id
        )
    except ProviderError as exc:
        logging.getLogger(__name__).warning("Document retrieval failed (%s)", type(exc).__name__)
        related_docs = []

    return IncidentContextOut(
        incident=incident,
        stack=incident.stack,
        snapshot_id=snapshot.id,
        snapshot_match=match,
        matched_file=matched_file,
        enclosing_symbol=enclosing_symbol,
        start_line=start_line,
        end_line=end_line,
        imports=imports,
        code_slice=code_slice,
        correlated_findings=correlated_findings,
        related_docs=related_docs,
    )

