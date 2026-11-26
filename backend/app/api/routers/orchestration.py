from __future__ import annotations

from typing import List
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db, get_current_user
from app.models.user import User
from app.models.project import Project
from app.models.snapshot import Snapshot
from app.models.orchestrated_scan import OrchestratedScan
from app.schemas.orchestration import OrchestratedScanOut
from app.core.orchestrator import run_orchestrated_scan_stream

router = APIRouter(prefix="/projects", tags=["orchestration"])


async def _get_owned_project(project_id: int, user: User, db: AsyncSession) -> Project:
    res = await db.execute(select(Project).where(Project.id == project_id))
    project = res.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    if project.user_id != user.id:
        raise HTTPException(status_code=403, detail="Forbidden")
    return project


@router.post("/{project_id}/orchestration/run")
async def run_orchestration(
    project_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    await _get_owned_project(project_id, current_user, db)

    snap_res = await db.execute(
        select(Snapshot)
        .where(Snapshot.project_id == project_id)
        .order_by(Snapshot.created_at.desc())
        .limit(1)
    )
    snapshot = snap_res.scalar_one_or_none()
    if not snapshot:
        raise HTTPException(
            status_code=404,
            detail="No snapshot found for this project — push one with `npx triage push` first",
        )

    return StreamingResponse(
        run_orchestrated_scan_stream(project_id, snapshot, db),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/{project_id}/orchestration/latest", response_model=OrchestratedScanOut)
async def get_latest_orchestration(
    project_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    await _get_owned_project(project_id, current_user, db)

    res = await db.execute(
        select(OrchestratedScan)
        .where(OrchestratedScan.project_id == project_id)
        .order_by(OrchestratedScan.started_at.desc())
        .limit(1)
    )
    orch = res.scalar_one_or_none()
    if not orch:
        raise HTTPException(status_code=404, detail="No orchestrated scan found for this project")
    return orch


@router.get("/{project_id}/orchestration/history", response_model=List[OrchestratedScanOut])
async def list_orchestration_history(
    project_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    await _get_owned_project(project_id, current_user, db)

    res = await db.execute(
        select(OrchestratedScan)
        .where(OrchestratedScan.project_id == project_id)
        .order_by(OrchestratedScan.started_at.desc())
        .limit(10)
    )
    return res.scalars().all()
