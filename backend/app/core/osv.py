"""Resolve OSV querybatch matches via /v1/vulns/{id}."""
from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass
from pathlib import PurePosixPath

import httpx
from cvss import CVSS2, CVSS3, CVSS4
from cvss.exceptions import CVSSError
from packaging.utils import canonicalize_name
from packaging.version import Version as PythonVersion
from semantic_version import Version as SemVer

from app.core.manifest_parser import MAX_MANIFEST_BYTES
from app.models.dependency import Dependency

logger = logging.getLogger(__name__)
OSV_BATCH_URL = "https://api.osv.dev/v1/querybatch"
BATCH_SIZE = 100
MAX_PAGES = 20
DETAIL_CONCURRENCY = 8


@dataclass
class OSVVuln:
    osv_id: str
    package_name: str
    ecosystem: str
    installed_version: str | None
    fixed_version: str | None
    severity: str
    summary: str
    details: str | None


@dataclass
class AuditResult:
    vulns: list[OSVVuln]
    status: str = "completed"
    error: str | None = None


def _extract_severity(vuln: dict) -> str:
    scores = []
    for item in vuln.get("severity") or []:
        parser = {"CVSS_V2": CVSS2, "CVSS_V3": CVSS3, "CVSS_V4": CVSS4}.get(item.get("type"))
        if not parser:
            continue
        try:
            vector = str(item.get("score", ""))
            if parser is CVSS2:
                vector = vector.removeprefix("CVSS:2.0/")
            score = parser(vector).scores()[0]
            if score >= 9 and parser is not CVSS2:
                return "CRITICAL"
            scores.append(score)
        except (CVSSError, ValueError):
            continue
    if scores:
        score = max(scores)
        return "HIGH" if score >= 7 else "MEDIUM" if score >= 4 else "LOW"
    for field in ("database_specific", "ecosystem_specific"):
        label = str((vuln.get(field) or {}).get("severity", "")).upper()
        if label in ("CRITICAL", "HIGH", "MODERATE", "MEDIUM", "LOW"):
            return "MEDIUM" if label == "MODERATE" else label
    return "UNKNOWN"


def _name(ecosystem: str, name: str) -> str:
    return canonicalize_name(name) if ecosystem == "PyPI" else name


def _version(ecosystem: str, value: str):
    return PythonVersion(value) if ecosystem == "PyPI" else SemVer(value)


def _range_fix(events: list, ecosystem: str, installed) -> str | None:
    # The OSV schema recommends but does not require event ordering.
    ordered = []
    for event in events:
        kind, value = next(iter(event.items()))
        if kind == "introduced" and value == "0":
            continue
        ordered.append((_version(ecosystem, value), kind, value))
    active = any(e.get("introduced") == "0" for e in events)
    for boundary, kind, value in sorted(ordered):
        if boundary > installed or (kind == "last_affected" and boundary == installed):
            return value if active and kind == "fixed" else None
        active = kind == "introduced"
    return None


def _finding(dep: Dependency, osv_id: str, data: dict) -> OSVVuln:
    installed = _version(dep.ecosystem, dep.version)
    fixes = []
    severity = _extract_severity(data)
    for affected in data.get("affected") or []:
        package = affected.get("package") or {}
        if package.get("ecosystem") != dep.ecosystem:
            continue
        if _name(dep.ecosystem, package.get("name", "")) != _name(dep.ecosystem, dep.name):
            continue
        if severity == "UNKNOWN":
            severity = _extract_severity(affected)
        for span in affected.get("ranges") or []:
            if span.get("type") not in ("SEMVER", "ECOSYSTEM"):
                continue
            try:
                fix = _range_fix(span.get("events", []), dep.ecosystem, installed)
            except (ValueError, StopIteration):
                continue
            if fix and len(fix) <= 100:
                fixes.append(fix)
    fixed = min(fixes, key=lambda v: _version(dep.ecosystem, v), default=None)
    details = data.get("details")
    summary = data.get("summary") or details or "No summary available"
    return OSVVuln(osv_id, dep.name, dep.ecosystem, dep.version, fixed,
                   severity, summary[:500], details)


async def _query_pages(client, chunk, matches) -> tuple[int, int]:
    pending = [(dep, {"package": {"name": dep.name, "ecosystem": dep.ecosystem},
                      "version": dep.version}) for dep in chunk]
    successful = failed = 0
    for _ in range(MAX_PAGES):
        if not pending:
            break
        try:
            response = await client.post(OSV_BATCH_URL, json={"queries": [q for _, q in pending]})
            response.raise_for_status()
            results = response.json()["results"]
            if not isinstance(results, list) or len(results) != len(pending):
                raise ValueError("OSV response size mismatch")
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            logger.warning("OSV batch unavailable or malformed")
            break
        following = []
        for (dep, query), result in zip(pending, results):
            try:
                if not isinstance(result, dict) or "error" in result:
                    raise ValueError("Invalid OSV query result")
                references = result.get("vulns", [])
                if not isinstance(references, list):
                    raise ValueError("Invalid OSV advisory list")
                for ref in references:
                    identifier = ref["id"]
                    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,99}", identifier):
                        raise ValueError("Invalid OSV id")
                    matches.setdefault(identifier, {})[dep] = None
                token = result.get("next_page_token")
                if token:
                    if not isinstance(token, str) or token == query.get("page_token"):
                        raise ValueError("Invalid OSV page token")
                    following.append((dep, {**query, "page_token": token}))
                else:
                    successful += 1
            except (ValueError, KeyError, TypeError):
                failed += 1
        pending = following
    return successful, failed + len(pending)


async def _detail(client, identifier, deps) -> tuple[list[OSVVuln], bool]:
    try:
        response = await client.get(f"https://api.osv.dev/v1/vulns/{identifier}")
        response.raise_for_status()
        data = response.json()
        if data["id"] != identifier:
            raise ValueError("Missing advisory information")
        if data.get("withdrawn"):
            return [], True
        if not isinstance(data.get("affected"), list) or not data["affected"]:
            raise ValueError("Missing affected packages")
        if any(not isinstance(data.get(field) or "", str) for field in ("summary", "details")):
            raise ValueError("Invalid advisory text")
        return [_finding(dep, identifier, data) for dep in deps], True
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        logger.warning("OSV details unavailable for %s", identifier)
        return [_finding(dep, identifier, {"summary": "Advisory details unavailable"})
                for dep in deps], False


def _files(paths) -> str:
    paths = sorted(paths)
    return ", ".join(paths[:3]) + (f" and {len(paths) - 3} more" if len(paths) > 3 else "")


def _coverage_warnings(deps, skipped, tree) -> list[str]:
    """Say which packages were not checked, why, and what to do about it."""
    warnings = []
    incomplete = {dep.source_file for dep in deps if dep.incomplete_lock}
    if incomplete:
        warnings.append(f"Incomplete dependency graph in {_files(incomplete)}. "
                        "Regenerate the pnpm lockfile and push again.")
    npm = [dep for dep in skipped if dep.ecosystem == "npm"]
    python = [dep for dep in skipped if dep.ecosystem != "npm"]
    if npm:
        warnings.append(
            f"{len(npm)} npm package(s) were not checked because no exact version is known "
            f"({_files({dep.source_file for dep in npm})}). Commit an up-to-date package-lock.json "
            "or pnpm-lock.yaml and push again.")
    if python:
        warnings.append(
            f"{len(python)} Python package(s) were not checked because they have no exact version "
            f"({_files({dep.source_file for dep in python})}). Pin them with == and push again.")

    direct_only = {dep.source_file for dep in deps
                   if dep.kind != "local" and PurePosixPath(dep.source_file or "").name == "package.json"}
    if direct_only:
        warnings.append(f"Only direct dependencies were read from {_files(direct_only)}. "
                        "Transitive packages were NOT checked. Push an up-to-date npm or pnpm lockfile.")
        sizes = {entry["path"]: entry.get("size", 0) for entry in tree}
        folders = {folder for path in direct_only for folder in PurePosixPath(path).parents}
        for name in ("yarn.lock", "bun.lock", "bun.lockb"):
            found = [path for path in sizes if PurePosixPath(path).name == name
                     and PurePosixPath(path).parent in folders]
            if found:
                warnings.append(f"{_files(found)} was found, but {name} is not supported yet.")
        read = {dep.source_file for dep in deps}
        unread = [path for path in sizes if PurePosixPath(path).name in ("package-lock.json", "pnpm-lock.yaml")
                  and PurePosixPath(path).parent in folders and path not in read]
        large = [path for path in unread if sizes[path] >= MAX_MANIFEST_BYTES]
        broken = [path for path in unread if path not in large]
        if large:
            warnings.append(f"{_files(large)} was ignored because it is over 5 MB.")
        if broken:
            warnings.append(f"{_files(broken)} could not be used. It is invalid, does not list these "
                            "packages, or was written by pnpm 7 or older.")
    return warnings


async def batch_query(deps: list[Dependency], tree: list[dict] | None = None) -> AuditResult:
    unique = {}
    skipped = []
    for dep in deps:
        if dep.kind == "local":
            continue
        try:
            if not dep.version or dep.ecosystem not in ("npm", "PyPI"):
                raise ValueError("No supported pin")
            _version(dep.ecosystem, dep.version)
        except ValueError:
            skipped.append(dep)
            continue
        unique[dep.ecosystem, _name(dep.ecosystem, dep.name), dep.version] = dep

    if not unique:
        return AuditResult([], "partial", " ".join(
            ["No exact npm or PyPI versions available for audit."] + _coverage_warnings(deps, skipped, tree or [])))

    pinned = list(unique.values())
    matches = {}
    failed_files = set()
    successful = failed = missing = 0
    findings = []
    async with httpx.AsyncClient(timeout=15.0) as client:
        for start in range(0, len(pinned), BATCH_SIZE):
            ok, errors = await _query_pages(client, pinned[start:start + BATCH_SIZE], matches)
            successful += ok
            failed += errors
            if errors:
                failed_files.update(dep.source_file for dep in pinned[start:start + BATCH_SIZE])

        # Bound both requests and allocated tasks. One GET per unique advisory.
        ids = list(matches)
        for start in range(0, len(ids), DETAIL_CONCURRENCY):
            group = ids[start:start + DETAIL_CONCURRENCY]
            for rows, complete in await asyncio.gather(*(_detail(client, i, matches[i]) for i in group)):
                findings.extend(rows)
                missing += int(not complete)

    warnings = _coverage_warnings(deps, skipped, tree or [])
    if failed:
        warnings.append(f"OSV queries incomplete for {failed} dependencies. "
                        f"Affected batches include {_files(failed_files)}. Retry the audit.")
    if missing:
        warnings.append(f"Details unavailable for {missing} advisories.")
    if any(v.severity == "UNKNOWN" for v in findings):
        warnings.append("One or more advisories have unknown severity.")
    if warnings:
        status = "failed" if failed and not successful and not findings else "partial"
        return AuditResult(findings, status, " ".join(warnings))
    return AuditResult(findings)
