# Source: pcyamzguy12138/weintek-hmi-mcp
"""Read-only public audits. No GUI, process launch, downloads or runtime writes.

run({mode: 'installation', executable_path?, dest?})
run({mode: 'images', first, second, dest?, montage?: true})
run({mode: 'runtime-texts', runtime, terms?, match?: 'contains', member?,
     encoding?: 'utf-8', dest?})

Omit dest for a return-only audit. A supplied dest MUST be a new directory.
Runtime mode always returns/exports ALL validated HA04 records; terms adds
a search result, never silently filters the full export. match is contains
or exact. Supported project members are project and mt8000/project.
Images must be same-size PNGs. Comparison is RGB (alpha ignored), with no
resizing, alignment, OCR, semantic assertions or automatic GUI actions.

Ship the four REQUIRED_FILES together. Only image mode needs Pillow.
"""
import hashlib
import json
import os
from pathlib import Path


REQUIRED_FILES = ("visual_audits.py", "visual_audit_images.py",
                  "visual_audit_installation.py", "visual_audit_texts.py")
DEPENDENCIES = ("Pillow>=10",)


def _keys(args, required, optional=()):
    if not isinstance(args, dict) or not set(required) <= set(args) <= set(required) | set(optional):
        raise ValueError("Invalid audit arguments; required=" + str(tuple(required)) +
                         ", optional=" + str(tuple(optional)))


def _path(value):
    if not isinstance(value, (str, os.PathLike)) or not str(value).strip():
        raise ValueError("Audit paths must be nonempty file paths")
    return Path(value).expanduser().resolve(strict=True)


def _sha(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _destination(value, sources=(), forbidden_roots=()):
    if value is None:
        return None
    if not isinstance(value, (str, os.PathLike)) or not str(value).strip():
        raise ValueError("Audit destination must be a nonempty directory path")
    folder = Path(value).expanduser().resolve()
    if folder.exists():
        raise FileExistsError("Audit destination must not already exist")
    if any(folder.is_relative_to(Path(root)) for root in forbidden_roots):
        raise ValueError("Audit output is inside a protected input directory")
    if any(Path(source).is_relative_to(folder) for source in sources):
        raise ValueError("Audit output must not contain an input")
    folder.mkdir(parents=True, exist_ok=False)
    return folder


def _finish(result, folder):
    result.update(guiStarted=False, deviceActions=False, sourceModified=False)
    if folder is not None:
        path = folder / "audit.json"
        result["receipt"] = str(path)
        with path.open("x", encoding="utf8") as stream:
            json.dump(result, stream, ensure_ascii=False, indent=2)
    return result


def run(args):
    if not isinstance(args, dict):
        raise ValueError("Audit requires an argument object")
    mode = args.get("mode")
    if mode == "installation":
        _keys(args, ("mode",), ("executable_path", "dest"))
        if __package__:
            from . import visual_audit_installation as implementation
        else:
            import visual_audit_installation as implementation
    elif mode == "images":
        _keys(args, ("mode", "first", "second"), ("dest", "montage"))
        if __package__:
            from . import visual_audit_images as implementation
        else:
            import visual_audit_images as implementation
    elif mode == "runtime-texts":
        _keys(args, ("mode", "runtime"), ("terms", "match", "member", "encoding", "dest"))
        if __package__:
            from . import visual_audit_texts as implementation
        else:
            import visual_audit_texts as implementation
    else:
        raise ValueError("mode must be installation, images or runtime-texts")
    return implementation.run(args)
