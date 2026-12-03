# Source: pcyamzguy12138/weintek-hmi-mcp
"""Read-only filesystem, raw-byte and text-candidate audit primitives."""
from collections import Counter
import hashlib
import math
import os
from pathlib import Path
import re
import stat

MAX_FILE = 256 * 1024**2
MAX_TEXT_FILE = 20 * 1024**2
MAX_FILES = 10000
SIGNATURES = {
    "zip_local_file": b"PK\x03\x04", "zip_end_of_directory": b"PK\x05\x06",
    "gzip": b"\x1f\x8b\x08", "png": b"\x89PNG\r\n\x1a\n", "jpeg": b"\xff\xd8\xff",
    "sqlite3": b"SQLite format 3\0", "ole_compound_file": b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1",
    "7zip": b"7z\xbc\xaf\x27\x1c", "rar": b"Rar!\x1a\x07", "zstandard": b"\x28\xb5\x2f\xfd",
}
ASCII = re.compile(rb"[\x20-\x7e]{4,}")
UTF16 = re.compile(rb"(?:[\x20-\x7e]\x00){4,}")
CJK = re.compile(rb"(?:(?:[\xe4-\xe9][\x80-\xbf]{2})|[\x20-\x7e]){6,}")
VERSION = re.compile(r"\d+\.\d+\.\d+(?:\.\d+)?")


def regular(path):
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or path.is_symlink()
            or getattr(info, "st_file_attributes", 0) & 0x400):
        raise ValueError("expected a regular non-link input file")
    return info


def sha(path):
    regular(path)
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while part := stream.read(1024**2):
            digest.update(part)
    return digest.hexdigest()


def read_bytes(path, maximum=MAX_FILE):
    if regular(path).st_size > maximum:
        raise ValueError(f"input exceeds {maximum} byte audit limit")
    with path.open("rb") as stream:
        data = stream.read(maximum + 1)
    if len(data) > maximum:
        raise ValueError("input grew beyond audit limit")
    return data


def inventory_files(path):
    """Do not traverse links, reparse points or paths outside the chosen root."""
    if path.is_file():
        regular(path)
        return [path], []
    if not path.is_dir():
        raise ValueError("path must be a regular file or directory")
    files, issues = [], []
    def onerror(error):
        issues.append(dict(path=str(error.filename), reason=str(error)))
    for directory, dirs, names in os.walk(path, followlinks=False, onerror=onerror):
        parent = Path(directory)
        safe = []
        for name in sorted(dirs):
            p = parent / name
            try:
                if (p.is_symlink() or getattr(p.lstat(), "st_file_attributes", 0) & 0x400
                        or not p.resolve().is_relative_to(path)):
                    issues.append(dict(path=str(p.relative_to(path)), reason="directory link/reparse point skipped"))
                else:
                    safe.append(name)
            except OSError as exc:
                issues.append(dict(path=str(p), reason=str(exc)))
        dirs[:] = safe
        for name in sorted(names):
            p = parent / name
            try:
                regular(p)
                if not p.resolve().is_relative_to(path):
                    raise ValueError("file resolves outside selected root")
            except (OSError, ValueError) as exc:
                issues.append(dict(path=str(p), reason=str(exc)))
                continue
            if len(files) >= MAX_FILES:
                raise ValueError("tree exceeds 10000 files; select a narrower directory")
            files.append(p)
    return sorted(files), issues


def relative(file, root):
    return str(file.relative_to(root)) if root.is_dir() else file.name


def envelope(data):
    result = dict(valid=False, marker_valid=data[4:7] == b"\xff\xfe\xff", version=None,
                  format_code=int.from_bytes(data[:4], "little") if len(data) >= 4 else None,
                  errors=[], warnings=[], validation_scope="outer-marker-and-lengths-only-not-official-acceptance")
    if not result["marker_valid"] or len(data) < 8:
        result["errors"].append("unrecognized_outer_header")
        return result
    end = 8 + data[7] * 2
    if end + 4 > len(data):
        result["errors"].append("truncated_version_or_format_code")
        return result
    try:
        result["version"] = data[8:end].decode("utf-16le")
    except UnicodeError:
        result["errors"].append("invalid_utf16le_version")
        return result
    repeated = int.from_bytes(data[end:end + 4], "little")
    result.update(version_character_count=data[7], repeated_format_code=repeated,
                  format_code_repeated=repeated == result["format_code"])
    if repeated != result["format_code"]:
        result["warnings"].append("format_code_fields_differ_semantics_not_assumed")
    offset = end + 4
    if result["format_code"] >= 240:
        result["family"] = "modern_length_prefixed_body"
        if offset + 4 > len(data):
            result["errors"].append("missing_body_length")
            return result
        declared = int.from_bytes(data[offset:offset + 4], "little")
        offset += 4
        length = len(data) - offset
        result.update(declared_body_length=declared, body_length_matches=declared == length,
                      aes_block_aligned=length > 0 and length % 16 == 0)
        if declared != length:
            result["errors"].append("body_length_mismatch")
        if length <= 0 or length % 16:
            result["errors"].append("body_not_block_aligned")
    else:
        result.update(family="legacy_outer_header", body_length_matches=True, aes_block_aligned=False)
    result.update(body_offset=offset, body_length=len(data) - offset, valid=not result["errors"])
    return result


def version(data):
    value = envelope(data).get("version")
    if value:
        return value
    for encoding in ("utf-16le", "utf-8", "ascii"):
        match = VERSION.search(data[:2048].decode(encoding, errors="ignore"))
        if match:
            return match[0]
    return None


def kind(path, head):
    ext = path.suffix.lower()
    if ext in (".cmtp", ".cxob", ".emtp", ".exob"):
        return "easybuilder-" + ext[1:] + ("-source" if ext == ".cmtp" else "-compiled" if ext == ".cxob" else "")
    if ext in (".csv", ".tsv", ".xls", ".xlsx", ".docx"):
        return ext[1:]
    if head.startswith(b"\x1f\x8b"):
        return "gzip"
    return "file"


def scan(path, limit):
    paths, issues = inventory_files(path)
    rows, first, kinds = [], {}, Counter()
    total_size = 0
    for file in paths:
        try:
            info = regular(file)
            with file.open("rb") as stream:
                head = stream.read(2048)
            row = dict(path=relative(file, path), absolute_path=str(file), size=info.st_size,
                       suffix=file.suffix.lower(), kind=kind(file, head))
            kinds[row["kind"]] += 1
            total_size += info.st_size
            if info.st_size <= MAX_FILE:
                row["sha256"] = sha(file)
            else:
                row.update(sha256=None, hash_status="skipped_size_limit")
                issues.append(dict(path=row["path"], reason="hash skipped: file exceeds audit size limit"))
            if file.suffix.lower() in (".cmtp", ".emtp"):
                row["detected_version"] = version(head)
            if file.suffix.lower() in (".cmtp", ".cxob"):
                first.setdefault(file.suffix.lower(), row)
            if len(rows) < limit:
                rows.append(row)
        except (OSError, ValueError) as exc:
            issues.append(dict(path=str(file), reason=str(exc)))
    return dict(ok=not issues, status="partial" if issues else "complete", files=rows,
                file_count=len(paths), files_returned=len(rows), truncated=len(paths) > len(rows),
                total_bytes=total_size, kinds=dict(kinds), primary_cmtp=first.get(".cmtp"),
                primary_cxob=first.get(".cxob"), issues=issues,
                editor_discovery="not_performed_no_installation_or_registry_access")


def entropy(data):
    size = len(data)
    return -sum((n / size) * math.log2(n / size) for n in Counter(data).values()) if size else 0.0


def string_candidates(data, limit, binary=False):
    patterns = ((ASCII, "ascii"), (UTF16, "utf-16le")) if binary else ((ASCII, "ascii"), (CJK, "utf-8"))
    found, seen, capped = [], set(), False
    for pattern, encoding in patterns:
        for match in pattern.finditer(data):
            try:
                value = re.sub(r"\s+", " ", match[0].decode(encoding)).strip()
            except UnicodeError:
                continue
            if encoding == "utf-8" and value.isascii():
                continue
            if len(value) < (2 if encoding == "utf-8" else 4) or (not binary and (encoding, value) in seen):
                continue
            seen.add((encoding, value))
            found.append(dict(offset=match.start(), encoding=encoding, byte_length=len(match[0]),
                              text=value[:4096], text_truncated=len(value) > 4096))
            if len(found) >= 50000:
                capped = True
                break
        if capped:
            break
    found.sort(key=lambda v: (v["offset"], v["encoding"]))
    return found[:limit], len(found), capped


def binary(path, limit):
    data = read_bytes(path)
    digest = hashlib.sha256(data).hexdigest()
    signatures = {}
    for name, token in SIGNATURES.items():
        offsets, count, pos = [], 0, 0
        while (at := data.find(token, pos)) >= 0:
            if len(offsets) < limit:
                offsets.append(at)
            count += 1
            pos = at + 1
        signatures[name] = dict(count=count, offsets=offsets, offsets_truncated=count > len(offsets))
    blocks, count, high = [], 0, 0
    for at in range(0, len(data), 65536):
        part = data[at:at + 65536]
        value = entropy(part)
        count += 1
        high += value >= 7.5
        if len(blocks) < limit:
            blocks.append(dict(offset=at, length=len(part), entropy=round(value, 6), zero_fraction=round(part.count(0) / len(part), 6)))
    strings, string_count, cap = string_candidates(data, limit, True)
    unchanged = sha(path) == digest
    return dict(ok=unchanged, status="complete" if unchanged else "source_changed", size=len(data), sha256=digest,
                source_unchanged=unchanged, project_version=version(data), envelope=envelope(data),
                header=dict(first_u32_le=int.from_bytes(data[:4], "little") if len(data) >= 4 else None,
                            first_128_hex=data[:128].hex(" ")),
                container_detection=dict(top_level_known_container=next((k for k, v in SIGNATURES.items() if data.startswith(v)), None), signatures=signatures),
                entropy=dict(whole_file=round(entropy(data), 6), block_size=65536, block_count=count,
                             high_entropy_block_count=high, blocks=blocks, blocks_truncated=count > len(blocks)),
                readable_strings=dict(items=strings, candidate_count=string_count, count_lower_bound=cap,
                                      truncated=cap or string_count > len(strings), confidence="outer-byte-candidates-only"),
                decoded_payload=dict(status="not_performed", reason="outer-file audit only; no decryption dependency or edit code"),
                direct_edit_ready=False)


def _excerpt(data, start, end):
    left = max(0, min(len(data), start) - 16)
    right = min(len(data), max(left, end) + 16)
    shown = data[left:min(right, left + 256)]
    return dict(offset=left, length=len(shown), hex=shown.hex(" "), excerpt_truncated=right - left > len(shown))


def diff(path, other, limit):
    before, after = read_bytes(path), read_bytes(other)
    common = min(len(before), len(after))
    prefix = 0
    while prefix < common and before[prefix] == after[prefix]:
        prefix += 1
    suffix = 0
    while suffix < common - prefix and before[-suffix - 1] == after[-suffix - 1]:
        suffix += 1
    rows, region_count, changed, start, last, region_changed = [], 0, 0, None, None, 0
    def emit(a, z, count):
        nonlocal region_count
        region_count += 1
        if len(rows) < limit:
            rows.append(dict(start=a, end_exclusive=z, span_length=z - a, changed_byte_count=count,
                             before=_excerpt(before, a, min(z, len(before))), after=_excerpt(after, a, min(z, len(after)))))
    for index in range(prefix, common - suffix if len(before) == len(after) else common):
        if before[index] == after[index]:
            continue
        changed += 1
        if start is None:
            start = last = index;region_changed = 1
        elif index - last - 1 <= 8:
            last = index;region_changed += 1
        else:
            emit(start, last + 1, region_changed)
            start = last = index;region_changed = 1
    if start is not None:
        emit(start, last + 1, region_changed)
    tail = abs(len(before) - len(after))
    if tail:
        emit(common, max(len(before), len(after)), tail)
    a_hash, b_hash = hashlib.sha256(before).hexdigest(), hashlib.sha256(after).hexdigest()
    unchanged = sha(path) == a_hash and sha(other) == b_hash
    return dict(ok=unchanged, status="complete" if unchanged else "source_changed", source_unchanged=unchanged,
                before=dict(path=str(path), size=len(before), sha256=a_hash, project_version=version(before)),
                after=dict(path=str(other), size=len(after), sha256=b_hash, project_version=version(after)),
                difference=dict(identical=before == after, size_delta=len(after) - len(before), common_prefix_length=prefix,
                                common_suffix_length=suffix, same_offset_changed_byte_count=changed,
                                total_changed_byte_count_with_size_delta=changed + tail,
                                changed_fraction_of_larger_file=round((changed + tail) / max(len(before), len(after)), 9) if before or after else 0.0,
                                merge_gap=8, context_bytes=16, region_count=region_count, regions_returned=len(rows),
                                regions_truncated=region_count > len(rows), regions=rows),
                interpretation="same-offset raw bytes, not semantic/decrypted or insertion-aligned differences")


def tree(path, limit):
    paths, issues = inventory_files(path)
    rows, total, files_read, incomplete = [], 0, 0, False
    for file in paths:
        try:
            if regular(file).st_size > MAX_TEXT_FILE:
                issues.append(dict(path=relative(file, path), reason="text extraction skipped above 20 MiB"))
                continue
            data = read_bytes(file, MAX_TEXT_FILE)
            values, count, cap = string_candidates(data, max(0, limit - len(rows)))
            total += count
            incomplete |= cap
            files_read += 1
            rows.extend(dict(source=relative(file, path), **v) for v in values)
        except (OSError, ValueError) as exc:
            issues.append(dict(path=str(file), reason=str(exc)))
    return dict(ok=not issues and not incomplete, status="partial" if issues or incomplete else "complete",
                items=rows, files_examined=files_read, files_found=len(paths), candidate_count=total,
                count_lower_bound=incomplete, truncated=incomplete or total > len(rows), issues=issues,
                confidence="raw-ascii-and-utf8-cjk-candidates-not-verified-visible-labels")
