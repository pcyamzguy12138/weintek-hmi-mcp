# Source: pcyamzguy12138/weintek-hmi-mcp
"""Read installation registration, tool files and Windows version resources only."""
import os
from pathlib import Path

if __package__:
    from .visual_audits import _destination, _finish, _path
else:
    from visual_audits import _destination, _finish, _path


TOOLS = {
    "easybuilder_pro": "EasyBuilder Pro.exe", "offline_simulator": "cMTViewer.exe",
    "easy_simulator": "EasySimulator.exe", "address_viewer": "EasyAddressViewer.exe",
    "recipe_editor": "RecipeEditor.exe", "database_editor": "DatabaseEditor.exe",
    "diagnoser": "EasyDiagnoser.exe", "cmt_diagnoser": "cMTDiagnoser.exe",
    "download": "EasyDownload.exe", "watch": "EasyWatch.exe",
    "system_setting": "EasySystemSetting.exe", "administrator_tools": "Administrator Tools.exe",
    "converter": "EasyConverter.exe", "printer": "EasyPrinter.exe", "cmt_viewer": "cMTViewer.exe",
}


def _discover(explicit=None):
    if explicit is not None:
        executable = _path(explicit)
        if not executable.is_file() or executable.name.casefold() != "easybuilder pro.exe":
            raise ValueError("executable_path must name EasyBuilder Pro.exe")
        return executable, "explicit"
    roots = []
    if os.environ.get("EBPRO_HOME"):
        roots.append((Path(os.environ["EBPRO_HOME"]).expanduser(), "EBPRO_HOME"))
    if os.name == "nt":
        import winreg
        branch = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
        for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            for view in (winreg.KEY_WOW64_32KEY, winreg.KEY_WOW64_64KEY):
                try:
                    with winreg.OpenKey(hive, branch, 0, winreg.KEY_READ | view) as parent:
                        for i in range(winreg.QueryInfoKey(parent)[0]):
                            try:
                                with winreg.OpenKey(parent, winreg.EnumKey(parent, i)) as key:
                                    display = str(winreg.QueryValueEx(key, "DisplayName")[0]).casefold()
                                    if display.startswith(("easybuilder pro", "ebpro v")):
                                        roots.append((Path(winreg.QueryValueEx(key, "InstallLocation")[0]), "registry"))
                            except OSError:
                                continue
                except OSError:
                    pass
    for root, origin in roots:
        for home in (root, root / "EBpro", root / "EasyBuilder Pro"):
            executable = home / "EasyBuilder Pro.exe"
            if executable.is_file():
                return executable.resolve(), origin
    raise FileNotFoundError("Official installation not found; set EBPRO_HOME or supply executable_path")


def _version(path):
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes

    # Read the PE version resource. Never execute the tool being inspected.
    api = ctypes.WinDLL("version", winmode=0x00000800)
    api.GetFileVersionInfoSizeW.argtypes = (wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD))
    api.GetFileVersionInfoSizeW.restype = wintypes.DWORD
    api.GetFileVersionInfoW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p)
    api.GetFileVersionInfoW.restype = wintypes.BOOL
    api.VerQueryValueW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_void_p),
                                 ctypes.POINTER(wintypes.UINT))
    api.VerQueryValueW.restype = wintypes.BOOL
    size = api.GetFileVersionInfoSizeW(str(path), None)
    if not size:
        return None
    data = ctypes.create_string_buffer(size)
    if not api.GetFileVersionInfoW(str(path), 0, size, data):
        return None
    pointer, length = ctypes.c_void_p(), wintypes.UINT()
    if (api.VerQueryValueW(data, r"\VarFileInfo\Translation", ctypes.byref(pointer), ctypes.byref(length))
            and length.value >= 4):
        language, codepage = ctypes.cast(pointer, ctypes.POINTER(wintypes.WORD * 2)).contents
        query = f"\\StringFileInfo\\{language:04x}{codepage:04x}\\FileVersion"
        if api.VerQueryValueW(data, query, ctypes.byref(pointer), ctypes.byref(length)) and length.value:
            return ctypes.wstring_at(pointer).strip()
    if api.VerQueryValueW(data, "\\", ctypes.byref(pointer), ctypes.byref(length)) and length.value >= 52:
        values = ctypes.cast(pointer, ctypes.POINTER(wintypes.DWORD * 13)).contents
        if values[0] == 0xFEEF04BD:
            return ".".join(str(v) for v in (values[2] >> 16, values[2] & 65535,
                                              values[3] >> 16, values[3] & 65535))
    return None


def run(args):
    try:
        executable, origin = _discover(args.get("executable_path"))
    except FileNotFoundError as exc:
        return _finish(dict(ok=False, mode="installation", installationFound=False, error=str(exc)),
                       _destination(args.get("dest")))
    home = executable.parent
    tools = {}
    for key, name in TOOLS.items():
        candidate = home / name
        tools[key] = dict(available=candidate.is_file(), path=str(candidate),
                          version=_version(candidate) if candidate.is_file() else None)
    result = dict(ok=True, mode="installation", installationFound=True,
                  discovery=origin, executable=str(executable), installDir=str(home),
                  version=tools["easybuilder_pro"]["version"], tools=tools,
                  helpFiles=[dict(name=p.name, path=str(p), size=p.stat().st_size)
                             for p in sorted(home.glob("*.chm"), key=lambda p: p.name.lower())],
                  officialShortcuts=dict(compile="F5", offlineSimulation="Ctrl+T", onlineSimulation="Ctrl+I",
                                         download="F7", upload="F8", macroEditor="Ctrl+M",
                                         addressTagLibrary="Ctrl+H", findReplaceAddress="Ctrl+F"),
                  automation=dict(compileCommandId=33365, publicCommandLineCompile=False,
                                  inspectionOnly=True),
                  compileVerified=False, licenseVerified=False, offlineVerified=False)
    folder = _destination(args.get("dest"), (executable,), (home,))
    return _finish(result, folder)
