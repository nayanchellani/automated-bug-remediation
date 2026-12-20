"""Read dependency manifests without resolving ranges or running package managers."""
import json
import re
from pathlib import PurePosixPath

from packaging.requirements import InvalidRequirement, Requirement
from semantic_version import Version

Entry = tuple[str, str, str | None, bool, str]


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
        ("npm", name, _npm_pin(spec), group == "devDependencies", path)
        for group in ("dependencies", "optionalDependencies", "devDependencies")
        for name, spec in _object(data.get(group)).items()
    ]


def parse_package_lock(path: str, text: str) -> list[Entry]:
    data = _load(text)
    results = []
    for key, meta in _object(data.get("packages")).items():
        if "node_modules/" in key and isinstance(meta, dict) and not meta.get("link"):
            name = meta.get("name") or key.rsplit("node_modules/", 1)[1]
            results.append(("npm", str(name), _npm_pin(meta.get("version")), bool(meta.get("dev")), path))
    if results:
        return results

    # Lockfile v1 embeds nested dependencies under each entry.
    pending = [data]
    while pending:
        for name, meta in _object(pending.pop().get("dependencies")).items():
            if isinstance(meta, dict):
                results.append(("npm", name, _npm_pin(meta.get("version")), bool(meta.get("dev")), path))
                pending.append(meta)
    return results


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
            continue
        specs = list(req.specifier)
        version = None
        if len(specs) == 1 and specs[0].operator == "==" and "*" not in specs[0].version:
            version = specs[0].version
        results.append(("PyPI", req.name, version, False, path))
    return results


def parse_manifests(manifests: dict[str, str]) -> list[dict]:
    """Prefer usable locks in the same directory and retain distinct installations."""
    locks = {
        PurePosixPath(path).parent: parse_package_lock(path, text)
        for path, text in manifests.items()
        if PurePosixPath(path).name == "package-lock.json"
    }
    unique = {}
    for path, text in manifests.items():
        file = PurePosixPath(path)
        if file.name == "package-lock.json":
            entries = locks[file.parent]
        elif file.name == "package.json" and not locks.get(file.parent):
            entries = parse_package_json(path, text)
        elif file.name == "requirements.txt":
            entries = parse_requirements_txt(path, text)
        else:
            continue
        for ecosystem, name, version, dev, source in entries:
            key = ecosystem, name, version, source
            if key not in unique or not dev:
                unique[key] = dict(ecosystem=ecosystem, name=name, version=version,
                                   is_dev=dev, source_file=source)
    return list(unique.values())
