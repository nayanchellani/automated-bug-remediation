"""Custom document extraction, chunking and project-scoped pgvector retrieval."""
from __future__ import annotations

import os
import zipfile
from pathlib import PurePosixPath
from typing import List, Tuple

from app.core.llm import EMBEDDING_DIM as EMBEDDING_DIM, ProviderError, embed_texts
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.project import Project
from app.models.doc_chunk import DocChunk
from app.models.snapshot import Snapshot

DOC_EXTENSIONS = {".md", ".txt", ".rst"}
DOC_FILENAMES = {"package.json", "pyproject.toml", "requirements.txt", "README"}
SKIP_DIRS = {"node_modules", ".git", "dist", "build", "__pycache__", ".venv", "venv"}
MAX_DOC_FILE_BYTES = 200 * 1024  # 200 KB per doc file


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
                        docs.append((str(p), text))
    except (zipfile.BadZipFile, OSError, RuntimeError):
        raise ProviderError("Could not read snapshot documents.") from None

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


async def index_snapshot_docs(
    project_id: int,
    snapshot: Snapshot,
    db: AsyncSession,
) -> dict:
    """
    Loads doc files from snapshot, chunks & embeds them, and replaces
    existing doc_chunks for the project in PostgreSQL.
    """
    project = await db.get(Project, project_id, with_for_update=True, populate_existing=True)
    if not project or snapshot.project_id != project_id or not zipfile.is_zipfile(snapshot.archive_path):
        raise ProviderError("Snapshot archive unavailable.")
    doc_files = extract_doc_files(snapshot.archive_path)
    allowed = {item["path"] for item in snapshot.tree or []}
    doc_files = [(path, text) for path, text in doc_files if path in allowed]
    raw_chunks: List[Tuple[str, int, str]] = []  # (source_file, chunk_index, content)

    for source_file, text in doc_files:
        for idx, chunk in enumerate(split_text(text)):
            raw_chunks.append((source_file, idx, chunk))

    # Replace previous chunks for this project
    await db.execute(delete(DocChunk).where(DocChunk.project_id == project_id))

    if not raw_chunks:
        return {
            "snapshot_id": snapshot.id,
            "files_indexed": 0,
            "chunks_indexed": 0,
        }

    embeddings = await embed_texts([c[2] for c in raw_chunks], project=project, task_type="RETRIEVAL_DOCUMENT")

    rows = [
        DocChunk(
            project_id=project_id,
            snapshot_id=snapshot.id,
            source_file=source_file,
            chunk_index=chunk_idx,
            content=content,
            embedding_model=project.embedding_model,
            embedding=emb,
        )
        for (source_file, chunk_idx, content), emb in zip(raw_chunks, embeddings, strict=True)
    ]
    db.add_all(rows)
    await db.flush()

    return {
        "snapshot_id": snapshot.id,
        "files_indexed": len(doc_files),
        "chunks_indexed": len(rows),
    }


async def get_rag_status(project_id: int, db: AsyncSession) -> dict:
    """Return count of indexed chunks and distinct files for a project."""
    project = await db.get(Project, project_id)
    row = (await db.execute(select(
        func.count(DocChunk.id), func.count(func.distinct(DocChunk.source_file)), func.min(DocChunk.snapshot_id)
    ).where(DocChunk.project_id == project_id, DocChunk.embedding_model == project.embedding_model))).one()
    return dict(indexed_chunks=row[0], indexed_files=row[1], snapshot_id=row[2])


async def retrieve_relevant_docs(
    project_id: int,
    query: str,
    db: AsyncSession,
    top_k: int = 5,
    snapshot_id: str | None = None,
) -> List[dict]:
    """
    Retriever: Embeds query and performs cosine similarity search over
    indexed DocChunk rows for project_id using pgvector.
    """
    if not query or not query.strip():
        return []

    project = await db.get(Project, project_id)
    filters = [DocChunk.project_id == project_id, DocChunk.embedding_model == project.embedding_model]
    if snapshot_id is not None:
        filters.append(DocChunk.snapshot_id == snapshot_id)
    if not await db.scalar(select(DocChunk.id).where(*filters).limit(1)):
        return []
    vectors = await embed_texts([query.strip()], project=project, task_type="RETRIEVAL_QUERY")
    if not vectors:
        return []
    query_vec = vectors[0]

    distance = DocChunk.embedding.cosine_distance(query_vec).label("distance")
    stmt = (
        select(DocChunk, distance)
        .where(*filters)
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
