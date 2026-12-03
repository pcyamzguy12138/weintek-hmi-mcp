# Source: pcyamzguy12138/weintek-hmi-mcp
"""Read-only HA04 CXOB text framing and verbatim JSON/CSV export.

Fields retain the established reader's offsets: length byte +19, text +26,
trailing NUL, width/height +9/+11, RGB +13, font +17/+18, flags +20/+21.
This is framing validation, not a decoder of unknown object types. It does
not infer window membership, runtime visibility, or editable source objects.
"""
import codecs
import csv
import tarfile

if __package__:
    from .visual_audits import _path, _sha, _destination, _finish
else:
    from visual_audits import _path, _sha, _destination, _finish


FIELDS = ("record_offset", "text_offset", "text", "text_byte_length", "width", "height", "color_hex",
          "color_bytes", "font_id", "font_size", "flag0", "flag1", "raw_header")


def read_project(runtime, requested=None):
    allowed = ("project", "mt8000/project")
    if requested is not None and requested not in allowed:
        raise ValueError("member must be project or mt8000/project")
    matches, data, total = [], None, 0
    with tarfile.open(runtime, "r:*") as arc:
        for index, member in enumerate(arc):
            total += member.size
            if index >= 20000 or total > 1536 * 1024**2:
                raise ValueError("Runtime archive exceeds read-only scan limits")
            name = member.name.removeprefix("./")
            if name not in allowed or requested is not None and name != requested:
                continue
            if not member.isfile() or not 0 < member.size <= 256 * 1024**2:
                raise ValueError("Runtime project member is not a bounded plain file")
            matches.append(name)
            if len(matches) > 1:
                raise ValueError("Runtime project member is not unique")
            with arc.extractfile(member) as stream:
                data = stream.read(member.size + 1)
                if len(data) != member.size:
                    raise ValueError("Runtime project member length differs")
    if len(matches) != 1:
        raise FileNotFoundError("Supported runtime project member not found")
    return matches[0], data


def parse_text_records(data, encoding="utf-8"):
    """Equivalent read-only fields and framing checks to the established parser."""
    records, start = [], 0
    while (header := data.find(b"HA\x04", start)) >= 0:
        start = header + 1
        if header + 26 > len(data):
            continue
        length = data[header + 19]
        offset = header + 26
        end = offset + length
        if length == 0 or end >= len(data) or data[end] != 0:
            continue
        try:
            text = data[offset:end].decode(encoding)
        except UnicodeDecodeError:
            continue
        if not text or any(ord(c) < 32 and c not in "\r\n\t" for c in text):
            continue
        records.append(dict(record_offset=header, text_offset=offset, text=text,
                            text_byte_length=length,
                            width=int.from_bytes(data[header+9:header+11], "little"),
                            height=int.from_bytes(data[header+11:header+13], "little"),
                            color_hex="#" + data[header+13:header+16].hex().upper(),
                            color_bytes=data[header+13:header+17].hex(" "),
                            font_id=data[header+17], font_size=data[header+18],
                            flag0=data[header+20], flag1=data[header+21],
                            raw_header=data[header:header+26].hex(" ")))
    return records


def run(args):
    runtime = _path(args["runtime"])
    if not runtime.is_file() or runtime.suffix.lower() != ".cxob":
        raise ValueError("runtime must be a CXOB file")
    terms = args.get("terms")
    if terms is not None and (not isinstance(terms, list) or not terms or
                              any(not isinstance(t, str) or not t for t in terms) or len(terms) > 256):
        raise ValueError("terms must be a nonempty list of at most 256 nonempty strings")
    match = args.get("match", "contains")
    if match not in ("contains", "exact"):
        raise ValueError("match must be contains or exact")
    encoding = args.get("encoding", "utf-8")
    if not isinstance(encoding, str):
        raise ValueError("encoding must name a Python text codec")
    codecs.lookup(encoding)
    digest = _sha(runtime)
    member, data = read_project(runtime, args.get("member"))
    records = parse_text_records(data, encoding)
    matches = []
    for record in records:
        found = [term for term in dict.fromkeys(terms or [])
                 if (record["text"] == term if match == "exact" else term in record["text"])]
        if found:
            matches.append(dict(**record, matchedTerms=found))
    unchanged = _sha(runtime) == digest
    if not unchanged:
        raise ValueError("CXOB input changed during the read-only audit")
    result = dict(ok=True, mode="runtime-texts", runtime=str(runtime), runtimeSha256=digest,
                  runtimeUnchanged=True, member=member, encoding=encoding, targetSize=len(data),
                  recordCount=len(records), records=records, framing="HA04 byte-length/NUL validated",
                  allRuntimeStringsCovered=False, terms=terms, match=match, matches=matches,
                  matchCount=len(matches), missingTerms=[t for t in dict.fromkeys(terms or [])
                                                       if not any(t in r["matchedTerms"] for r in matches)])
    folder = _destination(args.get("dest"), (runtime,))
    if folder is not None:
        path = folder / "records.csv"
        with path.open("x", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(records)
        result.update(csv=str(path), csvTextIsVerbatim=True)
    return _finish(result, folder)
