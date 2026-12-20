from __future__ import annotations

import os
from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db, get_current_user
from app.api.routers.snapshots import resolve_incident_snapshot
from app.models.user import User
from app.models.project import Project
from app.models.error_event import ErrorEvent
from app.models.finding import Finding
from app.models.scan import Scan
from app.models.snapshot import Snapshot
from app.models.fix_attempt import FixAttempt
from app.schemas.repair import FixAttemptOut
from app.core.repair import run_repair_loop, run_finding_repair_loop

router = APIRouter(prefix="/projects", tags=["repair"])


async def _get_owned_project(project_id: int, user: User, db: AsyncSession) -> Project:
    res = await db.execute(select(Project).where(Project.id == project_id, Project.user_id == user.id))
    project = res.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


@router.post(
    "/{project_id}/incidents/{incident_id}/repair",
    response_model=FixAttemptOut,
    status_code=status.HTTP_201_CREATED,
)
async def trigger_incident_repair(
    project_id: int,
    incident_id: int,
    snapshot_id: str | None = None,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    await _get_owned_project(project_id, current_user, db)

    inc_res = await db.execute(
        select(ErrorEvent).where(ErrorEvent.id == incident_id, ErrorEvent.project_id == project_id)
    )
    incident = inc_res.scalar_one_or_none()
    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")

    snapshot, match = await resolve_incident_snapshot(db, incident, snapshot_id)
    if snapshot is None:
        raise HTTPException(
            status_code=409,
            detail=f"Snapshot {match}. Select an available project snapshot before repairing.",
        )

    return await run_repair_loop(project_id, incident, snapshot, db)


@router.get(
    "/{project_id}/incidents/{incident_id}/repairs",
    response_model=List[FixAttemptOut],
)
async def list_incident_repairs(
    project_id: int,
    incident_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    await _get_owned_project(project_id, current_user, db)

    res = await db.execute(
        select(FixAttempt)
        .where(FixAttempt.project_id == project_id, FixAttempt.incident_id == incident_id)
        .order_by(FixAttempt.created_at.desc())
        .limit(10)
    )
    return res.scalars().all()


@router.post(
    "/{project_id}/findings/{finding_id}/repair",
    response_model=FixAttemptOut,
    status_code=status.HTTP_201_CREATED,
)
async def trigger_finding_repair(
    project_id: int,
    finding_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    await _get_owned_project(project_id, current_user, db)

    f_res = await db.execute(
        select(Finding)
        .join(Scan, Finding.scan_id == Scan.id)
        .where(Finding.id == finding_id, Scan.project_id == project_id)
    )
    finding = f_res.scalar_one_or_none()
    if not finding:
        raise HTTPException(status_code=404, detail="Finding not found")

    snapshot = await db.scalar(
        select(Snapshot)
        .join(Scan, Scan.snapshot_id == Snapshot.id)
        .where(Scan.id == finding.scan_id, Scan.project_id == project_id, Snapshot.project_id == project_id)
    )
    if not snapshot or not os.path.isfile(snapshot.archive_path):
        raise HTTPException(status_code=409, detail="Scan snapshot unavailable")

    return await run_finding_repair_loop(project_id, finding, snapshot, db)


@router.get(
    "/{project_id}/findings/{finding_id}/repairs",
    response_model=List[FixAttemptOut],
)
async def list_finding_repairs(
    project_id: int,
    finding_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    await _get_owned_project(project_id, current_user, db)

    res = await db.execute(
        select(FixAttempt)
        .where(FixAttempt.project_id == project_id, FixAttempt.finding_id == finding_id)
        .order_by(FixAttempt.created_at.desc())
        .limit(10)
    )
    return res.scalars().all()
