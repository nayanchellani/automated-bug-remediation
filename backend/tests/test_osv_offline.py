"""Offline regression checks for dependency audits."""
import json
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from app.core.manifest_parser import parse_manifests
from app.core.orchestrator import run_orchestrated_scan_stream
from app.core.osv import AuditResult, _extract_severity, _finding, batch_query
from app.models.dependency import Dependency
from app.models.snapshot import Snapshot


def test_local_lock_precedence_and_extras():
    deps = parse_manifests({
        "api/package.json": '{"dependencies":{"lib":"^1"}}',
        "api/package-lock.json": json.dumps({"packages": {
            "node_modules/lib": {"version": "1.1.0"},
            "node_modules/nested/node_modules/lib": {"version": "2.1.0"},
        }}),
        "web/package.json": '{"dependencies":{"lib":"^3","other":"2.0.0"}}',
        "requirements.txt": "abc[fast]==1.2.3 ; python_version >= '3.9'\ndefg==2.*",
    })
    assert [(d["name"], d["version"]) for d in deps] == [
        ("lib", "1.1.0"), ("lib", "2.1.0"), ("lib", None), ("other", "2.0.0"),
        ("abc", "1.2.3"), ("defg", None),
    ]


def dep(version="1.2.0"):
    return Dependency(ecosystem="npm", name="lib", version=version, source_file="package.json")


def affected(name, ecosystem="npm"):
    return {
        "package": {"name": name, "ecosystem": ecosystem},
        "ranges": [{"type": "ECOSYSTEM", "events": [
            {"introduced": "0"}, {"fixed": "1.0.0"},
            {"fixed": "1.10.0"}, {"introduced": "1.2.0"},
        ]}],
    }


def test_cvss_and_range_matching():
    data = {
        "affected": [affected("other"), affected("my-lib", "PyPI")],
        "severity": [{"type": "CVSS_V3", "score": "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H"}],
    }
    package = Dependency(ecosystem="PyPI", name="my_lib", version="1.9rc1")
    finding = _finding(package, "ID", data)
    assert finding.fixed_version == "1.10.0"
    assert finding.severity == "CRITICAL"
    assert _finding(dep(), "ID", data).fixed_version is None
    package.version = "1.1"
    assert _finding(package, "ID", data).fixed_version is None
    assert _extract_severity({"severity": [{"type": "CVSS_V3", "score": "bad"}]}) == "UNKNOWN"
    assert _extract_severity({"database_specific": {"severity": "MODERATE"}}) == "MEDIUM"


@pytest.mark.asyncio
async def test_pages_deduplication_and_missing_detail():
    requests = []

    def handle(request):
        requests.append(request)
        if request.method == "POST":
            queries = json.loads(request.content)["queries"]
            if len(requests) == 1:
                assert len(queries) == 2
                return httpx.Response(200, json={"results": [
                    {"vulns": [{"id": "A"}]},
                    {"vulns": [{"id": "A"}], "next_page_token": "two"},
                ]})
            assert len(queries) == 1 and queries[0]["version"] == "1.0.0"
            assert queries[0]["page_token"] == "two"
            return httpx.Response(200, json={"results": [{"vulns": [{"id": "A"}, {"id": "B"}]}]})
        if request.url.path.endswith("/B"):
            return httpx.Response(503)
        return httpx.Response(200, json={"id": "A", "summary": "test", "affected": [affected("lib")]})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    with patch("app.core.osv.httpx.AsyncClient", return_value=client):
        result = await batch_query([dep(), dep(), dep("1.0.0"), dep("^3")])
    assert len(requests) == 4
    assert result.status == "partial"
    assert "1 npm package(s) were not checked because no exact version is known (package.json)" in result.error
    assert [(v.osv_id, v.fixed_version) for v in result.vulns] == [
        ("A", "1.10.0"), ("A", None), ("B", None),
    ]
    assert result.vulns[-1].severity == "UNKNOWN"


@pytest.mark.asyncio
@pytest.mark.parametrize("payload", [{"results": []}, {"results": [{"vulns": {}}]}])
async def test_malformed_batch_fails(payload):
    client = httpx.AsyncClient(transport=httpx.MockTransport(
        lambda request: httpx.Response(200, json=payload)
    ))
    with patch("app.core.osv.httpx.AsyncClient", return_value=client):
        result = await batch_query([dep()])
    assert result.status == "failed"
    assert result.error


@pytest.mark.asyncio
async def test_partial_scan_has_no_score():
    db = MagicMock()
    db.execute = AsyncMock()
    db.execute.return_value = MagicMock()
    db.flush = AsyncMock()
    db.commit = AsyncMock()
    result = AuditResult([], "partial", "Skipped unpinned dependencies.")
    with patch("app.core.orchestrator.batch_query", return_value=result), patch(
        "app.core.orchestrator.run_analysis", return_value=(1, [], None)
    ):
        frames = [frame async for frame in run_orchestrated_scan_stream(1, Snapshot(id="s"), db)]
    final = json.loads(frames[-1].split("data: ")[1])
    assert final["status"] == "partial"
    assert final["health_score"] is None
    assert result.error in final["error"]
