"""Lockfile parsing and the wording of incomplete dependency audits."""
import json
import time

import pytest

from app.core.manifest_parser import parse_manifests
from app.core.osv import _coverage_warnings, batch_query
from app.models.dependency import Dependency

PNPM_9 = """
lockfileVersion: '9.0'
importers:
  .:
    dependencies:
      react-dom: {specifier: ^19.0.0, version: 19.0.0(react@19.0.0)}
      shared: {specifier: 'workspace:*', version: link:packages/shared}
      width-alias: {specifier: 'npm:string-width@4.2.3', version: string-width@4.2.3}
      from-git: {specifier: github:a/b, version: https://codeload.github.com/a/b/tar.gz/abc}
    devDependencies:
      vite: {specifier: ^8.0.0, version: 8.0.0}
  packages/shared:
    dependencies:
      '@scope/util': {specifier: 1.0.0, version: 1.0.0}
      local-tar: {specifier: file:../x, version: file:packages/x}
packages:
  react@19.0.0: {resolution: {integrity: x}}
snapshots:
  react-dom@19.0.0(react@19.0.0):
    dependencies: {react: 19.0.0, scheduler: 0.25.0}
  react@19.0.0: {}
  scheduler@0.25.0: {}
  string-width@4.2.3: {}
  vite@8.0.0:
    dependencies: {scheduler: 0.25.0, rolldown: 1.0.0}
    optionalDependencies: {fsevents: 2.3.3}
  rolldown@1.0.0:
    dependencies: {vite: 8.0.0}
  local-tar@file:packages/x:
    dependencies: {react: 18.0.0}
"""


def parsed(manifests):
    return {(d["name"], d["version"]): (d["is_dev"], d["kind"], d["source_file"]) for d in parse_manifests(manifests)}


def test_pnpm_9_workspace_transitive_dev_and_local():
    result = parsed({
        "pnpm-lock.yaml": PNPM_9,
        "package.json": '{"dependencies": {"react-dom": "^19.0.0"}}',
        "packages/shared/package.json": '{"dependencies": {"@scope/util": "^1"}}',
        "other/package.json": '{"dependencies": {"left": "^1"}}',
    })
    lock = "pnpm-lock.yaml"
    assert result == {
        ("react-dom", "19.0.0"): (False, "registry", lock),
        ("react", "19.0.0"): (False, "registry", lock),
        ("react", "18.0.0"): (False, "registry", lock),
        ("scheduler", "0.25.0"): (False, "registry", lock),  # also reached from a dev package
        ("string-width", "4.2.3"): (False, "registry", lock),
        ("from-git", None): (False, "registry", lock),
        ("@scope/util", "1.0.0"): (False, "registry", lock),
        ("shared", None): (False, "local", lock),
        ("local-tar", None): (False, "local", lock),
        ("vite", "8.0.0"): (True, "registry", lock),
        ("rolldown", "1.0.0"): (True, "registry", lock),
        ("fsevents", "2.3.3"): (True, "registry", lock),
        ("left", None): (False, "registry", "other/package.json"),
    }


def test_pnpm_6_without_importers():
    result = parsed({"pnpm-lock.yaml": """
lockfileVersion: '6.0'
dependencies:
  a: {specifier: ^1.0.0, version: 1.0.0(b@2.0.0)}
devDependencies:
  c: {specifier: ^3.0.0, version: 3.0.0}
packages:
  /a@1.0.0(b@2.0.0):
    dependencies: {'@s/b': 2.0.0}
    dev: false
  /@s/b@2.0.0: {dev: false}
  /c@3.0.0: {dev: true}
"""})
    assert {key: value[0] for key, value in result.items()} == {
        ("a", "1.0.0"): False, ("@s/b", "2.0.0"): False, ("c", "3.0.0"): True}


@pytest.mark.parametrize("text", [
    "{unclosed", "", "[]", "a: &a [x]\nb: [*a, *a]", "lockfileVersion: 5.4\ndependencies: {a: 1.0.0}",
    "lockfileVersion: '9.0'\nimporters: [1]\nsnapshots: 3", "lockfileVersion: '9.0'\nimporters: {.: {dependencies: {'': {version: 1.0.0}}}}",
    "? [a]\n: b", "x: !!python/object/apply:os.system ['exit 1']", "[" * 100_000, "a: \x00",
], ids=range(11))
def test_unusable_pnpm_lock_falls_back_to_package_json(text):
    start = time.monotonic()
    result = parsed({"pnpm-lock.yaml": text, "package.json": '{"dependencies": {"a": "^1"}}'})
    assert result == {("a", None): (False, "registry", "package.json")}
    assert time.monotonic() - start < 2


def test_npm_workspaces_and_local_packages():
    result = parsed({
        "package-lock.json": json.dumps({"packages": {
            "": {}, "packages/a": {"version": "1.0.0"},
            "node_modules/a": {"resolved": "packages/a", "link": True},
            "node_modules/b": {"version": "2.0.0"},
            "node_modules/c": {"version": "3.0.0", "resolved": "file:c.tgz"},
        }}),
        "packages/a/package.json": '{"dependencies": {"b": "^2"}}',
        "solo/package.json": '{"dependencies": {"x": "file:../x", "y": "link:../y", "z": "workspace:*"}}',
    })
    assert {key: value[1] for key, value in result.items()} == {
        ("a", None): "local", ("b", "2.0.0"): "registry", ("c", None): "local",
        ("x", None): "local", ("y", None): "local", ("z", None): "local"}


def dep(name, version=None, source="web/package.json", kind="registry", ecosystem="npm"):
    return Dependency(name=name, version=version, source_file=source, kind=kind, ecosystem=ecosystem)


def test_warnings_give_cause_files_and_fix():
    deps = [dep("a"), dep("b", "1.0.0"), dep("c", source="requirements.txt", ecosystem="PyPI")]
    tree = [{"path": "web/yarn.lock", "size": 5}, {"path": "pnpm-lock.yaml", "size": 6_000_000},
            {"path": "web/package-lock.json", "size": 10}, {"path": "unrelated/yarn.lock", "size": 5}]
    text = " ".join(_coverage_warnings(deps, [deps[0], deps[2]], tree))
    assert "1 npm package(s) were not checked because no exact version is known (web/package.json)" in text
    assert "1 Python package(s) were not checked because they have no exact version (requirements.txt)" in text
    assert "push again" in text
    assert "Only direct dependencies were read from web/package.json. Transitive packages were NOT checked." in text
    assert "web/yarn.lock was found, but yarn.lock is not supported yet." in text
    assert "pnpm-lock.yaml was ignored because it is over 5 MB." in text
    assert "web/package-lock.json could not be used." in text
    assert "unrelated" not in text


@pytest.mark.asyncio
async def test_local_packages_are_not_queried_or_counted_as_missing(monkeypatch):
    async def pages(client, chunk, matches):
        assert [item.name for item in chunk] == ["b"]
        return len(chunk), 0
    monkeypatch.setattr("app.core.osv._query_pages", pages)
    result = await batch_query([dep("b", "1.0.0", "pnpm-lock.yaml"), dep("mine", None, "pnpm-lock.yaml", "local")])
    assert (result.status, result.error) == ("completed", None)


@pytest.mark.asyncio
async def test_exact_package_json_versions_are_still_partial(monkeypatch):
    async def pages(client, chunk, matches):
        return len(chunk), 0
    monkeypatch.setattr("app.core.osv._query_pages", pages)
    result = await batch_query([dep("b", "1.0.0")])
    assert result.status == "partial" and "NOT checked" in result.error


@pytest.mark.asyncio
async def test_incomplete_workspace_retains_missing_packages_and_withholds_score(monkeypatch):
    async def pages(client, chunk, matches):
        return len(chunk), 0

    monkeypatch.setattr("app.core.osv._query_pages", pages)
    lock = """lockfileVersion: '9.0'
importers:
  packages/web:
    dependencies:
      a: {version: 1.0.0}
"""
    rows = parse_manifests({"pnpm-lock.yaml": lock, "packages/web/package.json":
                            '{"dependencies":{"a":"^1","b":"2.0.0"}}'})
    assert sorted((r["name"], r["version"]) for r in rows) == [("a", "1.0.0"), ("b", "2.0.0")]
    # Missing graph alone must also trigger partial coverage without a fallback manifest.
    for subset in (rows, parse_manifests({"pnpm-lock.yaml": lock})):
        result = await batch_query([Dependency(**r) for r in subset])
        assert result.status == "partial" and "Incomplete dependency graph" in result.error
