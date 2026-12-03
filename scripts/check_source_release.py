# Source: pcyamzguy12138/weintek-hmi-mcp
"""Exercise the release workflow only in a disposable repository with disposable keys."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

SCRIPT = str(Path(__file__).with_name("source_release.py").resolve())


def check():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        repo = root / "repo"
        repo.mkdir()
        env = {**os.environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull}

        def run(*args, success=True):
            proc = subprocess.run(args, cwd=repo, env=env, capture_output=True)
            if (proc.returncode == 0) != success:
                raise RuntimeError(proc.stderr.decode(errors="replace") or str(proc.args))
            return proc.stdout

        for name in ("test_key", "other_key"):
            run("ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(root / name))
        run("git", "init", "-q")
        (repo / "pyproject.toml").write_text('[project]\nversion="0.0.1"\n', encoding="ascii")
        run("git", "add", "pyproject.toml")
        for k, v in (("user.name", "Fixture"), ("user.email", "fixture@example.invalid"),
                     ("gpg.format", "ssh"), ("user.signingkey", str(root / "test_key"))):
            run("git", "config", k, v)
        run("git", "commit", "-qm", "fixture")
        out = root / "candidate"
        run(sys.executable, SCRIPT, "prepare", str(out))
        archive = out / "weintek-hmi-mcp-0.0.1.zip"
        run("git", "tag", "-s", "-F", str(out / "release-message.txt"), "v0.0.1", "HEAD")
        def verify(path, key, success, tag="v0.0.1"):
            run(sys.executable, SCRIPT, "verify", tag, str(path), str(root / (key + ".pub")), success=success)
        verify(archive, "test_key", True)
        verify(archive, "other_key", False)
        run("git", "tag", "v0.0.2", "HEAD")
        verify(archive, "test_key", False, "v0.0.2")
        archive.write_bytes(archive.read_bytes() + b"not original")
        verify(archive, "test_key", False)
    print("Source release: original verified; wrong key, unsigned tag and changed ZIP rejected.")


if __name__ == "__main__":
    check()
