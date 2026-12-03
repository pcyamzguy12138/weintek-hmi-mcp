# Source: pcyamzguy12138/weintek-hmi-mcp
"""Offline public FLBX PNG gallery. Standard library only; no installed libraries bundled.

query(args): path required; query, limit(1..100), offset, width, height,
states(exact count), entry(exact name, SHA256:index ID, or single-file index),
state(zero-based), output_png(new file), runtime(optional CXOB) are optional.
Folders scan their immediate children; unsupported libraries yield explicit errors.
Duplicate names are legal: select entryId or a numeric entry index to disambiguate.
PNG previews are inline data URIs, not HTTP URLs. Dimensions are source pixels.
resolve(args) requires one selected artwork and returns ALL state PNGs plus hashes
for an external native adapter; it never claims to modify or bind a CMTP object.
"""
import argparse
import base64
import hashlib
from html import escape
import io
import json
from pathlib import Path
import struct
import tarfile
import zlib


LIB_LIMIT = 64 * 1024**2
TOTAL_LIMIT = 512 * 1024**2
RUNTIME_LIMIT = 256 * 1024**2
PREVIEW_LIMIT = 16 * 1024**2
PNG = b"\x89PNG\r\n\x1a\n"
ALLOWED = {"path", "query", "limit", "offset", "width", "height", "states",
           "entry", "state", "output_png", "runtime"}


def _sha(data):return hashlib.sha256(data).hexdigest()


def _read_file(path, limit):
    with path.open("rb") as f:data = f.read(limit+1)
    if len(data) > limit:raise ValueError(f"file exceeds {limit} byte limit")
    return data


def _png(data):
    """Validate complete framed PNG chunks and every CRC, not just a signature scan."""
    if not data.startswith(PNG):raise ValueError("resource is not PNG")
    p = len(PNG);size = None;idat = False;palette = False;chunks = 0;compressed = []
    while p < len(data):
        if p+12 > len(data):raise ValueError("truncated PNG chunk")
        n, = struct.unpack_from(">I", data, p);tag = data[p+4:p+8];end = p+12+n
        if end > len(data):raise ValueError("truncated PNG body")
        if zlib.crc32(data[p+4:p+8+n]) & 0xffffffff != struct.unpack_from(">I", data, p+8+n)[0]:
            raise ValueError("PNG CRC mismatch")
        if any(c not in b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz" for c in tag):
            raise ValueError("invalid PNG chunk type")
        if chunks == 0 and tag != b"IHDR":raise ValueError("PNG must start with IHDR")
        if tag == b"IHDR":
            if size is not None or n != 13:raise ValueError("invalid PNG IHDR")
            w,h,depth,color,compression,filtering,interlace = struct.unpack_from(">IIBBBBB", data, p+8)
            depths = {0:(1,2,4,8,16), 2:(8,16), 3:(1,2,4,8), 4:(8,16), 6:(8,16)}
            if (not 1 <= w <= 32768 or not 1 <= h <= 32768 or depth not in depths.get(color, ())
                    or compression or filtering or interlace not in (0,1)):
                raise ValueError("unsupported PNG header")
            size = (w,h)
        elif tag == b"PLTE":
            if idat or not n or n % 3 or n > 768:raise ValueError("invalid PNG palette")
            palette = True
        elif tag == b"IDAT":
            idat = True;compressed.append(data[p+8:p+8+n])
        elif tag == b"IEND":
            if n or not idat or end != len(data) or color == 3 and not palette:
                raise ValueError("invalid PNG end or palette")
            channels = {0:1, 2:3, 3:1, 4:2, 6:4}[color]
            passes = [(0,0,1,1)] if not interlace else [(0,0,8,8),(4,0,8,8),(0,4,4,8),
                                                       (2,0,4,4),(0,2,2,4),(1,0,2,2),(0,1,1,2)]
            rows = []
            for x,y,dx,dy in passes:
                pw = max(0, (w-x+dx-1)//dx);ph = max(0, (h-y+dy-1)//dy)
                if pw and ph:rows.append((ph, (pw*channels*depth+7)//8+1))
            expected = sum(hh*stride for hh,stride in rows)
            if expected > LIB_LIMIT:raise ValueError("PNG decoded scanlines exceed pixel budget")
            decoder = zlib.decompressobj()
            try:decoded = decoder.decompress(b"".join(compressed), expected+1)
            except zlib.error as exc:raise ValueError("invalid PNG deflate data") from exc
            if len(decoded) != expected or not decoder.eof or decoder.unused_data or decoder.unconsumed_tail:
                raise ValueError("PNG scanline length or deflate boundary mismatch")
            offset = 0
            for hh,stride in rows:
                if any(decoded[offset+i*stride] > 4 for i in range(hh)):raise ValueError("invalid PNG row filter")
                offset += hh*stride
            return dict(width=size[0], height=size[1], bitDepth=depth, colorType=color,
                        sha256=_sha(data), length=len(data))
        elif tag in (b"acTL", b"fcTL", b"fdAT"):
            raise ValueError("animated PNG resources are not supported")
        elif not tag[0] & 32:
            raise ValueError("unsupported critical PNG chunk")
        chunks += 1;p = end
    raise ValueError("PNG has no complete IEND")


def _parse(data):
    pos = 0;total = 0;entries = []
    def take(n):
        nonlocal pos
        if n < 0 or n > len(data)-pos:raise ValueError(f"truncated FLBX at byte {pos}")
        result = data[pos:pos+n];pos += n;return result
    def u(n):return int.from_bytes(take(n), "little")
    def string():
        n = u(2)
        if not 1 <= n <= 4096:raise ValueError("invalid FLBX string length")
        text = take(n).decode("utf8")
        if not text.isprintable():raise ValueError("nonprintable FLBX label")
        return text
    if (u(2), string(), u(2)) != (3, "flbx", 1):
        raise ValueError("unsupported FLBX version (requires v3 / format 1)")
    count = u(4)
    if not 1 <= count <= 16384:raise ValueError("invalid FLBX entry count")
    for index in range(count):
        if u(2) != 1:raise ValueError(f"unsupported entry version at record {index}")
        name = string();states = u(4)
        if not 1 <= states <= 4096:raise ValueError(f"invalid state count at record {index}")
        groups = []
        for state in range(states):
            n = u(2);total += n
            if not 1 <= n <= 256 or total > 131072:raise ValueError("invalid/excessive FLBX image count")
            images = []
            for image in range(n):
                if string() != "PNG" or u(2) != 2:
                    raise ValueError(f"unsupported image codec/version at {index}:{state}:{image}")
                metadata = take(10);length = u(4);offset = pos
                info = _png(take(length))
                images.append(dict(info, offset=offset, metadataHex=metadata.hex()))
            groups.append(images)
        sequence = [[im["sha256"] for im in group] for group in groups]
        entries.append(dict(entry=name, entryIndex=index, states=groups,
                            orderedImagesSha256=_sha(json.dumps(sequence, separators=(",", ":")).encode())))
    if pos != len(data):raise ValueError(f"unrecognized FLBX trailing bytes at {pos}")
    return entries


# Search hints translate visible vendor labels only; they do not infer actions,
# PLC meaning, state order, or native object bindings.
WORDS = {"button":"按钮", "switch":"开关", "round":"圆形", "square":"方形",
         "rectangle":"矩形", "metal":"金属", "illuminated":"照光", "darklight":"暗黑",
         "rocker":"摇头", "toggle":"翘板", "selector":"选择", "slide":"滑动",
         "slider":"滑动条", "keypad":"键盘", "key":"钥匙", "buzzer":"蜂鸣器",
         "green":"绿色", "red":"红色", "blue":"蓝色", "yellow":"黄色",
         "black":"黑色", "white":"白色", "gray":"灰色", "light":"浅色",
         "dark":"深色", "large":"大号", "small":"小号", "lamp":"指示灯"}


def _label(name):
    import re
    return " ".join(dict.fromkeys(WORDS[t] for t in re.split(r"[^a-z0-9]+", name.casefold()) if t in WORDS))


def _validate(args):
    if not isinstance(args, dict) or "path" not in args or set(args)-ALLOWED:
        raise ValueError("path is required; unknown query fields are not allowed")
    if not isinstance(args["path"], (str, Path)):raise ValueError("path must be a local file or folder")
    for key, default, lo, hi in (("limit",30,1,100), ("offset",0,0,10**9),
                                ("width",None,1,32768), ("height",None,1,32768),
                                ("states",None,1,4096), ("state",None,0,4095)):
        value = args.get(key, default)
        if value is None and key in ("width", "height", "states", "state"):continue
        if type(value) is not int or not lo <= value <= hi:raise ValueError("invalid " + key)
    if not isinstance(args.get("query", ""), str):raise ValueError("query must be text")
    entry = args.get("entry")
    if entry is not None and (type(entry) not in (str,int) or type(entry) is int and entry < 0):
        raise ValueError("entry must be an exact name, entryId, or nonnegative single-file index")
    if args.get("output_png") is not None and (entry is None or args.get("state") is None):
        raise ValueError("output_png requires an exact entry and explicit state")


def _libraries(path):
    root = Path(path).resolve(strict=True)
    if root.is_file():return root, [root], []
    if not root.is_dir():raise ValueError("path is not a file or directory")
    paths = [];skipped = []
    for p in sorted(root.iterdir(), key=lambda p:(p.name.casefold(),p.name)):
        if p.suffix.lower() in (".flbx", ".flb", ".plbx", ".plb"):paths.append(p)
        else:skipped.append(p.name)
    if len(paths) > 1024:raise ValueError("folder exceeds 1024 library limit")
    return root, paths, skipped


def _runtime(path):
    p = Path(path).resolve(strict=True);raw = _read_file(p, RUNTIME_LIMIT)
    if p.suffix.lower() != ".cxob":raise ValueError("runtime must be an actual CXOB archive")
    found = [];size = 0
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r|*") as archive:
        for i, member in enumerate(archive):
            size += max(0, member.size)
            if i >= 10000 or size > TOTAL_LIMIT:raise ValueError("runtime archive exceeds read budget")
            if member.name.removeprefix("./") not in ("mt8000/project", "project"):continue
            if not member.isfile() or not 0 < member.size <= RUNTIME_LIMIT:
                raise ValueError("invalid runtime project member")
            with archive.extractfile(member) as f:project = f.read(RUNTIME_LIMIT+1)
            if len(project) != member.size:raise ValueError("truncated runtime project")
            found.append(project)
    if len(found) != 1:raise ValueError("runtime must contain exactly one recognized project member")
    return dict(path=str(p), sha256=_sha(raw), projectSha256=_sha(found[0])), found[0]


def _collect(args):
    _validate(args);root, paths, skipped = _libraries(args["path"])
    if type(args.get("entry")) is int and not root.is_file():
        raise ValueError("numeric entry selection requires a single library file")
    groups = {};libraries = [];errors = [];bytes_read = 0;unique = set();entry_count = state_count = 0
    for p in paths:
        try:
            actual = p.resolve(strict=True)
            if root.is_dir() and actual.parent != root:raise ValueError("library link points outside requested folder")
            if not actual.is_file() or p.suffix.lower() != ".flbx":raise ValueError("unsupported library file (requires FLBX)")
            if bytes_read+p.stat().st_size > TOTAL_LIMIT:raise ValueError("folder exceeds total read budget")
            data = _read_file(actual, LIB_LIMIT);bytes_read += len(data);digest = _sha(data)
            parsed = _parse(data)
            libraries.append(dict(path=str(actual), library=p.name, sha256=digest, entries=len(parsed),
                                  status="supported", format="FLBX-v3/1-PNG"))
            for record in parsed:
                name = record["entry"];states = record["states"];entry_count += 1;state_count += len(states)
                unique.update(im["sha256"] for state in states for im in state)
                source = dict(library=p.name, path=str(actual), librarySha256=digest,
                              entryIndex=record["entryIndex"], entryId=f'{digest}:{record["entryIndex"]}')
                selected = args.get("entry")
                if selected is not None and selected not in (name, source["entryId"], record["entryIndex"]):continue
                sizes = sorted({(im["width"],im["height"]) for state in states for im in state})
                if args.get("states") is not None and len(states) != args["states"]:continue
                if any(args.get(k) is not None and dim != args[k] for w,h in sizes for k,dim in (("width",w),("height",h))):continue
                if args.get("state") is not None and args["state"] >= len(states):continue
                vocabulary = f'{name} {_label(name)} {p.name}'.casefold()
                if not all(word in vocabulary for word in args.get("query", "").casefold().split()):continue
                key = (name, record["orderedImagesSha256"])
                if key not in groups:
                    groups[key] = dict(entry=name, searchLabel=_label(name), stateCount=len(states),
                        imageSizes=[list(s) for s in sizes], orderedImagesSha256=record["orderedImagesSha256"],
                        sources=[], _states=states, _data=data)
                groups[key]["sources"].append(source)
        except (OSError, ValueError, UnicodeError, struct.error) as exc:
            errors.append(dict(path=str(p), library=p.name, status="unsupported_or_invalid", error=str(exc)))
    totals = dict(libraries=len(libraries), failedLibraries=len(errors), entryRecords=entry_count,
                  stateRecords=state_count, uniquePngImages=len(unique), distinctNamedArtworks=len(groups))
    return root, libraries, errors, skipped, totals, sorted(groups.values(), key=lambda g:(g["entry"],g["orderedImagesSha256"]))


def _image(info, data, budget, runtime=None):
    result = {k:v for k,v in info.items() if k not in ("offset", "metadataHex")}
    png = data[info["offset"]:info["offset"]+info["length"]]
    if runtime is not None:
        result["runtimeOccurrences"] = runtime.count(png)
        result["runtimeContainsPng"] = result["runtimeOccurrences"] > 0
    if len(png) <= budget[0]:
        result["dataUri"] = "data:image/png;base64," + base64.b64encode(png).decode("ascii")
        budget[0] -= len(png)
    else:
        result["dataUri"] = None;result["previewError"] = "inline preview byte budget exceeded; select a smaller page or export exact state"
    return result


def query(args):
    """Public JSON-friendly offline tool. Never imports other project modules."""
    root,libraries,errors,skipped,totals,groups = _collect(args)
    runtime = None;runtime_info = None;runtime_error = None
    if args.get("runtime") is not None:
        try:runtime_info,runtime = _runtime(args["runtime"])
        except (OSError, ValueError, tarfile.TarError, EOFError) as exc:runtime_error = str(exc)
    offset = args.get("offset",0);limit = args.get("limit",30);page = groups[offset:offset+limit]
    budget = [PREVIEW_LIMIT];items = []
    for group in page:
        row = {k:v for k,v in group.items() if not k.startswith("_")};details = []
        for index, images in enumerate(group["_states"]):
            if args.get("state") is not None and args["state"] != index:continue
            # State metadata stays complete; gallery mode inlines only the first state.
            inline = args.get("entry") is not None or index == 0
            frames = [_image(im, group["_data"], budget if inline else [0], runtime) for im in images]
            for frame in frames:
                if not inline:frame.pop("previewError",None)
            details.append(dict(state=index, images=frames, semanticLabel=None))
        row["states"] = details
        row["preview"] = details[0]["images"][0]
        if runtime is not None:row["allSelectedPngsInRuntime"] = all(im["runtimeContainsPng"] for st in details for im in st["images"])
        items.append(row)
    result = dict(ok=bool(libraries) and runtime_error is None, partial=bool(errors), path=str(root),
                  libraries=libraries, errors=errors, skipped=skipped, totals=totals,
                  totalMatches=len(groups), items=items,
                  nextOffset=offset+limit if offset+limit < len(groups) else None,
                  evidence="ordered_flbx_png_bytes", runtimeCompared=runtime is not None,
                  runtime=runtime_info, runtimeError=runtime_error, objectBindingVerified=False,
                  screenVerified=False, simulatorLaunched=False,
                  nativeHookup=dict(supported=False, reason="public factory picture-reference writer and readback profile are not yet qualified",
                                    adapterInput="resolve(args) -> weintek-art-selection/1"))
    if args.get("output_png") is not None:
        if len(groups) != 1:raise ValueError("export requires one unambiguous artwork; use entryId or a single-file entry index")
        group = groups[0];images = group["_states"][args["state"]]
        if len(images) != 1:raise ValueError("selected state has multiple images; exact single-PNG export is ambiguous")
        out = Path(args["output_png"]).resolve()
        if out.suffix.lower() != ".png":raise ValueError("output_png must be a new .png path")
        im = images[0];png = group["_data"][im["offset"]:im["offset"]+im["length"]]
        with out.open("xb") as f:f.write(png)
        result["outputPng"] = str(out);result["outputSha256"] = _sha(png)
    return result


def resolve(args):
    """Return a pinned, inline all-state selection for preview/native adapter input.

    An adapter must independently write AND read back a native object's image
    references before claiming binding. Merely appending PNG bytes is not enough.
    """
    if args.get("entry") is None:raise ValueError("resolve requires an explicit entry")
    if args.get("state") is not None or args.get("output_png") is not None:
        raise ValueError("resolve returns all states; use query for one-state export")
    result = query(dict(args, offset=0, limit=2))
    if result["totalMatches"] != 1:raise ValueError("resolve requires exactly one artwork; select an entryId")
    item = result["items"][0]
    if any(im["dataUri"] is None for state in item["states"] for im in state["images"]):
        raise ValueError("selection exceeds inline byte budget")
    return dict(schema="weintek-art-selection/1", **item, runtimeCompared=result["runtimeCompared"],
                runtime=result["runtime"], runtimeError=result["runtimeError"], libraryErrors=result["errors"],
                nativeHookup=result["nativeHookup"], objectBindingVerified=False, screenVerified=False)


def preview_html(selection):
    """Self-contained all-state preview of a resolve() result; no HTTP or scripts."""
    if selection.get("schema") != "weintek-art-selection/1":raise ValueError("requires a resolved art selection")
    parts = ['<!doctype html><html lang="en"><meta charset="utf-8">',
             '<meta name="viewport" content="width=device-width,initial-scale=1">',
             '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; img-src data:; style-src \'unsafe-inline\'">',
             '<title>Artwork States</title><style>body{font:15px/1.5 system-ui;margin:24px;color:#24312d}',
             'main{display:flex;flex-wrap:wrap;gap:20px}figure{margin:0;max-width:100%;overflow-wrap:anywhere}',
             'img{max-width:100%;height:auto;background:repeating-conic-gradient(#ddd 0% 25%,#fff 0% 50%) 0 0/16px 16px}',
             'code{overflow-wrap:anywhere}h1{font-size:24px}</style>',
             '<h1>'+escape(selection["entry"])+'</h1>',
             '<p>Source PNG states only. Native object binding and screen behavior are not verified.</p><main>']
    for state in selection["states"]:
        for i, image in enumerate(state["images"]):
            uri = image["dataUri"]
            if not isinstance(uri, str) or not uri.startswith("data:image/png;base64,"):
                raise ValueError("preview requires inline PNG data")
            try:png = base64.b64decode(uri.partition(",")[2], validate=True)
            except ValueError as exc:raise ValueError("invalid inline PNG encoding") from exc
            actual = _png(png)
            if any(actual[k] != image[k] for k in ("sha256", "width", "height")):
                raise ValueError("preview PNG does not match selection hashes or dimensions")
            parts.append(f'<figure><img alt="State {state["state"]}, image {i}" src="{escape(uri,quote=True)}">'
                         f'<figcaption>State {state["state"]} / Image {i} · {actual["width"]} × {actual["height"]}'
                         f'<br><code>{actual["sha256"]}</code></figcaption></figure>')
    return "".join(parts)+'</main></html>'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--args", required=True, help="JSON query object")
    parser.add_argument("--resolve", action="store_true")
    args = parser.parse_args()
    print(json.dumps((resolve if args.resolve else query)(json.loads(args.args)), ensure_ascii=False, indent=2))


if __name__ == "__main__":main()
