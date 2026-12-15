"""
RAG Indexing Engine (pgvector + Gemini Embeddings).

Indexing phase:
1. Document Loader: extract_doc_files(archive_path)
2. Text Splitter: split_text(text, chunk_size, overlap)
3. Embedder: embed_texts(texts) via Gemini text-embedding-004
4. Vector Store: index_snapshot_docs(project_id, snapshot, db)
"""
from __future__ import annotations

import os
import zipfile
from pathlib import PurePosixPath
from typing import List, Tuple

import httpx
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.doc_chunk import DocChunk
from app.models.snapshot import Snapshot

DOC_EXTENSIONS = {".md", ".txt", ".rst"}
DOC_FILENAMES = {"package.json", "pyproject.toml", "requirements.txt", "README"}
SKIP_DIRS = {"node_modules", ".git", "dist", "build", "__pycache__", ".venv", "venv"}
MAX_DOC_FILE_BYTES = 200 * 1024  # 200 KB per doc file
EMBEDDING_DIM = 768
GEMINI_BATCH_EMBED_URL = (
    "https://generativelanguage.googleapis.com/v1beta/models/gemini-embedding-001:batchEmbedContents"
)
EMBED_BATCH_SIZE = 50


def extract_doc_files(archive_path: str) -> List[Tuple[str, str]]:
    """
    Document Loader: Safely extracts documentation and manifest files from
    a snapshot zip archive. Returns [(relative_path, content), ...].
    """
    if not archive_path or not os.path.exists(archive_path):
        return []

    docs: List[Tuple[str, str]] = []
    try:
        with zipfile.ZipFile(archive_path) as zf:
            for info in zf.infolist():
                if info.is_dir():
                    continue
                p = PurePosixPath(info.filename)
                if p.is_absolute() or ".." in p.parts:
                    continue
                if any(part in SKIP_DIRS for part in p.parts[:-1]):
                    continue
                if info.file_size > MAX_DOC_FILE_BYTES or info.file_size == 0:
                    continue

                if p.suffix.lower() in DOC_EXTENSIONS or p.name in DOC_FILENAMES:
                    with zf.open(info) as f:
                        text = f.read().decode("utf-8", errors="replace").strip()
                    if text:
                        docs.append((info.filename.replace("\\", "/").lstrip("./"), text))
    except (zipfile.BadZipFile, OSError):
        return []

    return docs


def split_text(text: str, chunk_size: int = 500, overlap: int = 80) -> List[str]:
    """
    Text Splitter: Splits text into overlapping character chunks.
    """
    if not text:
        return []
    if chunk_size <= overlap:
        raise ValueError("chunk_size must be greater than overlap")

    chunks: List[str] = []
    start = 0
    while start < len(text):
        end = start + chunk_size
        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= len(text):
            break
        start += chunk_size - overlap
    return chunks


async def embed_texts(texts: List[str]) -> List[List[float]]:
    """
    Embedder: Calls Gemini text-embedding-004 batchEmbedContents API.
    """
    if not texts:
        return []
    if not settings.GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY is not configured")

    all_embeddings: List[List[float]] = []
    async with httpx.AsyncClient(timeout=30.0) as client:
        for i in range(0, len(texts), EMBED_BATCH_SIZE):
            batch = texts[i : i + EMBED_BATCH_SIZE]
            payload = {
                "requests": [
                    {
                        "model": "models/gemini-embedding-001",
                        "content": {"parts": [{"text": t}]},
                        "outputDimensionality": EMBEDDING_DIM,
                    }
                    for t in batch
                ]
            }
            resp = await client.post(
                f"{GEMINI_BATCH_EMBED_URL}?key={settings.GEMINI_API_KEY}",
                json=payload,
            )
            resp.raise_for_status()
            data = resp.json()
            for emb in data.get("embeddings", []):
                all_embeddings.append(emb["values"])

    return all_embeddings


async def index_snapshot_docs(
    project_id: int,
    snapshot: Snapshot,
    db: AsyncSession,
) -> dict:
    """
    Loads doc files from snapshot, chunks & embeds them, and replaces
    existing doc_chunks for the project in PostgreSQL.
    """
    doc_files = extract_doc_files(snapshot.archive_path)
    raw_chunks: List[Tuple[str, int, str]] = []  # (source_file, chunk_index, content)

    for source_file, text in doc_files:
        for idx, chunk in enumerate(split_text(text)):
            raw_chunks.append((source_file, idx, chunk))

    # Replace previous chunks for this project
    await db.execute(delete(DocChunk).where(DocChunk.project_id == project_id))

    if not raw_chunks:
        await db.commit()
        return {
            "snapshot_id": snapshot.id,
            "files_indexed": 0,
            "chunks_indexed": 0,
        }

    embeddings = await embed_texts([c[2] for c in raw_chunks])

    rows = [
        DocChunk(
            project_id=project_id,
            snapshot_id=snapshot.id,
            source_file=source_file,
            chunk_index=chunk_idx,
            content=content,
            embedding=emb,
        )
        for (source_file, chunk_idx, content), emb in zip(raw_chunks, embeddings)
    ]
    db.add_all(rows)
    await db.commit()

    return {
        "snapshot_id": snapshot.id,
        "files_indexed": len(doc_files),
        "chunks_indexed": len(rows),
    }


async def get_rag_status(project_id: int, db: AsyncSession) -> dict:
    """Return count of indexed chunks and distinct files for a project."""
    chunks_res = await db.execute(
        select(func.count(DocChunk.id)).where(DocChunk.project_id == project_id)
    )
    chunks_count = chunks_res.scalar() or 0

    files_res = await db.execute(
        select(func.count(func.distinct(DocChunk.source_file))).where(DocChunk.project_id == project_id)
    )
    files_count = files_res.scalar() or 0

    snap_res = await db.execute(
        select(DocChunk.snapshot_id)
        .where(DocChunk.project_id == project_id)
        .limit(1)
    )
    snapshot_id = snap_res.scalar_one_or_none()

    return {
        "indexed_chunks": chunks_count,
        "indexed_files": files_count,
        "snapshot_id": snapshot_id,
    }


async def retrieve_relevant_docs(
    project_id: int,
    query: str,
    db: AsyncSession,
    top_k: int = 5,
) -> List[dict]:
    """
    Retriever: Embeds query and performs cosine similarity search over
    indexed DocChunk rows for project_id using pgvector.
    """
    if not query or not query.strip():
        return []

    vectors = await embed_texts([query.strip()])
    if not vectors:
        return []
    query_vec = vectors[0]

    distance = DocChunk.embedding.cosine_distance(query_vec).label("distance")
    stmt = (
        select(DocChunk, distance)
        .where(DocChunk.project_id == project_id)
        .order_by(distance.asc())
        .limit(top_k)
    )
    res = await db.execute(stmt)
    rows = res.all()

    return [
        {
            "id": chunk.id,
            "source_file": chunk.source_file,
            "chunk_index": chunk.chunk_index,
            "content": chunk.content,
            "score": round(1.0 - float(dist), 4),
        }
        for chunk, dist in rows
    ]
