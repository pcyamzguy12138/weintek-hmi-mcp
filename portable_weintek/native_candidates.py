# Source: pcyamzguy12138/weintek-hmi-mcp
"""Recognize candidate GUI-record layouts without writing unknown source data."""
from __future__ import annotations
import hashlib
import re
import struct
import zlib

CMTP_MARKER = b"\xff\xfe\xff"

NAVIGATION_TARGET_PREFIX = b"\xff\xfe\xff\x00\x06\x0d"

KNOWN_SIGNATURES = {
    "zip_local_file": b"PK\x03\x04",
    "zip_end_of_directory": b"PK\x05\x06",
    "gzip": b"\x1f\x8b\x08",
    "png": b"\x89PNG\r\n\x1a\n",
    "jpeg": b"\xff\xd8\xff",
    "sqlite3": b"SQLite format 3\x00",
    "ole_compound_file": b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1",
    "7zip": b"7z\xbc\xaf\x27\x1c",
    "rar": b"Rar!\x1a\x07",
    "zstandard": b"\x28\xb5\x2f\xfd",
}

ASCII_RE = re.compile(rb"[\x20-\x7e]{4,}")

DYNAMIC_IMAGE_ADDRESS_RE = re.compile(
    r"^(?:[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*(?:\[\d+\])?)+|"
    r"(?:(?:LB|LW|RW|RW_A|EM|HDW|HLW|PLW|PLB)(?:_Bit)?-?\d+|[46]x-\d+#\d+))$",
    flags=re.IGNORECASE,
)

def _structured_string_records(data: bytes, min_characters: int = 0) -> list[dict]:
    records: list[dict] = []
    cursor = 0
    while True:
        marker_offset = data.find(CMTP_MARKER, cursor)
        if marker_offset < 0 or marker_offset + 4 > len(data):
            break
        short_length = data[marker_offset + 3]
        if short_length == 0xFF:
            if marker_offset + 6 > len(data):
                break
            character_count = int.from_bytes(data[marker_offset + 4 : marker_offset + 6], "little")
            text_offset = marker_offset + 6
            prefix_length = 6
            length_encoding = "u16le"
        else:
            character_count = short_length
            text_offset = marker_offset + 4
            prefix_length = 4
            length_encoding = "u8"
        text_end = text_offset + character_count * 2
        if character_count >= min_characters and text_end <= len(data):
            try:
                text = data[text_offset:text_end].decode("utf-16le")
            except UnicodeDecodeError:
                text = ""
            if (character_count == 0 or text) and all(character.isprintable() or character in "\r\n\t" for character in text):
                records.append({"record_offset": marker_offset, "offset": text_offset, "end_exclusive": text_end, "record_end_exclusive": text_end, "prefix_length": prefix_length, "length_encoding": length_encoding, "character_count": character_count, "byte_length": character_count * 2, "text": text})
        cursor = marker_offset + 3
    return records

def _encode_structured_string(text: str) -> bytes:
    encoded = text.encode("utf-16le")
    character_count = len(encoded) // 2
    if character_count > 65535:
        raise ValueError("CMTP structured strings cannot exceed 65535 UTF-16 code units")
    if character_count < 0xFF:
        return CMTP_MARKER + bytes([character_count]) + encoded
    return CMTP_MARKER + b"\xff" + character_count.to_bytes(2, "little") + encoded

def _payload_strings(data: bytes, limit: int, min_characters: int = 4) -> tuple[list[dict], int]:
    """Extract ASCII runs and CMTP's marker/length-prefixed UTF-16LE fields."""
    records: list[dict] = []
    seen: set[tuple[int, str, str]] = set()
    for match in ASCII_RE.finditer(data):
        text = match.group().decode("ascii")
        seen.add((match.start(), "ascii", text))
        records.append({"record_offset": None, "offset": match.start(), "encoding": "ascii", "length_encoding": None, "character_count": len(text), "byte_length": len(match.group()), "text": text})
    for field in _structured_string_records(data, min_characters):
        text = field["text"]
        if not text or not any(character.isalnum() for character in text):
            continue
        key = (field["offset"], "cmtp-utf-16le", text)
        if key not in seen:
            seen.add(key)
            records.append({"record_offset": field["record_offset"], "offset": field["offset"], "encoding": "cmtp-utf-16le", "length_encoding": field["length_encoding"], "character_count": field["character_count"], "byte_length": field["byte_length"], "text": text})
    records.sort(key=lambda item: (item["offset"], item["encoding"]))
    return records[:limit], len(records)

def _parse_png(data: bytes, offset: int) -> dict | None:
    if data[offset : offset + 8] != KNOWN_SIGNATURES["png"]:
        return None
    cursor = offset + 8
    width = height = None
    crc_valid = True
    chunk_count = 0
    while cursor + 12 <= len(data):
        length = int.from_bytes(data[cursor : cursor + 4], "big")
        if length > 256 * 1024 * 1024 or cursor + 12 + length > len(data):
            return None
        kind = data[cursor + 4 : cursor + 8]
        chunk = data[cursor + 8 : cursor + 8 + length]
        stored_crc = int.from_bytes(data[cursor + 8 + length : cursor + 12 + length], "big")
        crc_valid = crc_valid and (zlib.crc32(kind + chunk) & 0xFFFFFFFF) == stored_crc
        chunk_count += 1
        if kind == b"IHDR" and length >= 8:
            width = int.from_bytes(chunk[:4], "big")
            height = int.from_bytes(chunk[4:8], "big")
        cursor += 12 + length
        if kind == b"IEND":
            blob = data[offset:cursor]
            return {"type": "png", "offset": offset, "length": len(blob), "width": width, "height": height, "chunk_count": chunk_count, "crc_valid": crc_valid, "sha256": hashlib.sha256(blob).hexdigest(), "data": blob}
    return None

def _jpeg_dimensions(blob: bytes) -> tuple[int | None, int | None]:
    cursor = 2
    while cursor + 4 <= len(blob):
        if blob[cursor] != 0xFF:
            cursor += 1
            continue
        marker = blob[cursor + 1]
        cursor += 2
        if marker in {0xD8, 0xD9} or 0xD0 <= marker <= 0xD7:
            continue
        length = int.from_bytes(blob[cursor : cursor + 2], "big")
        if length < 2 or cursor + length > len(blob):
            break
        if marker in {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF} and length >= 7:
            return int.from_bytes(blob[cursor + 5 : cursor + 7], "big"), int.from_bytes(blob[cursor + 3 : cursor + 5], "big")
        cursor += length
    return None, None

def _extract_assets(data: bytes, limit: int) -> tuple[list[dict], dict]:
    assets: list[dict] = []
    invalid_png = 0
    start = 0
    while len(assets) < limit:
        offset = data.find(KNOWN_SIGNATURES["png"], start)
        if offset < 0:
            break
        parsed = _parse_png(data, offset)
        if parsed:
            assets.append(parsed)
        else:
            invalid_png += 1
        start = offset + 1
    png_spans = [(item["offset"], item["offset"] + item["length"]) for item in assets]
    invalid_jpeg = 0
    start = 0
    while len(assets) < limit:
        offset = data.find(KNOWN_SIGNATURES["jpeg"], start)
        if offset < 0:
            break
        start = offset + 1
        if any(left <= offset < right for left, right in png_spans):
            continue
        end = data.find(b"\xff\xd9", offset + 3)
        if end < 0:
            invalid_jpeg += 1
            continue
        blob = data[offset : end + 2]
        width, height = _jpeg_dimensions(blob)
        assets.append({"type": "jpeg", "offset": offset, "length": len(blob), "width": width, "height": height, "sha256": hashlib.sha256(blob).hexdigest(), "data": blob})
    assets.sort(key=lambda item: item["offset"])
    return assets, {"invalid_png_candidates": invalid_png, "invalid_jpeg_candidates": invalid_jpeg, "truncated": len(assets) >= limit}

_TEXT_ALIGNMENT_NAMES = {0: "left", 1: "center", 2: "right"}

def _read_i32(data: bytes, offset: int) -> int:
    return int.from_bytes(data[offset : offset + 4], "little", signed=True)

def _text_layout_candidate(payload: bytes, records: list[dict], record_index: int) -> dict:
    record = records[record_index]
    result = {
        "recognized": False,
        "text": record["text"],
        "structured_occurrence_index": None,
        "record_offset": record["record_offset"],
        "text_offset": record["offset"],
        "reason": None,
    }
    rect_offset = int(record["offset"]) - 67
    if rect_offset < 0 or record_index + 1 >= len(records):
        result["reason"] = "missing_preceding_rectangle_or_following_language_field"
        return result
    language = records[record_index + 1]
    if language["record_offset"] != record["record_end_exclusive"]:
        result["reason"] = "following_structured_field_is_not_adjacent"
        return result
    font_offset = int(language["record_end_exclusive"])
    alignment_offset = font_offset + 13
    if alignment_offset >= len(payload) or rect_offset + 16 > len(payload):
        result["reason"] = "truncated_text_layout_record"
        return result
    left = _read_i32(payload, rect_offset)
    top = _read_i32(payload, rect_offset + 4)
    right = _read_i32(payload, rect_offset + 8)
    bottom = _read_i32(payload, rect_offset + 12)
    duplicate_left = _read_i32(payload, font_offset + 1)
    duplicate_top = _read_i32(payload, font_offset + 5)
    font_size = payload[font_offset]
    alignment = payload[alignment_offset]
    result.update(
        {
            "language_text": language["text"],
            "left": left,
            "top": top,
            "right": right,
            "bottom": bottom,
            "width": right - left,
            "height": bottom - top,
            "font_size": font_size,
            "alignment": alignment,
            "alignment_name": _TEXT_ALIGNMENT_NAMES.get(alignment, "unknown"),
            "duplicate_left": duplicate_left,
            "duplicate_top": duplicate_top,
            "field_offsets": {
                "rectangle": rect_offset,
                "font_size": font_offset,
                "duplicate_left": font_offset + 1,
                "duplicate_top": font_offset + 5,
                "alignment": alignment_offset,
            },
        }
    )
    if left != duplicate_left or top != duplicate_top:
        result["reason"] = "rectangle_origin_does_not_match_duplicate_origin"
    elif not (-32768 <= left < right <= 32768 and -32768 <= top < bottom <= 32768):
        result["reason"] = "rectangle_is_not_plausible"
    elif not 1 <= font_size <= 255:
        result["reason"] = "font_size_is_not_plausible"
    elif alignment not in _TEXT_ALIGNMENT_NAMES:
        result["reason"] = "alignment_value_is_not_recognized"
    else:
        result["recognized"] = True
    return result

def _text_layout_candidates(payload: bytes, text: str) -> tuple[list[dict], list[dict]]:
    records = _structured_string_records(payload)
    matches = []
    occurrence_index = 0
    for record_index, record in enumerate(records):
        if record["text"] != text:
            continue
        candidate = _text_layout_candidate(payload, records, record_index)
        candidate["structured_occurrence_index"] = occurrence_index
        matches.append(candidate)
        occurrence_index += 1
    return records, matches

def _dynamic_image_palette_candidates(payload: bytes, address: str | None = None) -> list[dict]:
    records = _structured_string_records(payload)
    candidates = []
    for index, first in enumerate(records[:-1]):
        second = records[index + 1]
        if (
            (address is not None and first["text"] != address)
            or not DYNAMIC_IMAGE_ADDRESS_RE.fullmatch(first["text"])
            or second["text"] != first["text"]
            or second["record_offset"] != first["record_end_exclusive"]
        ):
            continue
        record_offset = second["record_end_exclusive"]
        if record_offset + 42 > len(payload) or payload[record_offset : record_offset + 6] != b"\xff\xfe\xff\x01\x30\x00":
            continue
        column = payload[record_offset + 40]
        row = payload[record_offset + 41]
        recognized = column <= 5 and row <= 1
        signature = payload[record_offset : record_offset + 40]
        candidates.append(
            {
                "recognized": recognized,
                "reason": None if recognized else "palette_row_or_column_out_of_range",
                "address": first["text"],
                "first_address_record_offset": first["record_offset"],
                "second_address_record_offset": second["record_offset"],
                "object_record_offset": record_offset,
                "palette_column_offset": record_offset + 40,
                "palette_row_offset": record_offset + 41,
                "palette_column": column,
                "palette_row": row,
                "palette_index": row * 6 + column if recognized else None,
                "signature_hex": signature.hex(),
            }
        )
    return candidates

def _navigation_target_candidates(payload: bytes) -> list[dict]:
    """Find function-key navigation records using the verified 6.10 signature."""
    candidates = []
    start = 0
    while True:
        record_offset = payload.find(NAVIGATION_TARGET_PREFIX, start)
        if record_offset < 0:
            break
        start = record_offset + 1
        if record_offset + 40 > len(payload):
            continue
        target_window_id = int.from_bytes(
            payload[record_offset + 6 : record_offset + 8], "little"
        )
        marker_valid = (
            payload[record_offset + 8 : record_offset + 12] == b"\x08\x00\x00\x00"
            and payload[record_offset + 16] == 0x21
        )
        recognized = marker_valid and 0 <= target_window_id <= 1999
        candidates.append(
            {
                "occurrence_index": len(candidates),
                "recognized": recognized,
                "reason": None if recognized else "marker_or_target_out_of_range",
                "record_offset": record_offset,
                "target_field_offset": record_offset + 6,
                "target_window_id": target_window_id,
                "signature_hex": payload[record_offset : record_offset + 40].hex(),
            }
        )
    return candidates
