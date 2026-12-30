"""
Scan Orchestration Engine.

Coordinates OSV dependency vulnerability audits and static AST analysis
for a project snapshot, calculates a unified health score, persists
sub-scan and orchestrated-scan records, and yields SSE-compatible events.
"""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import AsyncGenerator, Dict, Any, List

from sqlalchemy import select, delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.snapshot import Snapshot
from app.models.dependency import Dependency
from app.models.vuln_audit import VulnAudit, Vulnerability
from app.models.scan import Scan
from app.models.finding import Finding
from app.models.orchestrated_scan import OrchestratedScan
from app.core.osv import AuditResult, batch_query, OSVVuln
from app.core.analyzer_runner import run_analysis, AnalyzerError

logger = logging.getLogger(__name__)

MAX_ORCHESTRATED_SCANS = 10


def _sse_event(event_type: str, data: Dict[str, Any]) -> str:
    """Format a dict as a Server-Sent Event frame."""
    return f"event: {event_type}\ndata: {json.dumps(data)}\n\n"


def calculate_health_score(
    vulns: List[OSVVuln],
    raw_findings: List[Dict[str, Any]],
) -> int:
    """
    Calculate a 0-100 health score based on severity weights.
    - CRITICAL vuln: -20
    - HIGH vuln / syntax error: -10
    - MEDIUM vuln / lint error: -5
    - LOW vuln / warning: -3
    """
    score = 100
    for v in vulns:
        sev = v.severity.upper()
        if sev == "CRITICAL":
            score -= 20
        elif sev == "HIGH":
            score -= 10
        elif sev == "MEDIUM":
            score -= 5
        else:
            score -= 3

    for f in raw_findings:
        sev = str(f.get("severity", "warning")).lower()
        ftype = str(f.get("type", "lint")).lower()
        if ftype == "syntax" or sev == "error":
            score -= 10
        else:
            score -= 3

    return max(0, min(100, score))


async def run_orchestrated_scan_stream(
    project_id: int,
    snapshot: Snapshot,
    db: AsyncSession,
) -> AsyncGenerator[str, None]:
    """
    Execute the multi-stage scan pipeline and yield SSE-formatted strings.
    """
    orch = OrchestratedScan(
        project_id=project_id,
        snapshot_id=snapshot.id,
        status="running",
        current_stage="init",
        started_at=datetime.now(timezone.utc),
    )
    db.add(orch)
    await db.flush()

    yield _sse_event("stage_start", {
        "orchestration_id": orch.id,
        "stage": "init",
        "message": "Initializing snapshot files and loading dependencies...",
    })

    # Load dependencies for OSV audit
    dep_res = await db.execute(
        select(Dependency).where(Dependency.snapshot_id == snapshot.id)
    )
    deps = list(dep_res.scalars().all())

    yield _sse_event("stage_complete", {
        "orchestration_id": orch.id,
        "stage": "init",
        "dependencies_count": len(deps),
    })

    # Stage 1 & 2: Run OSV Audit & Static Analysis concurrently
    orch.current_stage = "osv_audit"
    yield _sse_event("stage_start", {
        "orchestration_id": orch.id,
        "stage": "osv_audit",
        "message": f"Auditing {len(deps)} dependencies against OSV.dev...",
    })
    yield _sse_event("stage_start", {
        "orchestration_id": orch.id,
        "stage": "static_analysis",
        "message": "Analyzing source code AST & syntax...",
    })

    async def _do_osv() -> AuditResult:
        try:
            return await batch_query(deps, snapshot.tree)
        except Exception as exc:
            logger.warning("OSV audit failed during orchestration: %s", exc)
            return AuditResult([], "failed", "OSV audit failed.")

    async def _do_static() -> tuple[int, List[Dict[str, Any]], str | None, str | None]:
        try:
            files_cnt, findings, warning = await asyncio.to_thread(run_analysis, snapshot.archive_path)
            return files_cnt, findings, None, warning
        except AnalyzerError as exc:
            logger.warning("Static analysis failed during orchestration: %s", exc)
            return 0, [], str(exc) or "Static analysis failed.", None
        except Exception as exc:
            logger.warning("Unexpected static analysis error: %s", exc)
            return 0, [], str(exc) or "Static analysis failed.", None

    audit_result, (files_analyzed, raw_findings, static_err, static_warning) = await asyncio.gather(
        _do_osv(),
        _do_static(),
    )

    osv_vulns, osv_err = audit_result.vulns, audit_result.error
    # Persist VulnAudit
    vuln_audit = VulnAudit(
        project_id=project_id,
        snapshot_id=snapshot.id,
        status=audit_result.status,
        started_at=orch.started_at,
        finished_at=datetime.now(timezone.utc),
        vuln_count=len(osv_vulns),
        error=osv_err,
    )
    db.add(vuln_audit)
    await db.flush()

    if osv_vulns:
        db.add_all([
            Vulnerability(
                audit_id=vuln_audit.id,
                osv_id=v.osv_id,
                package_name=v.package_name,
                ecosystem=v.ecosystem,
                installed_version=v.installed_version,
                fixed_version=v.fixed_version,
                severity=v.severity,
                summary=v.summary,
                details=v.details,
            )
            for v in osv_vulns
        ])

    yield _sse_event("stage_complete", {
        "orchestration_id": orch.id,
        "stage": "osv_audit",
        "status": vuln_audit.status,
        "found": len(osv_vulns),
        "error": osv_err,
    })

    # Persist Static Scan
    static_scan = Scan(
        project_id=project_id,
        snapshot_id=snapshot.id,
        status="failed" if static_err else "completed",
        started_at=orch.started_at,
        finished_at=datetime.now(timezone.utc),
        files_analyzed=files_analyzed,
        finding_count=len(raw_findings),
        error=static_err or static_warning,
    )
    db.add(static_scan)
    await db.flush()

    if not static_err and raw_findings:
        db.add_all([
            Finding(
                scan_id=static_scan.id,
                type=str(f.get("type", "lint"))[:20],
                severity=str(f.get("severity", "warning"))[:20],
                rule=str(f.get("rule", "unknown"))[:100],
                file=str(f.get("file", ""))[:500],
                line=int(f.get("line") or 1),
                column=int(f.get("column") or 1),
                message=str(f.get("message", "")),
                snippet=str(f.get("snippet", "")),
            )
            for f in raw_findings
        ])

    yield _sse_event("stage_complete", {
        "orchestration_id": orch.id,
        "stage": "static_analysis",
        "status": "partial" if static_warning else static_scan.status,
        "files_analyzed": files_analyzed,
        "found": len(raw_findings),
        "error": static_err or static_warning,
    })

    # Stage 3: Validation & Health Scoring
    orch.current_stage = "validation"
    yield _sse_event("stage_start", {
        "orchestration_id": orch.id,
        "stage": "validation",
        "message": "Normalizing findings and computing health score...",
    })

    complete = audit_result.status == "completed" and not static_err and not static_warning
    health_score = calculate_health_score(osv_vulns, raw_findings) if complete else None
    total_findings = len(osv_vulns) + len(raw_findings)

    orch.vuln_audit_id = vuln_audit.id
    orch.scan_id = static_scan.id
    orch.health_score = health_score
    orch.total_findings = total_findings
    orch.current_stage = "completed"
    orch.finished_at = datetime.now(timezone.utc)

    errors = [f"{stage}: {err}" for stage, err in (("OSV", osv_err), ("Static", static_err or static_warning)) if err]
    orch.error = " | ".join(errors) or None
    if audit_result.status == "failed" and static_err:
        orch.status = "failed"
    else:
        orch.status = "completed" if complete else "partial"

    # Only retire children of expired full runs. Manual runs have separate retention.
    await db.flush()
    expired = (select(OrchestratedScan.id)
               .where(OrchestratedScan.project_id == project_id,
                      OrchestratedScan.status.in_(("completed", "failed", "partial")))
               .order_by(OrchestratedScan.started_at.desc(), OrchestratedScan.id.desc())
               .offset(MAX_ORCHESTRATED_SCANS))
    removed = await db.execute(
        delete(OrchestratedScan).where(OrchestratedScan.id.in_(expired))
        .returning(OrchestratedScan.scan_id, OrchestratedScan.vuln_audit_id)
    )
    children = removed.all()
    for model, ids in ((Scan, [row.scan_id for row in children if row.scan_id]),
                       (VulnAudit, [row.vuln_audit_id for row in children if row.vuln_audit_id])):
        if ids:
            await db.execute(delete(model).where(model.project_id == project_id, model.id.in_(ids)))

    await db.commit()

    yield _sse_event("stage_complete", {
        "orchestration_id": orch.id,
        "stage": "validation",
        "health_score": health_score,
        "total_findings": total_findings,
    })

    yield _sse_event("scan_complete", {
        "orchestration_id": orch.id,
        "status": orch.status,
        "error": orch.error,
        "health_score": health_score,
        "total_findings": total_findings,
        "vuln_audit_id": vuln_audit.id,
        "scan_id": static_scan.id,
    })
