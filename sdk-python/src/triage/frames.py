import sysconfig
import traceback
from pathlib import Path

from .scrub import scrub

_STDLIB = Path(sysconfig.get_paths()["stdlib"]).resolve()


def _frame(filename, line, function, root):
    pseudo = filename.startswith("<")
    path = Path(filename).resolve() if not pseudo else None
    inside = path is not None and path.is_relative_to(root)
    in_app = (inside and not path.is_relative_to(_STDLIB)
              and not {"site-packages", "dist-packages"}.intersection(path.parts))
    name = path.relative_to(root).as_posix() if inside else (filename if pseudo else path.name)
    return dict(file=scrub(name)[-500:], line=line, function=scrub(function)[:200], in_app=in_app)


def extract_frames(exc, root, limit=50):
    root = Path(root).resolve()
    frames = traceback.extract_tb(exc.__traceback__, limit=-limit)
    return [_frame(f.filename, f.lineno, f.name, root) for f in reversed(frames)]
