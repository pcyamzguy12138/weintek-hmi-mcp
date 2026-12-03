# Source: pcyamzguy12138/weintek-hmi-mcp
"""One predictable executable path per user; one freshly created offline session at a time."""
import os
from pathlib import Path
import shutil


class Workspace:
    def __init__(self):
        local = Path(os.environ["LOCALAPPDATA"]).resolve(strict=True)
        parent = local / "WeintekPublicMCP"
        parent.mkdir(exist_ok=True)
        if parent.resolve(strict=True) != parent:
            raise ValueError("Offline workspace parent must not be redirected")
        self.path = parent / "OfflineSession"
        self.name = str(self.path)
        try:
            self.path.mkdir()
        except FileExistsError as exc:
            raise ValueError(f"Offline session is active or left over; no files were reused: {self.path}") from exc
        self.identity = self.path.stat()

    def check(self):
        if self.path.resolve(strict=True) != self.path or not os.path.samestat(self.identity,self.path.stat()):
            raise ValueError("Offline session directory identity changed")

    def cleanup(self):
        self.check()
        shutil.rmtree(self.path)
