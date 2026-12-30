"""
Runtime-to-Snapshot Correlation & AST Context Slicing.
"""
from __future__ import annotations

import ast
import json
import os
import re
import subprocess
import zipfile
from pathlib import PurePosixPath
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

from app.core.config import settings

ANALYZER_DIR = settings.ANALYZER_DIR or os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "analyzer")
)
SLICER_SCRIPT = os.path.join(ANALYZER_DIR, "slice_context.mjs")

JS_TS_EXTENSIONS = {".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts"}
MAX_READ_BYTES = 2 * 1024 * 1024  # 2 MB


def normalize_raw_path(raw_file: Optional[str]) -> Optional[str]:
    """Normalize a file path or URL from a stack trace into forward-slash relative form."""
    if not raw_file:
        return None
    cleaned = raw_file.strip()
    if cleaned.startswith("http://") or cleaned.startswith("https://"):
        cleaned = urlparse(cleaned).path
    elif cleaned.startswith("file:///"):
        cleaned = cleaned[8:]
    elif cleaned.startswith("file://"):
        cleaned = cleaned[7:]

    cleaned = cleaned.split("?")[0].split("#")[0]
    cleaned = cleaned.replace("\\", "/")
    # Strip Windows drive letter (e.g. D:/...)
    cleaned = re.sub(r"^[A-Za-z]:/", "", cleaned)
    cleaned = cleaned.removeprefix("./").lstrip("/")
    return cleaned or None


def match_snapshot_path(raw_file: Optional[str], tree: List[Dict[str, Any]]) -> Optional[str]:
    """
    Match a runtime stack trace file path against paths in Snapshot.tree.
    Tries exact match, then longest suffix match, then basename match.
    """
    norm = normalize_raw_path(raw_file)
    if not norm or not tree:
        return None

    tree_paths = [str(PurePosixPath(entry["path"])) for entry in tree if entry.get("path")]
    if not tree_paths:
        return None

    # 1. Exact match
    for tp in tree_paths:
        if tp == norm:
            return tp

    # 2. Longest suffix match (e.g. norm="code/demo-app/server.js" matches tp="server.js" or "demo-app/server.js")
    suffix_matches: List[str] = []
    for tp in tree_paths:
        if norm.endswith("/" + tp) or tp.endswith("/" + norm):
            suffix_matches.append(tp)
    if suffix_matches:
        exact_suffixes = [path for path in suffix_matches if norm.endswith("/" + path)]
        if exact_suffixes:
            return max(exact_suffixes, key=len)
        return suffix_matches[0] if len(suffix_matches) == 1 else None

    # 3. Basename match
    base = norm.rsplit("/", 1)[-1]
    candidates = [tp for tp in tree_paths if tp.rsplit("/", 1)[-1] == base]
    return candidates[0] if len(candidates) == 1 else None


def read_file_from_snapshot(archive_path: str, target_path: str) -> Optional[str]:
    """Safely read a single file from a snapshot zip archive."""
    if not archive_path or not os.path.exists(archive_path):
        return None

    norm_target = str(PurePosixPath(target_path))
    p = PurePosixPath(norm_target)
    if p.is_absolute() or ".." in p.parts:
        return None

    try:
        with zipfile.ZipFile(archive_path) as zf:
            for info in zf.infolist():
                if info.is_dir():
                    continue
                entry_norm = str(PurePosixPath(info.filename))
                if entry_norm == norm_target:
                    if info.file_size > MAX_READ_BYTES:
                        return None
                    with zf.open(info) as f:
                        return f.read().decode("utf-8", errors="replace")
    except (zipfile.BadZipFile, OSError):
        return None

    return None


def _format_code_slice(lines: List[str], start_line: int, end_line: int, target_line: Optional[int]) -> str:
    start_idx = max(0, start_line - 1)
    end_idx = min(len(lines), end_line)
    width = len(str(end_idx))
    formatted = []
    for idx in range(start_idx, end_idx):
        ln = idx + 1
        marker = ">" if target_line and ln == target_line else " "
        formatted.append(f"{marker} {str(ln).rjust(width)} | {lines[idx]}")
    return "\n".join(formatted)


def _extract_python_context(lines: List[str], target_line: Optional[int]) -> Dict[str, Any]:
    imports = [
        ln.strip()
        for ln in lines[:100]
        if ln.lstrip().startswith(("import ", "from "))
    ][:25]

    enclosing_symbol = None
    start_line = None
    end_line = None

    if target_line and 1 <= target_line <= len(lines):
        try:
            tree = ast.parse("\n".join(lines))
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            tree = None
        if tree is not None:
            for node in ast.walk(tree):
                if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    continue
                first = min([node.lineno] + [item.lineno for item in node.decorator_list])
                # Later matches in a parent-first walk are nested deeper
                if first <= target_line <= node.end_lineno and (start_line is None or first >= start_line):
                    keyword = {ast.FunctionDef: "def", ast.AsyncFunctionDef: "async def"}.get(type(node), "class")
                    enclosing_symbol = f"{keyword} {node.name}"
                    start_line, end_line = first, node.end_lineno
            return {"enclosingSymbol": enclosing_symbol, "startLine": start_line,
                    "endLine": end_line, "imports": imports}

        # The file does not parse. Walk backwards to a def or class whose block holds the line.
        for i in range(target_line - 1, -1, -1):
            stripped = lines[i].lstrip()
            if stripped.startswith(("def ", "async def ", "class ")):
                indent = len(lines[i]) - len(stripped)
                # Walk forward until indent returns to <= indent (non-blank)
                last = i + 1
                for j in range(i + 1, len(lines)):
                    if lines[j].strip() and (len(lines[j]) - len(lines[j].lstrip())) <= indent:
                        break
                    last = j + 1
                if last < target_line:
                    continue
                enclosing_symbol = stripped.split("(")[0].split(":")[0].strip()
                start_line, end_line = i + 1, last
                break

    return {
        "enclosingSymbol": enclosing_symbol,
        "startLine": start_line,
        "endLine": end_line,
        "imports": imports,
    }


def slice_code_context(code: str, file_path: str, target_line: Optional[int]) -> Dict[str, Any]:
    """
    Slice AST-scoped code context around target_line.
    Returns { enclosing_symbol, start_line, end_line, imports, code_slice }.
    """
    lines = code.splitlines()
    ext = os.path.splitext(file_path)[1].lower()

    ast_meta: Dict[str, Any] = {
        "enclosingSymbol": None,
        "startLine": None,
        "endLine": None,
        "imports": [],
    }

    if ext in JS_TS_EXTENSIONS and os.path.exists(SLICER_SCRIPT) and os.path.isdir(os.path.join(ANALYZER_DIR, "node_modules")):
        try:
            payload = json.dumps({"filePath": file_path, "code": code, "line": target_line})
            proc = subprocess.run(
                [settings.NODE_BIN, SLICER_SCRIPT],
                input=payload,
                text=True,
                capture_output=True,
                timeout=10,
                cwd=ANALYZER_DIR,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                ast_meta = json.loads(proc.stdout)
        except Exception:
            pass
    elif ext == ".py":
        ast_meta = _extract_python_context(lines, target_line)

    start_line = ast_meta.get("startLine")
    end_line = ast_meta.get("endLine")

    if not start_line or not end_line:
        if target_line and 1 <= target_line <= len(lines):
            start_line = max(1, target_line - 15)
            end_line = min(len(lines), target_line + 15)
        else:
            start_line = 1
            end_line = min(len(lines), 40)

    # Cap overly huge slices to ±25 lines around target_line, without leaving the symbol:
    # this range also limits which lines a repair may edit.
    if target_line and (end_line - start_line) > 80:
        start_line = max(start_line, target_line - 25)
        end_line = min(end_line, target_line + 25)

    code_slice = _format_code_slice(lines, start_line, end_line, target_line)

    return {
        "enclosing_symbol": ast_meta.get("enclosingSymbol"),
        "start_line": start_line,
        "end_line": end_line,
        "imports": ast_meta.get("imports", []),
        "code_slice": code_slice,
    }
