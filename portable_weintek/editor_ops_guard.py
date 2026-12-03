# Source: pcyamzguy12138/weintek-hmi-mcp
"""Safety boundary for extracted generic editor operations; one owned job at a time."""
import ctypes
from pathlib import Path
import subprocess as _process
import sys
import threading

_state = None
LOCK = threading.Lock()


def begin(executable, dest):
    global _state
    if _state is not None:raise RuntimeError("An owned editor job is already active")
    _state=dict(executable=Path(executable).resolve(),dest=Path(dest).resolve(),processes={},projects={})


def guard_handle(handle):
    import psutil
    import win32gui
    import win32process
    if _state is None or not handle or not win32gui.IsWindow(handle):
        raise ValueError("No active owned editor target")
    pid=win32process.GetWindowThreadProcessId(handle)[1]
    expected=_state["processes"].get(pid)
    if expected is None or psutil.Process(pid).create_time()!=expected:
        raise ValueError("Refusing an action on a window outside this new editor process")
    return pid,expected


def _command(command):
    if _state is None or not isinstance(command,(list,tuple)) or not command:
        raise ValueError("Only an argument-vector command in an owned job is supported")
    executable=Path(command[0]).resolve()
    root=executable==_state["executable"]
    if root:
        if len(command)!=2:raise ValueError("Editor launch must name only its independent project copy")
        project=Path(command[1]).resolve(strict=True)
        if project.suffix.lower() not in (".cmtp",".emtp") or not project.is_relative_to(_state["dest"]):
            raise ValueError("Editor input is not a copy in this job's new directory")
    elif executable!=Path(sys.executable).resolve():
        raise ValueError("Only official owned editor and bounded local Python helpers may be launched")
    else:
        if len(command)<4 or command[1]!="-c":
            raise ValueError("Expected the audited bounded dialog helper argument vector")
        pid,started=guard_handle(int(command[3]))
        prelude=("import sys,psutil,win32gui,win32process\n"
                 "_owned_h=int(sys.argv[1])\n"
                 f"if not win32gui.IsWindow(_owned_h) or win32process.GetWindowThreadProcessId(_owned_h)[1]!={pid}:raise RuntimeError('Helper window ownership changed')\n"
                 f"if psutil.Process({pid}).create_time()!={started!r}:raise RuntimeError('Helper process identity changed')\n")
        command=[*command[:2],prelude+command[2],*command[3:]]
    return command,root


def _popen(command,*args,**kwargs):
    import psutil
    if kwargs.get("shell"):raise ValueError("Shell launch is not permitted in owned editor jobs")
    command,root=_command(command)
    process=_process.Popen(command,*args,**kwargs)
    if root:
        _state["processes"][process.pid]=psutil.Process(process.pid).create_time()
        _state["projects"][process.pid]=Path(command[1]).resolve()
    return process


def _run(command,*args,**kwargs):
    if kwargs.get("shell"):raise ValueError("Shell launch is not permitted in owned editor jobs")
    command,root=_command(command)
    if root:raise ValueError("Editor roots must use the tracked Popen launch")
    return _process.run(command,*args,**kwargs)


def project_identity(handle,project):
    """Recheck the exact executable AND command-line copy before canvas writes."""
    import psutil
    import win32gui
    pid,started=guard_handle(handle)
    project=Path(project).resolve(strict=True);process=psutil.Process(pid)
    if (_state["projects"].get(pid)!=project or Path(process.exe()).resolve()!=_state["executable"]
            or not project.is_relative_to(_state["dest"])
            or not any(Path(arg).resolve()==project for arg in process.cmdline()[1:])
            or project.name.casefold() not in win32gui.GetWindowText(handle).casefold()):
        raise ValueError("Owned editor identity does not name this job's exact project copy")
    return pid,started


class Processes:
    def __getattr__(self,name):
        return {"Popen":_popen,"run":_run}.get(name,getattr(_process,name))
processes=Processes()


class Function:
    def __init__(self,name,function):object.__setattr__(self,"name",name);object.__setattr__(self,"function",function)
    def __setattr__(self,name,value):setattr(self.function,name,value)
    def __getattr__(self,name):return getattr(self.function,name)
    def __call__(self,*args):
        import win32gui
        if self.name in {"PostMessageW","PostMessageA","SendMessageTimeoutW","SendMessageTimeoutA",
                         "SendMessageW","SetWindowTextW","ShowWindow","SetFocus","SetForegroundWindow"}:
            guard_handle(int(args[0]))
        elif self.name in {"mouse_event","keybd_event","SendInput"}:
            guard_handle(win32gui.GetForegroundWindow())
            if self.name=="mouse_event":guard_handle(win32gui.WindowFromPoint(win32gui.GetCursorPos()))
        return self.function(*args)


class User32:
    def __init__(self):self.api=ctypes.WinDLL("user32",use_last_error=True);self.functions={}
    def __getattr__(self,name):
        if name not in self.functions:self.functions[name]=Function(name,getattr(self.api,name))
        return self.functions[name]
_api=None


def user32():
    global _api
    if _api is None:_api=User32()
    return _api


def capture(handle,path,timeout=15):
    if __package__:from . import vendor_worker
    else:import vendor_worker
    pid,started=guard_handle(handle)
    path=Path(path).resolve()
    if not path.is_relative_to(_state["dest"]):raise ValueError("Capture must remain in the job output")
    path.parent.mkdir(parents=True,exist_ok=True)
    done=_process.run([sys.executable,"-I",vendor_worker.__file__,"capture",str(handle),str(pid),str(started),str(path),"window"],
                      stdout=_process.PIPE,stderr=_process.PIPE,timeout=timeout,creationflags=_process.CREATE_NO_WINDOW)
    return str(path) if done.returncode==0 and path.is_file() else None


def end():
    global _state
    import psutil
    errors=[]
    if _state is not None:
        for pid,started in _state["processes"].items():
            try:
                process=psutil.Process(pid)
                if process.create_time()==started and process.is_running():
                    process.terminate()
                    try:process.wait(timeout=4)
                    except psutil.TimeoutExpired:process.kill();process.wait(timeout=3)
            except psutil.NoSuchProcess:pass
            except Exception as exc:errors.append(str(exc))
    _state=None
    return errors
