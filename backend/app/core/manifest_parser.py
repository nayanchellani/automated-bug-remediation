"""Read dependency manifests without resolving ranges or running package managers."""
import json
import re
from pathlib import PurePosixPath

import yaml
from packaging.requirements import InvalidRequirement, Requirement
from semantic_version import Version

# ecosystem, name, exact version, dev only, source file, kind
Entry = tuple[str, str, str | None, bool, str, str]

MANIFEST_NAMES = {"package.json", "package-lock.json", "pnpm-lock.yaml", "requirements.txt"}
MAX_MANIFEST_BYTES = 5_000_000
MAX_YAML_EVENTS = 2_000_000
MAX_YAML_DEPTH = 50
LOCAL_PREFIXES = ("file:", "link:", "workspace:", "portal:")
_YAML_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


def _kind(spec) -> str:
    return "local" if isinstance(spec, str) and spec.startswith(LOCAL_PREFIXES) else "registry"


def _object(value) -> dict:
    return value if isinstance(value, dict) else {}


def _load(text: str) -> dict:
    try:
        return _object(json.loads(text))
    except (ValueError, RecursionError):
        return {}


def _npm_pin(value) -> str | None:
    if not isinstance(value, str):
        return None
    version = value.strip().removeprefix("=").strip().removeprefix("v")
    try:
        return str(Version(version))
    except ValueError:
        return None


def parse_package_json(path: str, text: str) -> list[Entry]:
    data = _load(text)
    return [
        ("npm", name, _npm_pin(spec), group == "devDependencies", path, _kind(spec))
        for group in ("dependencies", "optionalDependencies", "devDependencies")
        for name, spec in _object(data.get(group)).items()
    ]


def parse_package_lock(path: str, text: str) -> list[Entry]:
    data = _load(text)
    results = []
    for key, meta in _object(data.get("packages")).items():
        if "node_modules/" in key and isinstance(meta, dict):
            name = meta.get("name") or key.rsplit("node_modules/", 1)[1]
            kind = "local" if meta.get("link") else _kind(meta.get("resolved"))
            version = None if kind == "local" else _npm_pin(meta.get("version"))
            results.append(("npm", str(name), version, bool(meta.get("dev")), path, kind))
    if results:
        return results

    # Lockfile v1 embeds nested dependencies under each entry.
    pending = [data]
    while pending:
        for name, meta in _object(pending.pop().get("dependencies")).items():
            if isinstance(meta, dict):
                version = meta.get("version")
                results.append(("npm", name, _npm_pin(version), bool(meta.get("dev")), path, _kind(version)))
                pending.append(meta)
    return results


def _yaml_documents(text: str) -> list:
    """Load plain YAML from an untrusted file. Every scalar stays a string.

    Aliases are rejected, so a small file cannot expand into a huge structure. Building from
    events keeps nesting off the Python stack and never constructs tagged objects.
    """
    documents = []
    stack = []  # [container, pending mapping key]

    def attach(value):
        if not stack:
            documents.append(value)
        elif isinstance(stack[-1][0], list):
            stack[-1][0].append(value)
        elif stack[-1][1] is None:
            if not isinstance(value, str):
                raise ValueError("Unsupported mapping key")
            stack[-1][1] = value
        else:
            stack[-1][0][stack[-1][1]] = value
            stack[-1][1] = None

    for count, event in enumerate(yaml.parse(text, Loader=_YAML_LOADER)):
        if count > MAX_YAML_EVENTS or len(stack) > MAX_YAML_DEPTH:
            raise ValueError("YAML is too large or too deeply nested")
        if isinstance(event, yaml.AliasEvent):
            raise ValueError("YAML aliases are not supported")
        if isinstance(event, yaml.ScalarEvent):
            attach(event.value)
        elif isinstance(event, (yaml.MappingStartEvent, yaml.SequenceStartEvent)):
            value = {} if isinstance(event, yaml.MappingStartEvent) else []
            attach(value)
            stack.append([value, None])
        elif isinstance(event, (yaml.MappingEndEvent, yaml.SequenceEndEvent)):
            stack.pop()
    return documents


def _pnpm_key(name: str, version: str) -> str:
    """Key of a resolved dependency. Aliases already hold the full key, such as other@1.0.0."""
    version = version.removeprefix("/")
    head = version.split("(", 1)[0]
    if "://" not in head and "@" in head[1:]:
        return version
    return f"{name}@{version}"


def parse_pnpm_lock(path: str, text: str) -> tuple[list[Entry], dict[str, set[str]], bool]:
    """Read pnpm lockfile versions 6 and 9. Track direct names per importer and missing graph edges."""
    results = {}
    direct: dict[str, set[str]] = {}
    incomplete = False
    try:
        documents = _yaml_documents(text)
    except (yaml.YAMLError, ValueError):
        return [], {}, True
    for data in map(_object, documents):
        if str(data.get("lockfileVersion", "")).split(".")[0] not in ("6", "9"):
            continue
        # Version 6 keys start with "/" and keep dependencies in packages. Version 9 uses snapshots.
        section = "snapshots" if str(data["lockfileVersion"]).startswith("9") else "packages"
        graph = {key.removeprefix("/"): meta for key, meta in _object(data.get(section)).items()
                 if isinstance(meta, dict)}
        # A single project in version 6 has no importers and lists its dependencies at the root.
        importers = _object(data.get("importers")) or {".": data}
        for folder, importer in importers.items():
            for group in ("dependencies", "optionalDependencies", "devDependencies"):
                for name, item in _object(_object(importer).get(group)).items():
                    version = item.get("version") if isinstance(item, dict) else item
                    if isinstance(version, str) and version:
                        direct.setdefault(folder, set()).add(name)

        # Walk production first, so a package is dev only when nothing else reaches it.
        for dev, groups in ((False, ("dependencies", "optionalDependencies")), (True, ("devDependencies",))):
            pending = [
                (name, _object(value).get("version") if isinstance(value, dict) else value)
                for importer in importers.values() for group in groups
                for name, value in _object(_object(importer).get(group)).items()
            ]
            seen = set()
            while pending:
                name, version = pending.pop()
                if not isinstance(version, str) or not version:
                    incomplete = True
                    continue
                if _kind(version) == "local":
                    results.setdefault((name, None, "local"), dev)
                    if version.startswith("link:"):
                        continue  # the linked project is an importer of its own
                key = _pnpm_key(name, version)
                if key in seen:
                    continue
                seen.add(key)
                if _kind(version) != "local":
                    package = key.split("(", 1)[0]
                    at = package.find("@", 1)
                    if at < 0:
                        continue
                    results.setdefault((package[:at], _npm_pin(package[at + 1:]), "registry"), dev)
                if key not in graph:
                    incomplete = True
                meta = graph.get(key, {})
                for group in ("dependencies", "optionalDependencies"):
                    pending.extend(_object(meta.get(group)).items())
    return [("npm", name, version, dev, path, kind)
            for (name, version, kind), dev in results.items()], direct, incomplete


def _npm_workspaces(text: str) -> set[str]:
    return {key for key in _object(_load(text).get("packages")) if key and "node_modules/" not in key}


def parse_requirements_txt(path: str, text: str) -> list[Entry]:
    results = []
    for line in re.sub(r"\\\r?\n", " ", text).splitlines():
        line = re.split(r"\s+(?:#|--hash[= ])", line.strip(), maxsplit=1)[0]
        if not line or line.startswith(("#", "-")):
            continue
        try:
            req = Requirement(line)
        except InvalidRequirement:
            continue
        if req.url:
            if req.url.startswith("file:"):
                results.append(("PyPI", req.name, None, False, path, "local"))
            continue
        specs = list(req.specifier)
        version = None
        if len(specs) == 1 and specs[0].operator == "==" and "*" not in specs[0].version:
            version = specs[0].version
        results.append(("PyPI", req.name, version, False, path, "registry"))
    return results


def parse_manifests(manifests: dict[str, str]) -> list[dict]:
    """Prefer usable locks over package.json, including for workspace members of the lock."""
    locks = {}
    covered = set()
    pnpm_direct: dict[PurePosixPath, set[str]] = {}
    incomplete_locks = set()
    for path, text in manifests.items():
        file = PurePosixPath(path)
        if file.name == "package-lock.json":
            entries = parse_package_lock(path, text)
            if entries:
                covered.update(file.parent / folder for folder in {".", *_npm_workspaces(text)})
        elif file.name == "pnpm-lock.yaml":
            entries, direct, incomplete = parse_pnpm_lock(path, text)
            if incomplete:
                incomplete_locks.add(path)
            if entries:
                for folder, names in direct.items():
                    pnpm_direct.setdefault(file.parent / folder, set()).update(names)
        else:
            continue
        locks[path] = entries

    unique = {}
    for path, text in manifests.items():
        file = PurePosixPath(path)
        if path in locks:
            entries = locks[path]
        elif file.name == "package.json" and file.parent not in covered:
            resolved = pnpm_direct.get(file.parent, set())
            entries = [entry for entry in parse_package_json(path, text) if entry[1] not in resolved]
        elif file.name == "requirements.txt":
            entries = parse_requirements_txt(path, text)
        else:
            continue
        for ecosystem, name, version, dev, source, kind in entries:
            if "\0" in name or "\0" in (version or ""):
                continue  # PostgreSQL text cannot store NUL
            key = ecosystem, name, version, source, kind
            if key not in unique or not dev:
                unique[key] = dict(ecosystem=ecosystem, name=name, version=version,
                                   is_dev=dev, source_file=source, kind=kind,
                                   incomplete_lock=source in incomplete_locks)
    return list(unique.values())
