"""Upload source from the current directory with a private upload key."""
import argparse
import fnmatch
import io
import os
import secrets
import stat
import zipfile
from pathlib import Path
from urllib.error import HTTPError

from .transport import post

MAX_ARCHIVE = 20 * 1024 * 1024
EXCLUDED = {".git", ".venv", "venv", "__pycache__", ".pytest_cache", "node_modules", "dist", "build"}


def _blocked(name):
    name = name.lower()
    return (name in EXCLUDED or name.startswith((".env", "id_rsa"))
            or name.endswith((".key", ".pem", ".p12", ".pfx", ".pyc")))


def _ignored(path, rules):
    ignored = False
    for base, pattern in rules:
        negate = pattern.startswith("!")
        pattern = pattern.removeprefix("!")
        if pattern.endswith("/") and not path.is_dir():
            continue
        pattern = pattern.rstrip("/")
        target = path.relative_to(base).as_posix() if "/" in pattern else path.name
        pattern = pattern.removeprefix("/")
        if (fnmatch.fnmatchcase(target, pattern)
                or (pattern.startswith("**/") and fnmatch.fnmatchcase(target, pattern[3:]))):
            ignored = not negate
    return ignored


def files(root, inherited=()):
    rules = list(inherited)
    ignore = root / ".gitignore"
    if ignore.is_file() and not ignore.is_symlink():
        rules.extend((root, line.rstrip()) for line in ignore.read_text(encoding="utf-8-sig").splitlines()
                     if line.strip() and not line.startswith("#"))
    for path in sorted(root.iterdir()):
        attrs = getattr(path.lstat(), "st_file_attributes", 0)
        if (_blocked(path.name) or path.is_symlink() or attrs & stat.FILE_ATTRIBUTE_REPARSE_POINT
                or _ignored(path, rules)):
            continue
        if path.is_dir():
            yield from files(path, rules)
        elif path.is_file():
            yield path


def archive(root):
    buf = io.BytesIO()
    total = 0
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, strict_timestamps=False) as out:
        for index, path in enumerate(files(root), 1):
            total += path.stat().st_size
            if total > 100 * 1024 * 1024 or index > 5000:
                raise ValueError("Snapshot exceeds 100 MiB uncompressed or 5,000 files")
            out.write(path, path.relative_to(root).as_posix())
            if buf.tell() > MAX_ARCHIVE:
                raise ValueError("Archive exceeds 20 MiB")
        if not out.filelist:
            raise ValueError("No eligible files")
    if buf.tell() > MAX_ARCHIVE:
        raise ValueError("Archive exceeds 20 MiB")
    return buf.getvalue()


def push(root, release):
    key = os.environ.get("TRIAGE_UPLOAD_KEY")
    if not key:
        raise ValueError("Set TRIAGE_UPLOAD_KEY to a private snapshot upload key")
    url = os.environ.get("TRIAGE_URL", "http://localhost:8000").rstrip("/")
    if not release.strip() or len(release) > 100 or "\n" in release or "\r" in release:
        raise ValueError("Release must contain 1 to 100 characters on one line")
    boundary = secrets.token_hex(24)
    body = (f'--{boundary}\r\nContent-Disposition: form-data; name="release"\r\n\r\n{release}\r\n'
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="project.zip"\r\n'
            'Content-Type: application/zip\r\n\r\n').encode()
    body += archive(root) + f"\r\n--{boundary}--\r\n".encode()
    post(url + "/snapshots", key, body, f"multipart/form-data; boundary={boundary}", 30)


def main():
    parser = argparse.ArgumentParser(prog="triage")
    parser.add_argument("command", choices=["push"])
    parser.add_argument("--release", required=True)
    args = parser.parse_args()
    try:
        push(Path.cwd(), args.release)
    except HTTPError as exc:
        parser.error(f"Upload failed with HTTP {exc.code}. Check upload key and archive limits.")
    except ValueError as exc:
        parser.error(str(exc))
    except Exception as exc:
        parser.error(f"Snapshot failed ({type(exc).__name__})")
    print("Snapshot uploaded")


if __name__ == "__main__":
    main()
