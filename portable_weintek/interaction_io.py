# Source: pcyamzguy12138/weintek-hmi-mcp
"""Bounded local OCR and owned-window input, extracted from verified GUI routes."""
import json
from pathlib import Path
import re
import subprocess
import sys
import time


def configure_dpi():
    import ctypes
    try:ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except (AttributeError,OSError):ctypes.windll.user32.SetProcessDPIAware()


def read_image_text(image_path, timeout=45, numeric=False):
    code = '''import json,sys,socket
def denied(*args,**kwargs):raise RuntimeError("OCR network/download access is disabled")
socket.socket.connect=denied
socket.create_connection=denied
from rapidocr import RapidOCR
if len(sys.argv)>2 and sys.argv[2]=='numeric':
 from PIL import Image,ImageOps
 import numpy as np
 im=Image.open(sys.argv[1]).convert('RGB')
 mask=im.convert('L').point(lambda p:255 if p<160 else 0)
 bounds=mask.getbbox()
 if bounds:
  l,t,r,b=bounds;im=im.crop((max(0,l-3),max(0,t-3),min(im.width,r+3),min(im.height,b+3)))
 im=ImageOps.expand(im.resize((im.width*3,im.height*3)),border=12,fill='white')
 r=RapidOCR()(np.asarray(im),use_det=False,use_cls=False,use_rec=True)
else:r=RapidOCR()(sys.argv[1])
boxes=getattr(r,'boxes',None)
print(json.dumps(dict(texts=list(r.txts or ()),scores=[float(v) for v in (r.scores or ())],boxes=boxes.tolist() if boxes is not None else []),ensure_ascii=True))
'''
    try:
        done = subprocess.run([sys.executable, "-I", "-c", code, str(Path(image_path).resolve(strict=True)),"numeric" if numeric else "full"],
                              capture_output=True, timeout=timeout, creationflags=subprocess.CREATE_NO_WINDOW)
        if done.returncode:
            return dict(texts=[], scores=[], boxes=[], error=done.stderr.decode("utf8", errors="replace")[-1200:])
        return json.loads(done.stdout.decode("utf8").splitlines()[-1])
    except (OSError, subprocess.TimeoutExpired, ValueError, IndexError) as exc:
        return dict(texts=[], scores=[], boxes=[], error=str(exc))


def expect_text(image, expected):
    evidence = read_image_text(image)
    if evidence.get("error"):
        raise RuntimeError("Local OCR unavailable: " + evidence["error"])
    normalize = lambda value: re.sub(r"\s+", "", str(value)).casefold()
    found = [normalize(t) for t, score in zip(evidence["texts"], evidence["scores"]) if score >= .8]
    missing = [v for v in expected if not any(normalize(v) in item for item in found)]
    evidence.update(expected=list(expected), missing=missing)
    if missing:
        raise ValueError("Actual screenshot is missing expected text: " + repr(missing))
    return evidence


def foreground(owned,main):
    """Attach only our thread to the owned GUI thread, never to another app."""
    import ctypes
    import win32gui
    import win32process
    owned.check(main)
    # A vendor child can trigger a system topmost firewall notification. Do
    # not answer/dismiss it or alter any rule; raise only our own viewer.
    win32gui.SetWindowPos(main,-1,0,0,0,0,0x0001|0x0002|0x0010)
    if win32gui.GetForegroundWindow()==main:return
    user=ctypes.windll.user32
    current=ctypes.windll.kernel32.GetCurrentThreadId()
    target=win32process.GetWindowThreadProcessId(main)[0]
    attached=current!=target and bool(user.AttachThreadInput(current,target,True))
    try:
        win32gui.ShowWindow(main,9)
        win32gui.SetForegroundWindow(main)
    finally:
        if attached:user.AttachThreadInput(current,target,False)
    if win32gui.GetForegroundWindow()!=main:raise ValueError("Owned viewer could not obtain foreground input")


def pointer(owned, main, point):
    """One real Windows click, only after foreground AND hit-test ownership."""
    import win32gui
    import win32process
    from pywinauto import mouse

    owned.check(main)
    if "-fs" not in owned.proc.cmdline() or "-ns" in owned.proc.cmdline():
        raise ValueError("Pointer input requires this launch's private -fs viewer")
    _, _, width, height = win32gui.GetClientRect(main)
    x, y = point
    if not 0 <= x < width or not 0 <= y < height:
        raise ValueError("Pointer target is outside the owned client")
    foreground(owned,main)
    time.sleep(.15)
    screen = win32gui.ClientToScreen(main, (x, y))
    hit = win32gui.WindowFromPoint(screen)
    if (win32gui.GetForegroundWindow() != main or
            win32process.GetWindowThreadProcessId(hit)[1] != owned.pid or
            (hit != main and not win32gui.IsChild(main, hit))):
        raise ValueError("Pointer ownership check failed: "+repr(dict(main=main,pid=owned.pid,
            foreground=win32gui.GetForegroundWindow(),hit=hit,hitPid=win32process.GetWindowThreadProcessId(hit)[1],
            hitClass=win32gui.GetClassName(hit),client=[x,y],screen=screen,clientRect=win32gui.GetClientRect(main))))
    owned.check(main)
    mouse.click(button="left", coords=screen)
    return dict(method="owned_windows_pointer", pid=owned.pid, client=list(point),
                screen=list(screen), hitClass=win32gui.GetClassName(hit), attempts=1)


def posted_tap(owned,main,point):
    """Audited offline_test._tap_client route; actual owned Qt mouse events."""
    import win32gui
    owned.check(main)
    if "-fs" not in owned.proc.cmdline() or "-ns" in owned.proc.cmdline():
        raise ValueError("Posted mouse input requires this launch's private -fs viewer")
    x,y=point;_,_,w,h=win32gui.GetClientRect(main)
    if not 0<=x<w or not 0<=y<h:raise ValueError("Posted tap is outside the owned client")
    screen=win32gui.ClientToScreen(main,(x,y));candidates=[]
    def visit(handle,_):
        if win32gui.IsWindowVisible(handle) and win32gui.IsWindowEnabled(handle):
            l,t,r,b=win32gui.GetWindowRect(handle)
            if l<=screen[0]<r and t<=screen[1]<b:candidates.append(((r-l)*(b-t),handle))
    win32gui.EnumChildWindows(main,visit,None)
    target=min(candidates)[1] if candidates else main
    owned.check(target)
    tx,ty=win32gui.ScreenToClient(target,screen);param=(ty&0xffff)<<16|(tx&0xffff)
    for message,button in ((0x200,0),(0x201,1),(0x202,0)):
        owned.check(target);win32gui.PostMessage(target,message,button,param)
        if message==0x201:time.sleep(.05)
    return dict(method="owned_posted_qt_mouse",pid=owned.pid,client=[x,y],targetClient=[tx,ty],
                targetClass=win32gui.GetClassName(target),attempts=1)


def numeric_keys(owned, main, value, commit=True):
    """Original targeted WM_KEY route, with the actual GUI-thread focus guard."""
    import ctypes
    from ctypes import wintypes
    import win32gui
    import win32process

    owned.check(main)
    if not re.fullmatch(r"-?\d{1,12}(?:\.\d{1,6})?", value):
        raise ValueError("Only plain decimal numeric test values are accepted")
    class Info(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("flags", wintypes.DWORD)] + [
            (k, wintypes.HWND) for k in ("active", "focus", "capture", "menu", "move", "caret")
        ] + [("rect", wintypes.RECT)]
    api = ctypes.WinDLL("user32", use_last_error=True)
    tid = win32process.GetWindowThreadProcessId(main)[0]
    info = Info(); info.size = ctypes.sizeof(info)
    if not api.GetGUIThreadInfo(tid, ctypes.byref(info)) or not info.focus:
        raise ValueError("No actual keyboard focus in the owned viewer")
    focus = int(info.focus)
    if win32process.GetWindowThreadProcessId(focus)[1] != owned.pid:
        raise ValueError("Numeric focus belongs to another process")
    for char in value + ("\r" if commit else "\x1b"):
        owned.check(main)
        vk = {"-": 0xBD, ".": 0xBE, "\r": 13, "\x1b": 27}.get(char, ord(char))
        code = 1 | (int(api.MapVirtualKeyW(vk, 0)) << 16)
        win32gui.PostMessage(focus, 0x100, vk, code)
        win32gui.PostMessage(focus, 0x101, vk, code | 0xC0000000)
        time.sleep(.1)
    return dict(method="owned_focused_WM_KEY", focus=focus, committed=bool(commit), value=value)
