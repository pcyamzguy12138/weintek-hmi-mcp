# Source: pcyamzguy12138/weintek-hmi-mcp
"""Small, process-scoped Win32 closure for official compilation and capture.

Uses the established WM_COMMAND 33365 / F5 compiler route, native compile
control IDs 1297/1508, and dialog-scoped LegacyIAccessible status reading.
Never attaches to an existing editor or changes global keyboard focus.
"""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time


def require_windows():
    if os.name != "nt":
        raise RuntimeError("Official vendor workflows require Windows")


def windows(pid, parent=None):
    import win32gui
    import win32process

    found = []
    def collect(handle, _):
        if win32process.GetWindowThreadProcessId(handle)[1] == pid:
            found.append(dict(handle=handle, title=win32gui.GetWindowText(handle),
                              className=win32gui.GetClassName(handle),
                              id=win32gui.GetDlgCtrlID(handle),
                              visible=bool(win32gui.IsWindowVisible(handle)),
                              enabled=bool(win32gui.IsWindowEnabled(handle))))
    if parent is None:
        win32gui.EnumWindows(collect, None)
    else:
        if win32process.GetWindowThreadProcessId(parent)[1] != pid:
            raise RuntimeError("Parent window is not owned")
        win32gui.EnumChildWindows(parent, collect, None)
    return found


class OwnedProcess:
    def __init__(self, executable, arguments):
        require_windows()
        import psutil

        self.executable = Path(executable).resolve(strict=True)
        info = subprocess.STARTUPINFO()
        info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        info.wShowWindow = 4  # SW_SHOWNOACTIVATE, never activate another user's frame.
        self.popen = subprocess.Popen([str(self.executable), *map(str, arguments)],
                                      cwd=self.executable.parent, startupinfo=info,
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.proc = psutil.Process(self.popen.pid)
        self.started = self.proc.create_time()
        self.children = {}

    @property
    def pid(self):
        return self.proc.pid

    def check(self, handle=None):
        import psutil
        import win32gui
        import win32process

        if (self.popen.poll() is not None or self.proc.create_time() != self.started or
                Path(self.proc.exe()).resolve() != self.executable):
            raise RuntimeError("Owned vendor process exited or changed identity")
        try:
            for child in self.proc.children(recursive=True):
                self.children[child.pid] = child.create_time()
            if self.proc.memory_info().rss > 3072 * 1024 * 1024:
                raise MemoryError("Owned vendor process exceeded the 3072 MiB memory limit")
        except psutil.NoSuchProcess as exc:
            raise RuntimeError("Owned vendor process exited") from exc
        if handle is not None and (not win32gui.IsWindow(handle) or
                win32process.GetWindowThreadProcessId(handle)[1] != self.pid):
            raise RuntimeError("Target window is not owned by this run")

    def post(self, handle, message, wparam=0, lparam=0):
        import win32gui

        self.check(handle)
        win32gui.PostMessage(handle, message, wparam, lparam)

    def helper(self, mode, handle, *args, timeout=15):
        import psutil

        self.check(handle)
        script = Path(__file__).with_name("vendor_worker.py")
        command = [sys.executable, "-I", str(script), mode, str(handle), str(self.pid),
                   str(self.started), *map(str, args)]
        child = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                 creationflags=subprocess.CREATE_NO_WINDOW)
        started = time.monotonic()
        try:
            monitor = psutil.Process(child.pid)
            while child.poll() is None:
                self.check(handle)
                if time.monotonic() - started > timeout:
                    raise TimeoutError("Owned window helper timed out")
                try:
                    if sum(p.memory_info().rss for p in [monitor, *monitor.children(recursive=True)]) > 512 * 1024**2:
                        raise MemoryError("Owned window helper exceeded 512 MiB")
                except psutil.NoSuchProcess:
                    pass
                time.sleep(0.1)
            out, err = child.communicate(timeout=3)
            if child.returncode:
                raise RuntimeError(err.decode("utf8", errors="replace")[-1200:])
            self.check(handle)
            return json.loads(out.decode("utf8").strip().splitlines()[-1])
        finally:
            if child.poll() is None:
                child.kill()
            child.communicate(timeout=5)

    def close(self, handle=None):
        """Close only this launch and descendants identified by PID + creation time."""
        import psutil

        forced = False
        try:
            self.check()
            if handle:
                self.post(handle, 0x10)
            try:
                self.popen.wait(timeout=4)
            except subprocess.TimeoutExpired:
                forced = True
        except (RuntimeError, MemoryError, OSError, psutil.NoSuchProcess):
            pass
        targets = [(self.pid, self.started), *self.children.items()]
        for pid, created in reversed(targets):
            try:
                process = psutil.Process(pid)
                if process.create_time() == created and process.is_running():
                    process.terminate()
                    try:
                        process.wait(timeout=3)
                    except psutil.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=3)
                    forced = True
            except psutil.NoSuchProcess:
                pass
        self.popen.wait(timeout=5)
        return forced


def legacy_copy_notice(texts, controls, project):
    if project is None or len(texts)!=1:return False
    pattern=r"当前的工程文件是利用较旧版本的 EasyBuilder 所设计, 因此存盘时将一并完成源文件的备份工作\. 备份文件的名称 :\s*([^\r\n]+)"
    match=re.fullmatch(pattern,texts[0])
    if not match:return False
    project=Path(project).resolve();backup=Path(match[1])
    if (not backup.is_absolute() or backup.parent.resolve()!=project.parent or
        not re.fullmatch(re.escape(project.stem)+r"_\d+(?:\.\d+){2,3}"+re.escape(project.suffix),backup.name,re.I)):
        return False
    buttons=[c for c in controls if c["className"]=="Button" and c["visible"]]
    return len(buttons)==1 and buttons[0]["enabled"] and buttons[0]["id"] in (1,2) and buttons[0]["title"]=="确定"


def dismiss_notices(owned, font_state):
    """Only recognized non-destructive notices belonging to this launch."""
    dismissed = []
    for window in windows(owned.pid):
        if not window["visible"] or window["className"] != "#32770":
            continue
        controls = windows(owned.pid, window["handle"])
        title = window["title"]
        kind, button = None, None
        if title in ("Software Update", "Restore Project File", "软件更新", "恢复工程文件"):
            owned.post(window["handle"], 0x10)
            dismissed.append("declined_startup_notice")
            continue
        static = [c["title"] for c in controls if c["className"] == "Static" and c["visible"] and c["title"]]
        if title == "置换字体" and any("这些字体未被安装于此计算机" in s for s in static):
            kind, button = "declined_font_substitution", 2
            font_state["pending"] = True
        elif title == "EasyBuilder Pro" and font_state.get("pending") and static == ["是否要忽略未安装的字体 [Gulim] ?"]:
            kind, button = "preserved_original_font", 6
            font_state["pending"] = False
        elif title=="EasyBuilder Pro" and window["enabled"] and legacy_copy_notice(static,controls,font_state.get("copy")):
            kind, button = "acknowledged_legacy_backup_information_on_copy", next(c["id"] for c in controls if c["className"]=="Button" and c["visible"])
        if button is not None:
            found = [c for c in controls if c["id"] == button and c["className"] == "Button"
                     and c["visible"] and c["enabled"]]
            if len(found) != 1:
                raise RuntimeError("Recognized font notice has ambiguous controls")
            owned.post(found[0]["handle"], 0xF5)
            dismissed.append(kind)
    return dismissed


def wait_editor(owned, project, timeout=90):
    import win32gui

    until = time.monotonic() + timeout
    previous, stable = None, 0
    state, notices = {"copy":project}, []
    while time.monotonic() < until:
        owned.check()
        notices.extend(dismiss_notices(owned, state))
        candidates = [w["handle"] for w in windows(owned.pid)
                      if w["visible"] and w["className"] != "#32770"
                      and w["title"].startswith("EasyBuilder Pro")
                      and project.name.casefold() in w["title"].casefold()
                      and win32gui.IsWindowEnabled(w["handle"])]
        current = candidates[0] if len(candidates) == 1 else None
        stable = (stable + 1 if current == previous else 1) if current else 0
        previous = current
        if stable >= 2:
            return current, notices
        time.sleep(0.5)
    raise TimeoutError("Owned editor did not expose the requested project frame")


def compile_dialog(owned):
    for window in windows(owned.pid):
        if window["className"] != "#32770" or not window["visible"]:
            continue
        controls = {c["id"]: c for c in windows(owned.pid, window["handle"])
                    if c["id"] in (1, 1297, 1508)}
        if {1, 1297, 1508} <= set(controls):
            start, stop = controls[1297], controls[1508]
            idle = start["enabled"] and start["visible"] and not (stop["enabled"] and stop["visible"])
            return window["handle"], idle
    return None, False


def summary(texts):
    for text in reversed(texts):
        match = re.fullmatch(
            r"\s*(\d+)\s*(?:errors?|error\(s\)|(?:个|個)?\s*(?:错误|錯誤))\s*[,，]\s*"
            r"(\d+)\s*(?:warnings?|warning\(s\)|(?:个|個)?\s*警告)\s*[.。]?\s*", text, re.I)
        if match:
            return int(match[1]), int(match[2])
    return None, None


def succeeded(texts):
    return any(re.fullmatch(r"\s*(?:(?:编译|編譯)?成功|(?:(?:compilation|compile|build)\s+)?"
                            r"(?:succeeded|successful|success))\s*[.!。]?\s*", t, re.I) for t in texts)


def compile_owned(project, runtime, executable, folder):
    owned, main, dialog = None, None, None
    result = dict(errors=None, warnings=None, compileMessages=[], deviceActions=False)
    try:
        owned = OwnedProcess(executable, [project])
        result["process"] = dict(pid=owned.pid, started=owned.started)
        # Prevent a vendor single-instance handoff from ever attaching to a user's editor.
        if str(project).casefold() not in [str(a).casefold() for a in owned.proc.cmdline()[1:]]:
            raise RuntimeError("Owned editor command line does not contain the isolated project")
        main, result["notices"] = wait_editor(owned, project)
        owned.post(main, 0x111, 33365)
        attempts = 1
        until, retry = time.monotonic() + 180, time.monotonic() + 15
        previous, stable = -1, 0
        font_state = {"copy":project}
        while time.monotonic() < until:
            owned.check(main)
            result["notices"].extend(dismiss_notices(owned, font_state))
            dialog, idle = compile_dialog(owned)
            size = runtime.stat().st_size if runtime.is_file() else 0
            stable = stable + 1 if size > 0 and size == previous else 0
            previous = size
            if dialog and idle and (stable >= 2 or not size):
                status = owned.helper("compile_tab", dialog, 0, timeout=12)["texts"]
                errors, warnings = summary(status)
                result.update(errors=errors, warnings=warnings, compileMessages=status)
                if errors or (size and errors == 0 and succeeded(status)):
                    result["screenshot"] = str(folder / "compile.png")
                    owned.helper("capture", dialog, result["screenshot"], "window")
                    if warnings:
                        result["warningMessages"] = owned.helper("compile_tab", dialog, 1, timeout=12)["texts"]
                    result["ok"] = bool(size and errors == 0 and succeeded(status))
                    break
            if not dialog and not size and attempts == 1 and time.monotonic() >= retry:
                # Some editor builds show the canvas before the compile command is enabled.
                owned.post(main, 0x111, 33365)
                attempts += 1
                retry = time.monotonic() + 15
            elif not dialog and not size and attempts == 2 and time.monotonic() >= retry:
                # Targeted F5 fallback only. No global keystroke or foreground changes.
                owned.post(main, 0x100, 0x74, 1 | (0x3F << 16))
                owned.post(main, 0x101, 0x74, 1 | (0x3F << 16) | 0xC0000000)
                attempts += 1
            time.sleep(1)
        else:
            raise TimeoutError("Owned editor compilation did not return a conclusive status")
        result["commandAttempts"] = attempts
    except Exception as exc:
        result.update(ok=False, error=f"{type(exc).__name__}: {exc}")
        if owned is not None:
            try:
                handle = dialog or main
                if handle:
                    result["diagnosticScreenshot"] = str(folder / "compile-failure.png")
                    owned.helper("capture", handle, result["diagnosticScreenshot"], "window")
                result["ownedWindows"] = [dict(title=w["title"], className=w["className"])
                                          for w in windows(owned.pid) if w["visible"]]
            except Exception as capture_error:
                result["diagnosticError"] = str(capture_error)
    finally:
        if owned:
            try:
                if dialog:
                    owned.post(dialog, 0x10)
                result["forcedCleanup"] = owned.close(main)
            except Exception as exc:
                result.update(ok=False, cleanupError=str(exc))
    return result
