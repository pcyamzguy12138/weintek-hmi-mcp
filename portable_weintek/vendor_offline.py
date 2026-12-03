# Source: pcyamzguy12138/weintek-hmi-mcp
"""Independent, cold-memory offline viewer. No installed HMI state is reused."""
from pathlib import Path, PurePosixPath
import shutil
import tarfile
import time

if __package__:
    from . import vendor, vendor_win, offline_workspace
else:
    import vendor
    import vendor_win, offline_workspace


DRIVERS = {"MODBUS_TCPIP", "MODBUS_RTU_ADJUST", "MODBUS_SERVER"}
MEMORY_DIRS = ("recipe", "datalog", "energy", "eventlog", "opcua_hda", "operationlog", "stringtable")


def unpack(runtime, folder, *, viewer_drivers=True):
    """Extract only plain contained members; reject links, traversal and bombs."""
    requested, names, total, project = set(), set(), 0, []
    with tarfile.open(runtime, "r:*") as arc:
        for index, member in enumerate(arc):
            if member.name in (".", "./") and member.isdir() and member.size == 0:
                continue
            name = member.name.removeprefix("./")
            part = PurePosixPath(name)
            reserved = {"CON", "PRN", "AUX", "NUL", *("COM"+str(i) for i in range(1, 10)),
                        *("LPT"+str(i) for i in range(1, 10))}
            if (index >= 20000 or part.is_absolute() or ".." in part.parts or
                    "\\" in name or ":" in name or not part.parts or
                    any(p.endswith((".", " ")) or p.split(".")[0].upper() in reserved for p in part.parts) or
                    not (member.isfile() or member.isdir())):
                raise ValueError("Unsupported or unsafe runtime archive member")
            target = folder.joinpath(*part.parts).resolve()
            if not target.is_relative_to(folder.resolve()) or target in names:
                raise ValueError("Runtime archive path collision or traversal")
            names.add(target)
            total += member.size
            if member.size > 512 * 1024**2 or total > 1536 * 1024**2:
                raise ValueError("Runtime archive exceeds public workflow size limits")
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            if viewer_drivers and "/driver/" in name:
                driver = part.name
                if not driver.endswith(".so") or driver[:-3] not in DRIVERS:
                    raise ValueError("Offline driver has not been qualified by this public workflow")
                requested.add(driver[:-3] + ".dll")
            target.parent.mkdir(parents=True, exist_ok=True)
            with arc.extractfile(member) as src, target.open("xb") as dst:
                shutil.copyfileobj(src, dst)
            if name in ("project", "mt8000/project"):
                project.append(target)
    if len(project) != 1 or project[0].stat().st_size == 0:
        raise ValueError("Runtime must contain one nonempty supported project member")
    return project[0], sorted(requested)


def private_bundle(home, folder, drivers):
    files = ("cMTViewer.exe", "com_c30.exe", "dserver.exe", "devicetype.def", "Languages.def",
             "edition", "reduce", "transtable.def", "xob_pos.def", "Config.xml", "hmi-info.xml", "system_tag.xml")
    for file in [*(home / name for name in files), *home.glob("*.dll")]:
        shutil.copy2(file, folder / file.name)
    for name in ("plugins", "qml", "translation"):
        shutil.copytree(home / name, folder / name)
    target = folder / "driver" / "win32"
    target.mkdir(parents=True)
    for name in drivers:
        shutil.copy2(home / "driver" / "win32" / name, target / name)
    if (folder / "HMI_memory").exists():
        raise ValueError("Private viewer memory is not initially empty")
    for name in MEMORY_DIRS:
        (folder / "HMI_memory" / name).mkdir(parents=True)
    if vendor.sha256(folder / "cMTViewer.exe") != vendor.sha256(home / "cMTViewer.exe"):
        raise ValueError("Private viewer executable copy differs")


def analyze(image):
    from PIL import ImageFilter, ImageStat

    sample = image.convert("RGB")
    sample.thumbnail((480, 270))
    stats = ImageStat.Stat(sample)
    gray = sample.convert("L")
    histogram = gray.filter(ImageFilter.FIND_EDGES).histogram()
    edges = sum(histogram[32:]) / max(1, sample.width * sample.height)
    entropy = gray.entropy()
    return dict(width=image.width, height=image.height, entropy=round(entropy, 4),
                edgeFraction=round(edges, 6),
                nonblank=entropy >= .5 and max(stats.stddev) >= 4 and edges >= .002)


def compare(paths):
    from PIL import Image, ImageChops, ImageStat

    if not isinstance(paths, (list, tuple)) or len(paths) != 2:
        raise ValueError("compare_images requires exactly two existing image paths")
    files = [Path(p).expanduser().resolve(strict=True) for p in paths]
    with Image.open(files[0]) as a, Image.open(files[1]) as b:
        if a.format != "PNG" or b.format != "PNG" or max(a.width*a.height, b.width*b.height) > 16_000_000:
            raise ValueError("Comparison requires PNG screenshots of at most 16 million pixels")
        result = dict(images=list(map(str, files)), sha256=[vendor.sha256(p) for p in files],
                      sameDimensions=a.size == b.size)
        if a.size == b.size:
            diff = ImageChops.difference(a.convert("RGB"), b.convert("RGB"))
            changed = diff.convert("RGB").point(lambda v: 255 if v else 0).convert("L").histogram()[0]
            result.update(identical=diff.getbbox() is None,
                          changedFraction=1 - changed / (a.width*a.height),
                          meanAbsoluteDifference=sum(ImageStat.Stat(diff).mean)/3)
        return result


def run(args):
    vendor_win.require_windows()
    vendor._arguments(args, ("runtime", "dest"), ("executable_path", "compare_images"))
    source = Path(args["runtime"]).expanduser().resolve(strict=True)
    if not source.is_file() or source.suffix.lower() != ".cxob":
        raise ValueError("Offline public workflow requires a .cxob file")
    executable = vendor.discover("cMTViewer.exe", args.get("executable_path"))
    comparison = compare(args["compare_images"]) if "compare_images" in args else None
    digest = vendor.sha256(source)
    folder = vendor.new_destination(args["dest"], source, executable)
    owned, main, private = None, None, None
    result = dict(ok=False, runtime=str(source), runtimeSha256=digest,
                  mode="offline", flag="-fs", coldMemory=True, deviceActions=False,
                  executable=str(executable), screenshot=None)
    try:
        private = offline_workspace.Workspace()
        root = Path(private.name)
        copied = root / "input.cxob"
        shutil.copy2(source, copied)
        if vendor.sha256(copied) != digest:
            raise ValueError("Private runtime copy differs")
        project, drivers = unpack(copied, root / "unpacked")
        private_bundle(executable.parent, root, drivers)
        viewer = root / "cMTViewer.exe"
        command = ["-fs", str(project), "-allinone"]
        result.update(privateRuntime=str(copied), projectMember=str(project), drivers=drivers,
                      command=[str(viewer), *command])
        owned = vendor_win.OwnedProcess(viewer, command)
        result["process"] = dict(pid=owned.pid, started=owned.started)
        until = time.monotonic() + 90
        while time.monotonic() < until:
            owned.check()
            candidates = [w for w in vendor_win.windows(owned.pid) if w["visible"] and
                          ("cMT Viewer" in w["title"] or "Simulation" in w["title"])]
            if len(candidates) == 1:
                main = candidates[0]["handle"]
                break
            if len(candidates) > 1:
                raise RuntimeError("Multiple owned viewer windows; no guessed capture")
            time.sleep(.25)
        else:
            raise TimeoutError("Owned offline viewer window was not ready")
        time.sleep(3)
        path = folder / "screen.png"
        dimensions = owned.helper("capture", main, path, "client")
        from PIL import Image
        with Image.open(path) as image:
            analysis = analyze(image)
        result.update(ok=analysis["nonblank"], screenshot=str(path), screenshotSha256=vendor.sha256(path),
                      image=analysis, capture=dimensions)
        if not result["ok"]:
            result["error"] = "Owned offline screenshot is blank or lacks sufficient visual structure"
        if comparison is not None:
            result["comparison"] = comparison
    except Exception as exc:
        result.update(ok=False, error=f"{type(exc).__name__}: {exc}")
    finally:
        if owned is not None:
            try:
                result["forcedCleanup"] = owned.close(main)
            except Exception as exc:
                result.update(ok=False, cleanupError=str(exc))
        if private is not None:
            try:
                private.cleanup()
                result["privateCopyRemoved"] = True
            except OSError as exc:
                result.update(ok=False, privateCopyRemoved=False, privateCleanupError=str(exc))
        result["runtimeUnchanged"] = source.is_file() and vendor.sha256(source) == digest
        if not result["runtimeUnchanged"]:
            result.update(ok=False, error="Offline workflow input changed")
    return vendor.receipt(folder, "offline", result)
