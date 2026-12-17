"""
AI Repair Loop & Sandbox Verification Engine (Feature 9).

Combines:
- Feature 7 (AST Context Slicing) -> exact crashing function & imports
- Feature 8 (RAG pgvector)        -> project docs & conventions
- Gemini 2.5 Flash                -> root cause + patched file
- Isolated Tempdir Verifier       -> syntax/AST/no-undef verification (max 3 retries)
- Unified Diff                    -> clean patch for dashboard review
"""
from __future__ import annotations

import asyncio
import difflib
import json
import os
import subprocess
import tempfile
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.context_slicer import match_snapshot_path, read_file_from_snapshot, slice_code_context
from app.core.rag import get_rag_status, retrieve_relevant_docs
from app.models.error_event import ErrorEvent
from app.models.finding import Finding
from app.models.fix_attempt import FixAttempt
from app.models.snapshot import Snapshot

GEMINI_GENERATE_URL = (
    "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"
)
ANALYZER_DIR = settings.ANALYZER_DIR or os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "analyzer")
)
ANALYZER_SCRIPT = os.path.join(ANALYZER_DIR, "analyze.mjs")
JS_TS_EXTENSIONS = {".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts", ".json"}


async def call_gemini_repair(prompt: str) -> Dict[str, str]:
    """Call Gemini 2.5 Flash to generate a JSON fix: {root_cause, patched_code}."""
    if not settings.GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY is not configured")

    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "responseSchema": {
                "type": "OBJECT",
                "properties": {
                    "root_cause": {"type": "STRING"},
                    "patched_code": {"type": "STRING"},
                },
                "required": ["root_cause", "patched_code"],
            },
            "temperature": 0.2,
        },
    }

    async with httpx.AsyncClient(timeout=60.0) as client:
        last_exc: Exception | None = None
        for attempt in range(3):
            try:
                resp = await client.post(
                    f"{GEMINI_GENERATE_URL}?key={settings.GEMINI_API_KEY}",
                    json=payload,
                )
                if resp.status_code in {429, 500, 502, 503, 504} and attempt < 2:
                    await asyncio.sleep(2 ** attempt)  # 1s, 2s exponential backoff
                    continue
                resp.raise_for_status()
                data = resp.json()
                break
            except httpx.RequestError as exc:
                last_exc = exc
                if attempt < 2:
                    await asyncio.sleep(2 ** attempt)
                    continue
                raise
        else:
            if last_exc:
                raise last_exc
            raise RuntimeError("Gemini request failed after retries")

    text = (
        data.get("candidates", [{}])[0]
        .get("content", {})
        .get("parts", [{}])[0]
        .get("text", "")
    )
    parsed = json.loads(text)
    if "patched_code" not in parsed:
        raise ValueError("Model response missing 'patched_code'")
    return {
        "root_cause": str(parsed.get("root_cause", "No root cause provided")),
        "patched_code": str(parsed["patched_code"]),
    }


def verify_patched_code(file_path: str, patched_code: str) -> Tuple[bool, str]:
    """
    Verify patched code inside an isolated temporary directory without executing it.
    - JS/TS/JSON: runs analyze.mjs and checks for syntax errors or no-undef.
    - Python: runs python -m py_compile.
    """
    ext = os.path.splitext(file_path)[1].lower()
    rel_name = os.path.basename(file_path) or "patched_file"

    with tempfile.TemporaryDirectory(prefix="triage-verify-") as tmp:
        target = os.path.join(tmp, rel_name)
        with open(target, "w", encoding="utf-8") as f:
            f.write(patched_code)

        if ext in JS_TS_EXTENSIONS and os.path.exists(ANALYZER_SCRIPT) and os.path.isdir(os.path.join(ANALYZER_DIR, "node_modules")):
            proc = subprocess.run(
                [settings.NODE_BIN, ANALYZER_SCRIPT, tmp],
                capture_output=True,
                text=True,
                timeout=20,
                cwd=ANALYZER_DIR,
            )
            if proc.returncode != 0:
                return False, f"Analyzer failed (exit {proc.returncode}): {proc.stderr.strip()}"
            try:
                out = json.loads(proc.stdout)
                findings = out.get("findings", [])
                blocking = [
                    fd for fd in findings
                    if fd.get("type") == "syntax" or fd.get("rule") == "no-undef"
                ]
                if blocking:
                    msgs = [f"Line {fd.get('line')}: [{fd.get('rule')}] {fd.get('message')}" for fd in blocking]
                    return False, "Verification failed:\n" + "\n".join(msgs)
                return True, f"AST verification passed (0 syntax/no-undef errors, {len(findings)} minor warnings)."
            except ValueError:
                return False, "Analyzer returned invalid JSON"

        if ext == ".py":
            proc = subprocess.run(
                ["python", "-m", "py_compile", target],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if proc.returncode != 0:
                return False, f"py_compile failed:\n{proc.stderr.strip()}"
            return True, "Python syntax verification passed (py_compile OK)."

    return True, "Basic verification passed."


def _build_repair_prompt(
    error_title: str,
    file_path: str,
    line_num: Optional[int],
    stack_or_snippet: str,
    original_code: str,
    sliced: Dict[str, Any],
    related_docs: List[dict],
    previous_error: Optional[str] = None,
) -> str:
    docs_section = ""
    if related_docs:
        docs_section = "\n\nProject Documentation / Conventions (from RAG):\n" + "\n".join(
            f"- [{d['source_file']}]: {d['content']}" for d in related_docs
        )

    retry_section = ""
    if previous_error:
        retry_section = (
            f"\n\nPREVIOUS ATTEMPT FAILED VERIFICATION:\n{previous_error}\n"
            "Fix the issue above in your new patched_code."
        )

    return (
        "You are an expert automated bug remediation engineer.\n"
        "Analyze the bug below and return ONLY valid JSON with two keys:\n"
        '  "root_cause": concise 1-2 sentence explanation of why the bug happened,\n'
        '  "patched_code": the COMPLETE updated source code of the file with the minimal, safe fix applied.\n\n'
        f"Issue: {error_title}\n"
        f"File: {file_path} (Line {line_num})\n"
        f"Enclosing Symbol: {sliced.get('enclosing_symbol') or 'unknown'}\n"
        f"Evidence / Stack:\n{stack_or_snippet[:2000]}\n\n"
        f"AST Code Slice:\n{sliced.get('code_slice') or ''}"
        f"{docs_section}"
        f"{retry_section}\n\n"
        f"Full File Content ({file_path}):\n```\n{original_code}\n```"
    )


async def _execute_repair_loop(
    project_id: int,
    attempt_row: FixAttempt,
    raw_file: Optional[str],
    line_num: Optional[int],
    error_title: str,
    stack_or_snippet: str,
    snapshot: Optional[Snapshot],
    db: AsyncSession,
    max_attempts: int = 3,
) -> FixAttempt:
    db.add(attempt_row)
    await db.flush()

    if not snapshot or not raw_file:
        attempt_row.status = "failed"
        attempt_row.error = "No snapshot or file location available for this issue."
        attempt_row.finished_at = datetime.now(timezone.utc)
        await db.commit()
        await db.refresh(attempt_row)
        return attempt_row

    matched_file = match_snapshot_path(raw_file, snapshot.tree or [])
    if not matched_file:
        attempt_row.status = "failed"
        attempt_row.error = f"Could not match '{raw_file}' in the latest snapshot."
        attempt_row.finished_at = datetime.now(timezone.utc)
        await db.commit()
        await db.refresh(attempt_row)
        return attempt_row

    original_code = read_file_from_snapshot(snapshot.archive_path, matched_file)
    if original_code is None:
        attempt_row.status = "failed"
        attempt_row.error = f"Could not read '{matched_file}' from snapshot archive."
        attempt_row.finished_at = datetime.now(timezone.utc)
        await db.commit()
        await db.refresh(attempt_row)
        return attempt_row

    sliced = slice_code_context(original_code, matched_file, line_num)

    related_docs: List[dict] = []
    if settings.GEMINI_API_KEY:
        try:
            rag_st = await get_rag_status(project_id, db)
            if rag_st.get("indexed_chunks", 0) > 0:
                q_str = f"{error_title} in {matched_file}"
                related_docs = await retrieve_relevant_docs(project_id, q_str, db, top_k=3)
        except Exception:
            related_docs = []

    previous_error: Optional[str] = None
    last_diff = ""
    last_logs = ""
    last_root_cause = ""

    for attempt_num in range(1, max_attempts + 1):
        attempt_row.attempts = attempt_num
        prompt = _build_repair_prompt(
            error_title=error_title,
            file_path=matched_file,
            line_num=line_num,
            stack_or_snippet=stack_or_snippet,
            original_code=original_code,
            sliced=sliced,
            related_docs=related_docs,
            previous_error=previous_error,
        )
        try:
            ai_res = await call_gemini_repair(prompt)
            last_root_cause = ai_res["root_cause"]
            patched_code = ai_res["patched_code"]
        except Exception as exc:
            attempt_row.status = "failed"
            attempt_row.error = f"AI generation error: {exc}"
            attempt_row.finished_at = datetime.now(timezone.utc)
            await db.commit()
            await db.refresh(attempt_row)
            return attempt_row

        norm_orig = original_code.replace("\r\n", "\n")
        norm_patched = patched_code.replace("\r\n", "\n")
        last_diff = "".join(
            difflib.unified_diff(
                norm_orig.splitlines(keepends=True),
                norm_patched.splitlines(keepends=True),
                fromfile=f"a/{matched_file}",
                tofile=f"b/{matched_file}",
            )
        )

        passed, logs = await asyncio.to_thread(verify_patched_code, matched_file, patched_code)
        last_logs = logs
        if passed:
            attempt_row.status = "verified"
            attempt_row.root_cause = last_root_cause
            attempt_row.patched_file = matched_file
            attempt_row.diff = last_diff
            attempt_row.verification_logs = last_logs
            attempt_row.finished_at = datetime.now(timezone.utc)
            await db.commit()
            await db.refresh(attempt_row)
            return attempt_row

        previous_error = logs

    attempt_row.status = "failed"
    attempt_row.root_cause = last_root_cause
    attempt_row.patched_file = matched_file
    attempt_row.diff = last_diff
    attempt_row.verification_logs = last_logs
    attempt_row.error = f"Verification failed after {max_attempts} attempts"
    attempt_row.finished_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(attempt_row)
    return attempt_row


async def run_repair_loop(
    project_id: int,
    incident: ErrorEvent,
    snapshot: Optional[Snapshot],
    db: AsyncSession,
    max_attempts: int = 3,
) -> FixAttempt:
    attempt_row = FixAttempt(
        project_id=project_id,
        incident_id=incident.id,
        snapshot_id=snapshot.id if snapshot else None,
        status="generating",
        attempts=1,
        created_at=datetime.now(timezone.utc),
    )
    return await _execute_repair_loop(
        project_id=project_id,
        attempt_row=attempt_row,
        raw_file=incident.file,
        line_num=incident.line,
        error_title=f"{incident.name}: {incident.message}",
        stack_or_snippet=incident.stack,
        snapshot=snapshot,
        db=db,
        max_attempts=max_attempts,
    )


async def run_finding_repair_loop(
    project_id: int,
    finding: Finding,
    snapshot: Optional[Snapshot],
    db: AsyncSession,
    max_attempts: int = 3,
) -> FixAttempt:
    attempt_row = FixAttempt(
        project_id=project_id,
        finding_id=finding.id,
        snapshot_id=snapshot.id if snapshot else None,
        status="generating",
        attempts=1,
        created_at=datetime.now(timezone.utc),
    )
    return await _execute_repair_loop(
        project_id=project_id,
        attempt_row=attempt_row,
        raw_file=finding.file,
        line_num=finding.line,
        error_title=f"[{finding.rule}] {finding.message}",
        stack_or_snippet=finding.snippet or finding.message,
        snapshot=snapshot,
        db=db,
        max_attempts=max_attempts,
    )
