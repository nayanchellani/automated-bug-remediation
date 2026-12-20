"""Project model settings. Responses never include keys or ciphertext."""
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db
from app.core import llm
from app.core.rag import index_snapshot_docs
from app.models.project import Project
from app.models.snapshot import Snapshot

router = APIRouter(prefix="/projects/{project_id}/ai", tags=["AI settings"])


class Choices(BaseModel):
    model_config = ConfigDict(extra="forbid")
    chat_model: str
    embedding_model: str


async def owned(project_id: int, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    project = await db.scalar(select(Project).where(Project.id == project_id, Project.user_id == user.id))
    if not project:
        raise HTTPException(404, "Project not found")
    return project


@router.get("")
async def read_settings(project: Project = Depends(owned)):
    try:
        llm.cipher()
        ready = True
    except llm.ProviderError:
        ready = False
    keys = {}
    for provider in llm.CHAT_MODELS:
        try:
            llm.credential(project, provider)
            available = True
        except llm.ProviderError:
            available = False
        keys[provider] = {"saved": bool(getattr(project, f"{provider}_key")), "available": available}
    return dict(chat_model=project.chat_model, embedding_model=project.embedding_model,
                chat_models=llm.CHAT_MODELS, embedding_models=llm.EMBEDDING_MODELS,
                keys=keys, encryption_ready=ready)


@router.put("")
async def update_settings(body: Choices, project: Project = Depends(owned), db: AsyncSession = Depends(get_db)):
    try:
        llm.provider_for(body.chat_model, llm.CHAT_MODELS)
        llm.provider_for(body.embedding_model, llm.EMBEDDING_MODELS)
    except llm.ProviderError:
        raise HTTPException(422, "Unsupported model") from None
    await db.refresh(project, with_for_update=True)
    project.chat_model = body.chat_model
    if body.embedding_model != project.embedding_model:
        project.embedding_model = body.embedding_model
        snapshot = await db.scalar(select(Snapshot).where(Snapshot.project_id == project.id)
                                   .order_by(Snapshot.created_at.desc()).limit(1))
        if snapshot:
            try:
                await index_snapshot_docs(project.id, snapshot, db)
            except llm.ProviderError as exc:
                await db.rollback()
                raise HTTPException(502, str(exc)) from None
    await db.commit()
    return await read_settings(project)


@router.put("/keys/{provider}", status_code=204)
async def save_key(provider: llm.Provider, request: Request, project: Project = Depends(owned),
                   db: AsyncSession = Depends(get_db)):
    # Read manually so FastAPI's default validation errors cannot echo submitted secrets.
    try:
        body = await request.json()
    except ValueError:
        body = None
    key = body.get("api_key") if isinstance(body, dict) else None
    if not isinstance(key, str) or not (1 <= len(key) <= 4096) or not key.isascii() or not key.isprintable() or " " in key:
        raise HTTPException(422, "Invalid API key")
    try:
        encrypted = llm.encrypt_key(project, provider, key)
    except llm.ProviderError as exc:
        raise HTTPException(503, str(exc)) from None
    setattr(project, f"{provider}_key", encrypted)
    await db.commit()


@router.delete("/keys/{provider}", status_code=204)
async def delete_key(provider: llm.Provider, project: Project = Depends(owned), db: AsyncSession = Depends(get_db)):
    setattr(project, f"{provider}_key", None)
    await db.commit()


@router.post("/keys/{provider}/test", status_code=204)
async def check_key(provider: llm.Provider, project: Project = Depends(owned)):
    try:
        await llm.test_credential(provider, llm.credential(project, provider))
    except llm.ProviderError as exc:
        raise HTTPException(502, str(exc)) from None
