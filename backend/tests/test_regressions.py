"""One test per bug found while reviewing the backend."""
import io
import json
import os
import zipfile
from datetime import datetime, timedelta, timezone

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from app.api.routers import snapshots
from app.core.analyzer_runner import run_analysis
from app.core.config import Settings
from app.core.context_slicer import slice_code_context
from app.core.orchestrator import MAX_ORCHESTRATED_SCANS, run_orchestrated_scan_stream
from app.core.osv import AuditResult
from app.core.repair import _edit_range, verify_patched_code
from app.main import app
from app.models.orchestrated_scan import OrchestratedScan
from app.models.project import Project
from app.models.scan import Scan
from app.models.snapshot import Snapshot
from app.models.user import User
from app.models.vuln_audit import VulnAudit


def client():
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def python_slice(code, line):
    result = slice_code_context(code, "app.py", line)
    return result["enclosing_symbol"], *_edit_range(result, line)


def test_python_slice_uses_the_function_that_holds_the_line():
    nested = "def outer(user):\n    def helper(x):\n        return x\n    y = helper(user)\n    return y['email']\n"
    assert python_slice(nested, 5) == ("def outer", 1, 5)
    assert python_slice(nested, 3) == ("def helper", 2, 3)
    wrapped = "@app.get('/')\nasync def view(\n    a,\n):\n    text = '''\nx\n'''\n    return a.b\n"
    assert python_slice(wrapped, 8) == ("async def view", 1, 8)
    assert python_slice("def a():\n    return 1\n\nresult = 1 / 0\n", 4) == (None, 4, 4)
    broken = nested + "def bad(:\n"  # falls back to indentation
    assert python_slice(broken, 5) == ("def outer", 1, 5)


def test_long_function_edits_stay_inside_the_function():
    code = "\n".join(["// before"] * 30 + ["function big() {", "  boom()"] + ["  x()"] * 98 + ["}"] + ["// after"] * 30)
    assert _edit_range(slice_code_context(code, "a.js", 32), 32) == (31, 57)
    assert _edit_range(slice_code_context(code, "a.js", 130), 130) == (105, 131)


def test_python_patch_with_new_undefined_name_fails():
    original = "def f(user):\n    return user['email'] + legacy\n"
    status, logs = verify_patched_code("a.py", original.replace("user['email']", "missing_helper(user)"), original=original)
    assert status == "failed" and "missing_helper" in logs and "legacy" not in logs
    assert verify_patched_code("a.py", original.replace("user['email']", "user.get('email')"), original=original)[0] == "static_passed"
    assert verify_patched_code("a.py", "x = 1\n", original="x = (\n")[0] == "static_passed"


def analyze(tmp_path, files):
    path = tmp_path / "a.zip"
    with zipfile.ZipFile(path, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return run_analysis(str(path))


def test_analyzer_reports_truncation(tmp_path):
    _, findings, warning = analyze(tmp_path, {"bad.js": "\n".join(f"u{i}()" for i in range(80))})
    assert len(findings) == 50 and "not shown" in warning
    assert analyze(tmp_path, {"ok.js": "x()"})[2] is None


def test_analyzer_accepts_decorators_enums_and_flow(tmp_path):
    _, findings, _ = analyze(tmp_path, {
        "service.ts": "function D(...a: any[]): any { return () => {} }\n@D()\nexport class A {\n"
                      "  @D() field = 1\n  constructor(@D() private x: string) {}\n}\n",
        "enum.ts": "export enum Color { Red }\nexport const c = Color.Red\n"
                   "export namespace N { export const v = 1 }\nexport const n = N.v\n",
        "flow.js": "// @flow\nimport type { T } from './t'\ntype P = { a: Foo }\nexport const f = (p: P): Bar => p.a\n",
        "plain.js": "export const less = (a, b, c) => a < b > (c)\nstillUndefined()\n",
    })
    assert [(f["file"], f["message"]) for f in findings] == [("plain.js", "'stillUndefined' is not defined")]


def test_dashboard_port_sets_the_default_cors_origin(monkeypatch):
    monkeypatch.delenv("CORS_ORIGINS", raising=False)
    monkeypatch.setenv("DASHBOARD_PORT", "5180")
    assert Settings(_env_file=None).CORS_ORIGINS == "http://localhost:5180"
    monkeypatch.setenv("CORS_ORIGINS", "https://dash.example.com")
    assert Settings(_env_file=None).CORS_ORIGINS == "https://dash.example.com"


async def sign_in(http, email="Owner@Example.com"):
    body = {"email": email, "password": "long-enough"}
    assert (await http.post("/auth/register", json=body)).status_code == 201
    token = (await http.post("/auth/login", json=body)).json()["access_token"]
    http.headers["Authorization"] = f"Bearer {token}"
    return (await http.get("/projects")).json()[0]["id"]


@pytest.mark.asyncio
async def test_accounts_ignore_email_case_and_need_a_password(test_db):
    async with client() as http:
        await sign_in(http)
        for email in ("owner@example.com", "OWNER@example.com"):
            assert (await http.post("/auth/register", json={"email": email, "password": "long-enough"})).status_code == 400
            assert (await http.post("/auth/login", json={"email": email, "password": "long-enough"})).status_code == 200
        for password in ("", "short", "x" * 5000):
            assert (await http.post("/auth/register", json={"email": "b@example.com", "password": password})).status_code == 422


@pytest.mark.asyncio
async def test_existing_mixed_case_and_short_password_accounts_still_work(test_db):
    from app.core.security import get_password_hash
    async with test_db() as db:
        db.add_all([User(email="Bob@example.com", password_hash=get_password_hash("old")),
                    User(email="bob@example.com", password_hash=get_password_hash("new"))])
        await db.commit()
    async with client() as http:
        for email, password, status in (("Bob@example.com", "old", 200), ("bob@example.com", "new", 200),
                                        ("bob@example.com", "old", 401)):
            assert (await http.post("/auth/login", json={"email": email, "password": password})).status_code == status


@pytest.mark.asyncio
async def test_login_attempts_are_limited(test_db):
    async with client() as http:
        body = {"email": "nobody@example.com", "password": "guess"}
        codes = [(await http.post("/auth/login", json=body)).status_code for _ in range(21)]
        assert codes == [401] * 20 + [429]
        assert (await http.post("/auth/refresh")).status_code == 401


@pytest.mark.asyncio
async def test_ingest_stores_nul_and_rejects_impossible_lines(test_db):
    async with client() as http:
        project = await sign_in(http)
        key = (await http.post(f"/projects/{project}/api-keys")).json()["raw_key"]
        event = {"name": "E", "message": "a\0b", "stack": "s\0", "frames": [{"file": "a\0.js", "line": 1}]}
        headers = {"X-API-Key": key}
        assert (await http.post("/ingest/error", json=event, headers=headers)).status_code == 202
        assert (await http.get(f"/projects/{project}/incidents")).json()[0]["message"] == "a\ufffdb"
        for line in (2**40, -1):
            event["frames"][0]["line"] = line
            assert (await http.post("/ingest/error", json=event, headers=headers)).status_code == 422


def source_zip(files):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return data.getvalue()


@pytest.mark.asyncio
async def test_pnpm_upload_long_names_and_project_deletion(test_db):
    lock = ("lockfileVersion: '9.0'\nimporters:\n  .:\n    dependencies:\n"
            "      a: {specifier: ^1.0.0, version: 1.0.0}\n      mine: {specifier: 'workspace:*', version: 'link:mine'}\n"
            "snapshots:\n  a@1.0.0:\n    dependencies: {b: 2.0.0}\n  b@2.0.0: {}\n")
    deep = "/".join(["d" * 50] * 7) + "/package.json"
    async with client() as http:
        project = await sign_in(http)
        key = (await http.post(f"/projects/{project}/api-keys?scope=upload")).json()["raw_key"]
        data = source_zip({"pnpm-lock.yaml": lock, deep: json.dumps({"dependencies": {"n" * 300: "1.0.0"}})})
        response = await http.post("/snapshots", files={"file": ("p.zip", data)}, headers={"X-API-Key": key})
        assert response.status_code == 201, response.text
        rows = (await http.get(f"/projects/{project}/dependencies")).json()
        assert {(row["name"], row["version"], row["kind"]) for row in rows} == {
            ("a", "1.0.0", "registry"), ("b", "2.0.0", "registry"), ("mine", None, "local"), ("n" * 300, "1.0.0", "registry")}
        folder = os.path.join(snapshots.STORAGE_DIR, str(project))
        assert os.listdir(folder)
        assert (await http.delete(f"/projects/{project}")).status_code == 200
        assert not os.path.exists(folder)


@pytest.mark.asyncio
async def test_full_scans_prune_their_audits_and_scans_and_show_truncation(test_db, monkeypatch):
    async def audit(deps, tree):
        return AuditResult([])
    monkeypatch.setattr("app.core.orchestrator.batch_query", audit)
    monkeypatch.setattr("app.core.orchestrator.run_analysis", lambda path: (1, [], "Some findings are not shown"))
    async with test_db() as db:
        user = User(email="scan@example.com", password_hash="x")
        db.add(user)
        await db.flush()
        project = Project(name="p", user_id=user.id)
        db.add(project)
        await db.flush()
        snapshot = Snapshot(project_id=project.id, sha256="x", file_count=0, total_bytes=0, tree=[], archive_path="x")
        db.add(snapshot)
        await db.flush()
        old = datetime.now(timezone.utc) - timedelta(days=1)
        attrs = dict(project_id=project.id, snapshot_id=snapshot.id, status="completed", started_at=old)
        manual = [Scan(**attrs), VulnAudit(**attrs)]
        db.add_all(manual)
        for _ in range(MAX_ORCHESTRATED_SCANS + 3):
            scan, audit_row = Scan(**attrs), VulnAudit(**attrs)
            db.add_all([scan, audit_row])
            await db.flush()
            db.add(OrchestratedScan(**attrs, scan_id=scan.id, vuln_audit_id=audit_row.id))
        await db.commit()
        events = [event async for event in run_orchestrated_scan_stream(project.id, snapshot, db)]
        final = json.loads(events[-1].split("data: ")[1])
        assert final["status"] == "partial" and final["health_score"] is None and "not shown" in final["error"]
        for row in manual:
            model = type(row)
            assert await db.scalar(select(func.count()).select_from(model)) == MAX_ORCHESTRATED_SCANS + 1
            assert await db.scalar(select(model.id).where(model.id == row.id)) == row.id
        assert await db.get(Scan, final["scan_id"])


def test_moved_undefined_name_is_not_grandfathered():
    before = "def f(flag):\n    if flag: return missing\n    return 0\n"
    after = "def f(flag):\n    if flag: return 0\n    return missing\n"
    assert verify_patched_code("a.py", after, original=before)[0] == "failed"
    assert verify_patched_code("a.py", "# comment\n" + before, original=before)[0] == "static_passed"


def test_enum_is_only_visible_in_its_own_scope(tmp_path):
    _, findings, _ = analyze(tmp_path, {"enum.ts":
        "function f(){enum E { A } console.log(E.A)}\nconsole.log(E.A)"})
    assert [(f["rule"], f["line"]) for f in findings] == [("no-undef", 2)]
