from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db, get_current_user
from app.models.user import User
from app.models.project import Project
from app.models.snapshot import Snapshot
from app.schemas.rag import RagIndexOut, RagStatusOut
from app.core.rag import index_snapshot_docs, get_rag_status

router = APIRouter(prefix="/projects", tags=["rag"])


async def _get_owned_project(project_id: int, user: User, db: AsyncSession) -> Project:
    res = await db.execute(select(Project).where(Project.id == project_id))
    project = res.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    if project.user_id != user.id:
        raise HTTPException(status_code=403, detail="Forbidden")
    return project


@router.post("/{project_id}/rag/index", response_model=RagIndexOut, status_code=status.HTTP_200_OK)
async def index_project_docs(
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

    try:
        result = await index_snapshot_docs(project_id, snapshot, db)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))

    return result


@router.get("/{project_id}/rag/status", response_model=RagStatusOut)
async def rag_index_status(
    project_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    await _get_owned_project(project_id, current_user, db)
    return await get_rag_status(project_id, db)
