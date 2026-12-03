# Source: pcyamzguy12138/weintek-hmi-mcp
"""Prepare or verify the publisher's source ZIP using an SSH-signed Git tag."""
import argparse
import hashlib
from pathlib import Path
import re
import subprocess
import tempfile
import tomllib


PROJECT = "weintek-hmi-mcp"
PUBLISHER = "pcyamzguy12138/weintek-hmi-mcp"


def git(*args):
    return subprocess.check_output(["git", *args])


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def manifest(tag, commit, digest):
    return (f"Publisher: {PUBLISHER}\nTag: {tag}\nCommit: {commit}\n"
            f"Source-ZIP-SHA256: {digest}\n")


def validate_tag(tag):
    if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag):
        raise ValueError("Expected a release tag such as v1.11.1")


def prepare(out):
    commit = git("rev-parse", "--verify", "HEAD^{commit}").decode().strip()
    version = tomllib.loads(git("show", f"{commit}:pyproject.toml").decode())["project"]["version"]
    tag = "v" + version
    validate_tag(tag)
    out.mkdir(parents=True, exist_ok=False)
    archive = out / f"{PROJECT}-{version}.zip"
    git("archive", "--format=zip", f"--prefix={PROJECT}/", "-o", str(archive.resolve()), commit)
    message = out / "release-message.txt"
    message.write_bytes(manifest(tag, commit, sha256(archive)).encode())
    print(f"UNSIGNED candidate from committed files only: {tag} {commit}\n{archive}\n{message}")


def verify(tag, archive, key):
    validate_tag(tag)
    ref = "refs/tags/" + tag
    # Pin the tag object once so that every check refers to the same object.
    oid = git("rev-parse", "--verify", ref + "^{tag}").decode().strip()
    raw = git("cat-file", "tag", oid)
    header, body = raw.split(b"\n\n", 1)
    commit = git("rev-parse", "--verify", oid + "^{commit}").decode().strip()
    fields = header.splitlines()
    if not {f"object {commit}".encode(), b"type commit", f"tag {tag}".encode()} <= set(fields):
        raise ValueError("Tag does not directly name the expected release commit")
    marker = b"-----BEGIN SSH SIGNATURE-----"
    if raw.count(marker) != 1 or body.split(marker)[0] != manifest(tag, commit, sha256(archive)).encode():
        raise ValueError("Release identity, tag, source ZIP digest or SSH signature block differs")
    # Only trust a single public key supplied independently by the verifier.
    pub = key.read_text("ascii").strip().splitlines()
    fields = pub[0].split() if len(pub) == 1 else []
    if len(fields) < 2 or fields[0] != "ssh-ed25519" or not re.fullmatch(r"[A-Za-z0-9+/]+=*", fields[1]):
        raise ValueError("Expected one trusted OpenSSH ssh-ed25519 public key (.pub)")
    with tempfile.TemporaryDirectory() as temp:
        allowed = Path(temp) / "allowed_signers"
        allowed.write_text(f'{PUBLISHER} namespaces="git" {fields[0]} {fields[1]}\n', encoding="ascii")
        git("-c", "gpg.format=ssh", "-c", "gpg.minTrustLevel=fully",
            "-c", f"gpg.ssh.allowedSignersFile={allowed.as_posix()}", "verify-tag", oid)
    print(f"VERIFIED {PUBLISHER} {tag} {commit}\n{archive}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    prep = actions.add_parser("prepare", help="archive committed HEAD; does not use a private key")
    prep.add_argument("out", type=Path, help="new directory, never overwritten")
    check = actions.add_parser("verify", help="check a tag in this Git repository and the supplied source ZIP")
    check.add_argument("tag")
    check.add_argument("archive", type=Path)
    check.add_argument("trusted_public_key", type=Path)
    args = parser.parse_args()
    try:
        if args.action == "prepare":
            prepare(args.out)
        else:
            verify(args.tag, args.archive, args.trusted_public_key)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"Release check failed: {exc}\n")
