from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db, get_current_user
from app.models.user import User
from app.models.project import Project
from app.models.snapshot import Snapshot
from app.schemas.rag import RagIndexOut, RagStatusOut, RagSearchOut
from app.core.rag import index_snapshot_docs, get_rag_status, retrieve_relevant_docs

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
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Embedding service error: {exc}")

    return result


@router.get("/{project_id}/rag/status", response_model=RagStatusOut)
async def rag_index_status(
    project_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    await _get_owned_project(project_id, current_user, db)
    return await get_rag_status(project_id, db)


@router.get("/{project_id}/rag/search", response_model=RagSearchOut)
async def search_project_docs(
    project_id: int,
    q: str = Query(..., min_length=1, description="Semantic search query"),
    k: int = Query(5, ge=1, le=20, description="Number of results to return"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    await _get_owned_project(project_id, current_user, db)
    if not q.strip():
        raise HTTPException(status_code=422, detail="Query parameter 'q' cannot be empty")

    try:
        results = await retrieve_relevant_docs(project_id, q.strip(), db, top_k=k)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))

    return RagSearchOut(query=q.strip(), results=results)
