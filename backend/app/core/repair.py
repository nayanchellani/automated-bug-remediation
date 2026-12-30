"""LangGraph repair generation and static checks only."""
from __future__ import annotations

import ast
import asyncio
import difflib
import json
import logging
import os
import subprocess
import tempfile
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, TypedDict

from langgraph.graph import START, END, StateGraph
from pyflakes.checker import Checker
from pyflakes.messages import UndefinedLocal, UndefinedName
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.context_slicer import match_snapshot_path, read_file_from_snapshot, slice_code_context
from app.core.llm import CHAT_MODELS, ProviderError, credential, generate_patch, provider_for
from app.core.rag import retrieve_relevant_docs
from app.models.error_event import ErrorEvent
from app.models.finding import Finding
from app.models.fix_attempt import FixAttempt
from app.models.project import Project
from app.models.snapshot import Snapshot

logger = logging.getLogger(__name__)
ANALYZER_DIR = settings.ANALYZER_DIR or os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "analyzer")
)
ANALYZER_SCRIPT = os.path.join(ANALYZER_DIR, "analyze.mjs")
JS_TS_EXTENSIONS = {".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts", ".json"}


def _analyze_source(tmp: str, file_path: str, code: str) -> list[dict]:
    target = os.path.join(tmp, os.path.basename(file_path))
    with open(target, "w", encoding="utf-8", newline="") as f:
        f.write(code)
    proc = subprocess.run([settings.NODE_BIN, ANALYZER_SCRIPT, tmp], capture_output=True,
                          encoding="utf-8", timeout=20, cwd=ANALYZER_DIR, check=True)
    out = json.loads(proc.stdout)
    if (not isinstance(out, dict) or out.get("filesAnalyzed") != 1
            or not isinstance(out.get("findings"), list) or out.get("truncated")):
        raise ValueError("Incomplete analyzer output")
    return out["findings"]


def _unchanged_lines(original: str, patched: str) -> dict[int, int]:
    # Carry over diagnostics only on unchanged lines, including when earlier edits shift them.
    matcher = difflib.SequenceMatcher(None, original.splitlines(), patched.splitlines())
    return {a + offset + 1: b + offset + 1
              for a, b, size in matcher.get_matching_blocks() for offset in range(size)}


def _new_findings(original, patched, before, after, rule, target_line):
    mapped = _unchanged_lines(original, patched)

    def identity(item, line):
        return line, item["column"], item["rule"], item["message"]

    existing = {
        identity(item, mapped[item["line"]])
        for item in before
        if item["line"] in mapped and not (item["line"] == target_line and item["rule"] == rule)
    }
    return [item for item in after if item["type"] == "syntax"
            or identity(item, item["line"]) not in existing]


def _undefined_names(code: str) -> set[tuple[int, str, str, tuple]]:
    tree = ast.parse(code)
    # A sibling expression can change the column of an unchanged reference.
    # Keep its structural position within the statement and its enclosing branches.
    paths = {}

    def visit(node, path):
        if isinstance(node, ast.Name):
            paths[node.lineno, node.col_offset] = path
        for field, child in ast.iter_fields(node):
            edge = (type(node).__name__, getattr(node, "name", None), field)
            if isinstance(child, ast.AST):
                visit(child, path + (edge,))
            elif isinstance(child, list):
                for index, item in enumerate(child):
                    if isinstance(item, ast.AST):
                        visit(item, path + (edge, None if isinstance(item, ast.stmt) else index))

    visit(tree, ())
    return {(item.lineno, type(item).__name__, str(item.message_args[0]),
             paths.get((item.lineno, item.col), (item.col,)))
            for item in Checker(tree).messages if isinstance(item, (UndefinedName, UndefinedLocal))}


def _verify_python(original: str, patched_code: str) -> tuple[str, str]:
    try:
        compile(patched_code, "<patch>", "exec")
    except (SyntaxError, ValueError, OverflowError) as exc:
        return "failed", f"Python syntax error at line {getattr(exc, 'lineno', '?')}."
    except (RecursionError, MemoryError):
        return "unverified", "The file is too complex to check."
    try:
        after = _undefined_names(patched_code)
    except Exception:
        logger.warning("Python name check failed", exc_info=True)
        return "unverified", "Python syntax passed. The undefined name check could not complete."
    try:
        before = _undefined_names(original)
    except Exception:  # the original may be the file with the syntax error
        before = set()
    matcher = difflib.SequenceMatcher(None, original.splitlines(), patched_code.splitlines())
    mapped = {a + i + 1: b + i + 1 for _, a, end_a, b, end_b in matcher.get_opcodes()
              if end_a - a == end_b - b for i in range(end_a - a)}
    existing = {(mapped[line], rule, name, path) for line, rule, name, path in before if line in mapped}
    if new := sorted({item[2] for item in after - existing}):
        return "failed", "Undefined Python names in the patch: " + ", ".join(new[:10])
    return "static_passed", "Python syntax and undefined name checks passed. Runtime behavior untested."


def verify_patched_code(file_path: str, patched_code: str, rule: str | None = None, *,
                        original: str = "", target_line: int | None = None) -> tuple[str, str]:
    """Parse only. Never import, install or run uploaded code."""
    ext = os.path.splitext(file_path)[1].lower()
    if ext == ".py":
        return _verify_python(original, patched_code)
    if ext not in JS_TS_EXTENSIONS:
        return "unverified", "No static checker for this file type."
    if not os.path.isfile(ANALYZER_SCRIPT) or not os.path.isdir(os.path.join(ANALYZER_DIR, "node_modules")):
        return "unverified", "Static analyzer unavailable."
    try:
        with tempfile.TemporaryDirectory(prefix="triage-verify-") as tmp:
            before = _analyze_source(tmp, file_path, original) if original else []
            after = _analyze_source(tmp, file_path, patched_code)
        blocking = _new_findings(original, patched_code, before, after, rule, target_line)
        if blocking:
            return "failed", "\n".join(f"Line {item['line']}: {item['rule']} {item['message']}" for item in blocking[:10])
        return "static_passed", "Static checks passed. Runtime behavior untested."
    except (OSError, subprocess.SubprocessError, ValueError, TypeError, KeyError):
        return "unverified", "Static analyzer could not complete checks."


def _edit_range(sliced: dict, line: int | None) -> tuple[int, int]:
    start, end = sliced.get("start_line"), sliced.get("end_line")
    if sliced.get("enclosing_symbol") and start and end and line and start <= line <= end:
        return start, end
    return (line, line) if line else (0, 0)


def _within_scope(original: str, patched: str, start: int, end: int) -> bool:
    old, new = original.splitlines(), patched.splitlines()
    if not 1 <= start <= end <= len(old):
        return False
    prefix, suffix = start - 1, len(old) - end
    return (len(new) >= prefix + suffix and new[:prefix] == old[:prefix]
            and (not suffix or new[-suffix:] == old[end:]))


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
    start, end = _edit_range(sliced, line_num)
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
        f"Edit only original lines {start} through {end}. Preserve everything outside this range exactly. "
        "Leave unrelated warnings and intentionally failing examples alone. Do not reformat the file.\n"
        f"Issue: {error_title}\n"
        f"File: {file_path} (Line {line_num})\n"
        f"Enclosing Symbol: {sliced.get('enclosing_symbol') or 'unknown'}\n"
        f"Evidence / Stack:\n{stack_or_snippet[:2000]}\n\n"
        f"AST Code Slice:\n{sliced.get('code_slice') or ''}"
        f"{docs_section}"
        f"{retry_section}\n\n"
        f"Full File Content ({file_path}):\n```\n{original_code}\n```"
    )


class RepairState(TypedDict, total=False):
    attempts: int
    status: str
    root_cause: str
    code: str
    logs: str
    error: str


async def repair_graph(project: Project, prompt_args: dict, rule: str | None, limit: int) -> RepairState:
    """Only validated output enters static checks. Never put credentials in graph state."""
    line = prompt_args["line_num"]
    start, end = _edit_range(prompt_args["sliced"], line)
    original = prompt_args["original_code"]
    if not 1 <= start <= end <= len(original.splitlines()):
        return {"status": "failed", "attempts": 0, "error": "No valid source line for a scoped repair."}

    async def generate(state: RepairState) -> RepairState:
        attempts = state["attempts"] + 1
        try:
            model = project.chat_model
            key = credential(project, provider_for(model, CHAT_MODELS))
            prompt = _build_repair_prompt(**prompt_args, previous_error=state.get("logs"))
            patch = await generate_patch(model, key, prompt)
            return {"attempts": attempts, "root_cause": patch.root_cause, "code": patch.patched_code}
        except ProviderError as exc:
            return {"attempts": attempts, "status": "failed", "error": str(exc), "code": "", "root_cause": ""}

    async def check(state: RepairState) -> RepairState:
        # Model responses often omit final newlines. Restore them before checking scope.
        normalized = original.replace("\r\n", "\n")
        tail = normalized[len(normalized.rstrip("\n")):]
        code = state["code"].replace("\r\n", "\n").rstrip("\n") + tail
        if not code.strip() or normalized.strip() == code.strip():
            return {"status": "failed", "logs": "No substantive change to the file."}
        if not _within_scope(original, code, start, end):
            return {"status": "failed", "logs": f"Revert edits outside original lines {start}-{end}."}
        status, logs = await asyncio.to_thread(
            verify_patched_code, prompt_args["file_path"], code, rule,
            original=original, target_line=line,
        )
        return {"status": status, "logs": logs, "code": code}

    def route(state: RepairState):
        return "generate" if state["status"] == "failed" and state["attempts"] < limit else END

    graph = StateGraph(RepairState)
    graph.add_node("generate", generate)
    graph.add_node("check", check)
    graph.add_edge(START, "generate")
    graph.add_conditional_edges("generate", lambda state: END if state.get("error") else "check")
    graph.add_conditional_edges("check", route)
    return await graph.compile().ainvoke({"attempts": 0})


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
    rule: str | None = None,
) -> FixAttempt:
    matched = match_snapshot_path(raw_file, snapshot.tree or []) if snapshot and raw_file else None
    original = read_file_from_snapshot(snapshot.archive_path, matched) if matched else None
    if original is None:
        attempt_row.status = "failed"
        attempt_row.error = "Source file unavailable in the selected snapshot."
    else:
        project = await db.get(Project, project_id)
        sliced = await asyncio.to_thread(slice_code_context, original, matched, line_num)
        try:
            docs = await retrieve_relevant_docs(
                project_id, f"{error_title} in {matched}", db, top_k=3, snapshot_id=snapshot.id
            )
        except ProviderError:
            docs = []
            logger.warning("Optional repair context unavailable for project %s", project_id)
        prompt_args = dict(error_title=error_title, file_path=matched, line_num=line_num,
                           stack_or_snippet=stack_or_snippet, original_code=original,
                           sliced=sliced, related_docs=docs)
        result = await repair_graph(project, prompt_args, rule, max_attempts)
        attempt_row.attempts = result["attempts"]
        attempt_row.status = result["status"]
        attempt_row.root_cause = result.get("root_cause")
        attempt_row.patched_file = matched
        attempt_row.verification_logs = result.get("logs")
        if result["status"] == "failed":
            attempt_row.error = result.get("error", "Static checks failed.")
        if result["status"] != "failed":
            lines = difflib.unified_diff(
                original.replace("\r\n", "\n").splitlines(keepends=True),
                result["code"].replace("\r\n", "\n").splitlines(keepends=True),
                fromfile=f"a/{matched}", tofile=f"b/{matched}",
            )
            attempt_row.diff = "".join(
                line if line.endswith("\n") else line + "\n\\ No newline at end of file\n"
                for line in lines
            )
    attempt_row.finished_at = datetime.now(timezone.utc)
    db.add(attempt_row)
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
        rule=finding.rule,
        line_num=finding.line,
        error_title=f"[{finding.rule}] {finding.message}",
        stack_or_snippet=finding.snippet or finding.message,
        snapshot=snapshot,
        db=db,
        max_attempts=max_attempts,
    )
