# Source: pcyamzguy12138/weintek-hmi-mcp
"""Portable official-vendor entry points; Windows, no internal workspace imports.

compile_project({project, dest, executable_path?}) ->
  {ok, project, runtime, sourceSha256, runtimeSha256, errors, warnings, receipt}.
offline({runtime, dest, executable_path?, compare_images?: [pngA, pngB]}) ->
  {ok, runtime, runtimeSha256, screenshot, screenshotSha256, receipt, comparison?}.
Both destinations must be NEW directories. Failure after staging returns an
ok=false receipt, never silently reuses an old output. No online/device mode.

Ship vendor.py, vendor_win.py, vendor_worker.py, vendor_offline.py together.
Requires Python 3.10+, Windows, Pillow>=11.2.1, psutil, pywin32, pywinauto.
The official licensed EBPro installation is discovered, never redistributed.
Only owned-process window messages and captures are used; no global input.
"""
import hashlib
import json
import os
from pathlib import Path
import tarfile
from datetime import datetime, timezone

if __package__:
    from . import vendor_win
else:
    import vendor_win


REQUIRED_FILES = ("vendor.py", "vendor_win.py", "vendor_worker.py", "vendor_offline.py")
DEPENDENCIES = ("Pillow>=11.2.1", "psutil>=5.9", "pywin32>=306", "pywinauto>=0.6.8")
COMPILE_SCHEMA = dict(type="object", required=["project", "dest"], additionalProperties=False,
                      properties={k: dict(type="string") for k in ("project", "dest", "executable_path")})
OFFLINE_SCHEMA = dict(type="object", required=["runtime", "dest"], additionalProperties=False,
                      properties={**{k: dict(type="string") for k in ("runtime", "dest", "executable_path")},
                                  "compare_images": dict(type="array", minItems=2, maxItems=2,
                                                         items=dict(type="string"))})


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _arguments(args, required, optional):
    if not isinstance(args, dict) or not set(required) <= set(args) <= set(required) | set(optional):
        raise ValueError("Invalid vendor arguments")
    for key in set(args) - {"compare_images"}:
        if not isinstance(args[key], (str, os.PathLike)) or not str(args[key]).strip():
            raise ValueError("Vendor file arguments must be nonempty paths")


def discover(name, executable_path=None):
    """Explicit executable override, EBPRO_HOME, then registered installation.

    No machine-specific drive path is embedded. If discovery fails, the error
    requests the explicit executable_path rather than guessing a user's files.
    """
    if name not in ("EasyBuilder Pro.exe", "cMTViewer.exe"):
        raise ValueError("Unsupported official executable")
    if executable_path is not None:
        path = Path(executable_path).expanduser().resolve(strict=True)
        if not path.is_file() or path.name.casefold() != name.casefold():
            raise ValueError("executable_path must name " + name)
        return path
    candidates = []
    if os.environ.get("EBPRO_HOME"):
        candidates.append(Path(os.environ["EBPRO_HOME"]).expanduser())
    if os.name == "nt":
        import winreg
        root = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
        specific = root + r"\{EE198B2E-B0DD-4123-8E74-E1BBFEC8C8D8}_is1"
        for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            for view in (winreg.KEY_WOW64_32KEY, winreg.KEY_WOW64_64KEY):
                try:
                    with winreg.OpenKey(hive, specific, 0, winreg.KEY_READ | view) as key:
                        candidates.append(Path(winreg.QueryValueEx(key, "InstallLocation")[0]))
                except OSError:
                    pass
                try:
                    with winreg.OpenKey(hive, root, 0, winreg.KEY_READ | view) as branch:
                        for index in range(winreg.QueryInfoKey(branch)[0]):
                            try:
                                with winreg.OpenKey(branch, winreg.EnumKey(branch, index)) as key:
                                    display = winreg.QueryValueEx(key, "DisplayName")[0]
                                    if str(display).startswith("EasyBuilder Pro"):
                                        candidates.append(Path(winreg.QueryValueEx(key, "InstallLocation")[0]))
                            except OSError:
                                continue
                except OSError:
                    pass
    for home in candidates:
        for folder in (home, home / "EBpro", home / "EasyBuilder Pro"):
            path = folder / name
            if path.is_file():
                return path.resolve(strict=True)
    raise FileNotFoundError("Official installation not found; set EBPRO_HOME or provide executable_path")


def new_destination(dest, source, executable):
    folder = Path(dest).expanduser().resolve()
    if folder.exists():
        raise FileExistsError("Vendor destination must not exist")
    if folder.is_relative_to(executable.parent) or source.is_relative_to(folder):
        raise ValueError("Destination must not overlap the installation or input")
    folder.mkdir(parents=True, exist_ok=False)
    return folder


def receipt(folder, kind, result):
    path = folder / (kind + ".json")
    result.update(receipt=str(path), finishedAt=datetime.now(timezone.utc).isoformat(),
                  deviceActions=False, fieldVerified=False)
    with path.open("x", encoding="utf8") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
    return result


def compile_project(args):
    """Compile an independent byte-exact copy through the official editor.

    No existing editor frame is attached, saved, closed or sent commands.
    Unknown vendor dialogs produce a failed receipt instead of blind clicks.
    """
    import shutil

    vendor_win.require_windows()
    _arguments(args, ("project", "dest"), ("executable_path",))
    source = Path(args["project"]).expanduser().resolve(strict=True)
    if not source.is_file() or source.suffix.lower() != ".cmtp":
        raise ValueError("Official public compilation requires a .cmtp file")
    executable = discover("EasyBuilder Pro.exe", args.get("executable_path"))
    digest = sha256(source)
    folder = new_destination(args["dest"], source, executable)
    project = folder / source.name
    runtime = project.with_suffix(".cxob")
    result = dict(ok=False, source=str(source), project=str(project), runtime=str(runtime),
                  sourceSha256=digest, runtimeSha256=None, errors=None, warnings=None,
                  executable=str(executable), executableSha256=sha256(executable))
    try:
        shutil.copy2(source, project)
        if sha256(project) != digest:
            raise ValueError("Independent compiler copy differs from the input")
        result.update(vendor_win.compile_owned(project, runtime, executable, folder))
        if runtime.is_file():
            result["runtimeSha256"] = sha256(runtime)
        if result.get("ok"):
            with tarfile.open(runtime, "r:*") as arc:
                members = [m for m in arc if m.name.removeprefix("./") in ("project", "mt8000/project")]
                if len(members) != 1 or not members[0].isfile() or not members[0].size:
                    raise ValueError("Compiler output does not contain a unique runtime project")
    except Exception as exc:
        result.update(ok=False, error=f"{type(exc).__name__}: {exc}")
    finally:
        result["sourceUnchanged"] = source.is_file() and sha256(source) == digest
        result["projectUnchanged"] = project.is_file() and sha256(project) == digest
        if not result["sourceUnchanged"] or not result["projectUnchanged"]:
            result.update(ok=False, error="Input or isolated project changed; not a verified compile pair")
    return receipt(folder, "compile", result)


def offline(args):
    """Cold-start the official private -fs viewer and capture only its client.

    compare_images optionally compares two existing input PNGs (no clicks,
    input injection or additional viewer runs). Pixel changes do not prove
    PLC behavior or semantic equivalence.
    """
    if __package__:
        from . import vendor_offline
    else:
        import vendor_offline
    return vendor_offline.run(args)
