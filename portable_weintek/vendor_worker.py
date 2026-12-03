# Source: pcyamzguy12138/weintek-hmi-mcp
"""Bounded subprocess helpers for owned vendor windows. No workspace imports."""
import json
import sys
import time


def main():
    import ctypes
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except (AttributeError, OSError):
        ctypes.windll.user32.SetProcessDPIAware()
    import psutil
    import win32process

    mode, handle, pid, started = sys.argv[1:5]
    handle, pid, started = int(handle), int(pid), float(started)
    proc = psutil.Process(pid)
    if proc.create_time() != started or win32process.GetWindowThreadProcessId(handle)[1] != pid:
        raise RuntimeError("Window no longer belongs to the owned process")
    if mode == "compile_tab":
        from pywinauto import Desktop, uia_defines

        window = Desktop(backend="uia").window(handle=handle)
        tabs = window.descendants(control_type="TabItem")
        index = int(sys.argv[5])
        if not 0 <= index < len(tabs):
            raise RuntimeError("Compile result tab is not available")
        legacy = uia_defines.get_elem_interface(tabs[index].element_info.element, "LegacyIAccessible")
        legacy.DoDefaultAction()
        time.sleep(0.75)
        texts = [item.element_info.name.strip()
                 for item in window.descendants(control_type="ListItem")
                 if item.element_info.name.strip()]
        print(json.dumps(dict(texts=texts), ensure_ascii=True))
    elif mode == "capture":
        from PIL import ImageGrab
        import win32gui

        frame = ImageGrab.grab(window=handle).convert("RGB")
        metadata = dict(rawFrameSize=list(frame.size))
        if sys.argv[6] == "client":
            _, _, width, height = win32gui.GetClientRect(handle)
            x, y = win32gui.ClientToScreen(handle, (0, 0))
            if not 0 < width*height <= 16_000_000:
                raise RuntimeError("Owned client size is outside the capture limit")
            bounds = [win32gui.GetWindowRect(handle)]
            from ctypes import wintypes
            dwm = wintypes.RECT()
            try:
                if ctypes.windll.dwmapi.DwmGetWindowAttribute(
                        wintypes.HWND(handle), 9, ctypes.byref(dwm), ctypes.sizeof(dwm)) == 0:
                    bounds.append((dwm.left, dwm.top, dwm.right, dwm.bottom))
            except (AttributeError, OSError):
                pass
            matched = next((r for r in bounds if (r[2]-r[0], r[3]-r[1]) == frame.size), None)
            if matched is not None:
                left, top, _, _ = matched
                box = (x-left, y-top, x-left+width, y-top+height)
                if not (0 <= box[0] < box[2] <= frame.width and 0 <= box[1] < box[3] <= frame.height):
                    raise RuntimeError("Owned client is outside its captured window frame")
                frame = frame.crop(box)
                metadata["clientCrop"] = list(box)
            elif frame.size != (width, height):
                raise RuntimeError(f"Unmatched owned frame size {frame.size}; window bounds {bounds}")
            if frame.size != (width, height):
                raise RuntimeError(f"Owned client capture {frame.size} differs from {(width, height)}")
        frame.save(sys.argv[5])
        print(json.dumps(dict(width=frame.width, height=frame.height, **metadata)))
    else:
        raise ValueError("Unsupported helper operation")


if __name__ == "__main__":
    main()
