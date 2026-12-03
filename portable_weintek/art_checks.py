# Source: pcyamzguy12138/weintek-hmi-mcp
"""Pinned offline FLBX checks. Only sibling public art_library is reused.

run(args), SCHEMA: grid (#188), find (#191), coverage (#192), match (#193),
catalog (#186). No native binding, GUI, PLC or network actions. Only grid needs
Pillow; the other modes use the standard library. No actual libraries bundled.
"""
import argparse
import copy
import io
import json
from pathlib import Path
import re
import tarfile

if __package__:
    from . import art_library as art
else:
    import art_library as art


_TEXT = {"type":"string", "minLength":1}
_SHA = {"type":"string", "pattern":"^[0-9a-fA-F]{64}$"}
_ENTRY = {"oneOf":[_TEXT, {"type":"integer", "minimum":0}]}
_NAT = {"type":"integer", "minimum":0}
_PAGE = dict(offset=_NAT, limit={"type":"integer", "minimum":1, "maximum":100})
_RUNTIME = dict(runtime_path=_TEXT, expected_runtime_sha256=_SHA)
_MULTI = dict(_RUNTIME, libraries={"type":"array", "minItems":1, "maxItems":64,
    "items":{"type":"object", "required":["path","sha256"], "additionalProperties":False,
             "properties":{"path":_TEXT, "sha256":_SHA}}})


def _branch(mode, required, properties):
    return dict(type="object", additionalProperties=False, required=["mode",*required],
                properties=dict(mode={"const":mode}, **properties))


SCHEMA = {"$schema":"https://json-schema.org/draft/2020-12/schema", "type":"object", "oneOf":[
    _branch("grid", ["library_path","expected_sha256","entry","rows","columns","order","blank_state"],
        dict(library_path=_TEXT, expected_sha256=_SHA, entry=_ENTRY,
             rows={"type":"integer","minimum":1,"maximum":128},
             columns={"type":"integer","minimum":1,"maximum":128},
             order={"enum":["row_major","column_major"]}, blank_state=_NAT)),
    _branch("find", ["libraries",*_RUNTIME], dict(_MULTI, **_PAGE,
        query={"type":"string"}, state_count={"type":"integer","minimum":1,"maximum":4096},
        image_width={"type":"integer","minimum":1,"maximum":32768},
        image_height={"type":"integer","minimum":1,"maximum":32768}, embedded_only={"type":"boolean"})),
    _branch("coverage", ["libraries",*_RUNTIME], dict(_MULTI, **_PAGE, output_json=_TEXT)),
    _branch("match", ["library_path","entry","states","expected_library_sha256",*_RUNTIME],
        dict(_RUNTIME, library_path=_TEXT, expected_library_sha256=_SHA, entry=_ENTRY,
             states={"type":"array","minItems":1,"maxItems":32,"uniqueItems":True,"items":_NAT})),
    _branch("catalog", ["library_path"], dict(library_path=_TEXT, expected_sha256=_SHA,
        query={"type":"string"}, offset=_NAT, limit={"type":"integer","minimum":1,"maximum":200},
        entry=_ENTRY, state=_NAT, image_index=_NAT, output_png=_TEXT))
]}
SCHEMA["oneOf"][-1]["allOf"] = [{"if":{"required":["output_png"]},
    "then":{"required":["entry","state","expected_sha256"]}}]


def _validate(args):
    if not isinstance(args, dict):raise ValueError("args must be an object")
    branch = next((b for b in SCHEMA["oneOf"] if args.get("mode") == b["properties"]["mode"]["const"]), None)
    if branch is None:raise ValueError("mode must be grid/find/coverage/match/catalog")
    if not set(branch["required"]) <= set(args) or set(args)-set(branch["properties"]):
        raise ValueError("missing or unknown fields for " + args["mode"])
    for key,value in args.items():
        spec = branch["properties"][key]
        if key == "entry":
            if not (type(value) is str and value or type(value) is int and value >= 0):
                raise ValueError("entry must be an exact name, entryId or nonnegative index")
        elif spec.get("type") == "string":
            if type(value) is not str or "minLength" in spec and not value or "pattern" in spec and not re.fullmatch(spec["pattern"], value):
                raise ValueError("invalid " + key)
        elif spec.get("type") == "integer":
            if type(value) is not int or not spec.get("minimum",0) <= value <= spec.get("maximum",2**63-1):
                raise ValueError("invalid " + key)
        elif spec.get("type") == "boolean" and type(value) is not bool:raise ValueError("invalid " + key)
        elif "enum" in spec and value not in spec["enum"]:raise ValueError("invalid " + key)
    if "libraries" in args:
        values = args["libraries"]
        if not isinstance(values,list) or not 1 <= len(values) <= 64:raise ValueError("requires 1..64 pinned libraries")
        for value in values:
            if (not isinstance(value,dict) or set(value) != {"path","sha256"}
                    or type(value["path"]) is not str or not value["path"]
                    or type(value["sha256"]) is not str or not re.fullmatch(_SHA["pattern"],value["sha256"])):
                raise ValueError("each library requires path and a 64-hex sha256")
    if args["mode"] == "match":
        states = args["states"]
        if (not isinstance(states,list) or not 1 <= len(states) <= 32
                or any(type(v) is not int or v < 0 for v in states) or len(set(states)) != len(states)):
            raise ValueError("states requires 1..32 distinct nonnegative indices")
    if args["mode"] == "catalog":
        if "entry" not in args and any(k in args for k in ("state","output_png","image_index")):
            raise ValueError("state/image_index/output_png require an exact entry")
        if "entry" in args and (args.get("query","") or args.get("offset",0)):
            raise ValueError("select an entry independently of search/pagination")
        if "state" not in args and ("output_png" in args or args.get("image_index",0)):
            raise ValueError("image export/selection requires an explicit state")
        if "output_png" in args and "expected_sha256" not in args:
            raise ValueError("exact export requires expected_sha256")


def _boundary():
    return dict(objectBindingVerified=False, screenVerified=False, simulatorLaunched=False,
                guiUsed=False, deviceActions=False, fieldVerified=False)


def _bytes(data, image):return data[image["offset"]:image["offset"]+image["length"]]


def _library(path, expected, context):
    p = Path(path).resolve(strict=True)
    if p.suffix.lower() != ".flbx" or not p.is_file():raise ValueError("requires an actual FLBX library file")
    data = art._read_file(p,art.LIB_LIMIT);digest = art._sha(data)
    if expected is not None and digest != expected.lower():raise ValueError("library SHA-256 mismatch: " + p.name)
    context["readBytes"] += len(data)
    if context["readBytes"] > art.TOTAL_LIMIT:raise ValueError("library input exceeds total read budget")
    context["pins"][p] = (digest,art.LIB_LIMIT)
    return dict(path=str(p),library=p.name,sha256=digest), data


def _one(args, context, sha_key="expected_sha256"):
    info,data = _library(args["library_path"],args.get(sha_key),context)
    records = art._parse(data)
    return info,data,records


def _select(records, selector, digest):
    if type(selector) is int:matches = [r for r in records if r["entryIndex"] == selector]
    else:matches = [r for r in records if selector in (r["entry"],f'{digest}:{r["entryIndex"]}')]
    if len(matches) != 1:raise ValueError("entry missing or ambiguous; use entryId or record index")
    return matches[0]


def _runtime(args, context):
    try:info,project = art._runtime(args["runtime_path"])
    except (tarfile.TarError,EOFError) as exc:raise ValueError("unsupported/damaged runtime archive") from exc
    if info["sha256"] != args["expected_runtime_sha256"].lower():raise ValueError("runtime SHA-256 mismatch")
    context["pins"][Path(info["path"])] = (info["sha256"],art.RUNTIME_LIMIT)
    return info,project


def _unchanged(context):
    for path,(digest,limit) in context["pins"].items():
        if art._sha(art._read_file(path,limit)) != digest:raise ValueError("input changed during check: " + path.name)


def _coverage(args, context):
    runtime,project = _runtime(args,context);cache = {};groups = [];errors = [];digests = set()
    for requested in args["libraries"]:
        # Hash mismatches are fatal integrity errors, never softened to a warning.
        info,data = _library(requested["path"],requested["sha256"],context)
        if info["sha256"] in digests:raise ValueError("duplicate library SHA-256 in input")
        digests.add(info["sha256"])
        try:records = art._parse(data)
        except ValueError as exc:
            errors.append(dict(**info,error=str(exc),status="unsupported_or_invalid"));continue
        entries = []
        for record in records:
            states = []
            for index,images in enumerate(record["states"]):
                frames = []
                for im in images:
                    key = im["sha256"]
                    if key not in cache:
                        png = _bytes(data,im);cache[key] = (project.count(png), project.find(png))
                    count,first = cache[key]
                    frames.append(dict(sha256=key,width=im["width"],height=im["height"],
                                       occurrences=count,firstOffset=first if count else None))
                states.append(dict(state=index,images=frames,allPresent=all(f["occurrences"] > 0 for f in frames)))
            entries.append(dict(entry=record["entry"],index=record["entryIndex"],
                entryId=f'{info["sha256"]}:{record["entryIndex"]}',states=states,
                allPresent=all(s["allPresent"] for s in states)))
        groups.append(dict(**info,entries=entries))
    entries = [e for g in groups for e in g["entries"]];states = [s for e in entries for s in e["states"]]
    totals = dict(libraries=len(groups),entries=len(entries),uniqueNames=len({e["entry"] for e in entries}),
                  entriesAllImagesPresent=sum(e["allPresent"] for e in entries),states=len(states),
                  statesAllImagesPresent=sum(s["allPresent"] for s in states),uniqueImages=len(cache),
                  uniqueImagesPresent=sum(count > 0 for count,_ in cache.values()))
    return dict(ok=not errors,partial=bool(errors),runtimeSha256=runtime["sha256"],runtime=runtime,
                totals=totals,libraries=groups,errors=errors,requestedLibraryCount=len(args["libraries"]),
                completeInputCoverage=not errors,allRequestedImagesPresent=not errors and all(e["allPresent"] for e in entries),
                evidence="exact_png_bytes_in_runtime",runtimeCompared=True,**_boundary())


def _page(rows, args, default=30):
    offset = args.get("offset",0);limit = args.get("limit",default)
    return dict(totalMatches=len(rows),offset=offset,limit=limit,items=rows[offset:offset+limit],
                nextOffset=offset+limit if offset+limit < len(rows) else None)


def _find(args, context):
    report = _coverage(args,context);hits = []
    for lib in report["libraries"]:
        for entry in lib["entries"]:
            states = entry["states"]
            if args.get("state_count") is not None and len(states) != args["state_count"]:continue
            if args.get("embedded_only",False) and not entry["allPresent"]:continue
            if args.get("query","").casefold() not in (lib["library"]+" "+entry["entry"]).casefold():continue
            sizes = sorted({(im["width"],im["height"]) for state in states for im in state["images"]})
            if any(args.get(k) is not None and args[k] != v for w,h in sizes for k,v in (("image_width",w),("image_height",h))):continue
            hits.append(dict(library=lib["library"],librarySha256=lib["sha256"],path=lib["path"],
                entry=entry["entry"],entryIndex=entry["index"],entryId=entry["entryId"],
                stateCount=len(states),imageSizes=[list(s) for s in sizes],
                embeddedStateCount=sum(s["allPresent"] for s in states),allImagesEmbedded=entry["allPresent"]))
    return dict(**{k:v for k,v in report.items() if k not in ("libraries",)},
                **_page(hits,args), libraries=[{k:v for k,v in lib.items() if k != "entries"} for lib in report["libraries"]])


def _match(args, context):
    runtime,project = _runtime(args,context)
    info,data,records = _one(args,context,"expected_library_sha256")
    record = _select(records,args["entry"],info["sha256"]);states = record["states"]
    if any(i >= len(states) for i in args["states"]):raise ValueError("state index out of range")
    observed = []
    for index in args["states"]:
        images = []
        for im in states[index]:
            png = _bytes(data,im);n = project.count(png)
            images.append(dict(sha256=im["sha256"],pixels=[im["width"],im["height"]],
                               occurrences=n,firstOffset=project.find(png) if n else None))
        observed.append(dict(state=index,images=images,allPresent=all(im["occurrences"] > 0 for im in images)))
    return dict(ok=True,library=info["library"],librarySha256=info["sha256"],entry=record["entry"],
                entryIndex=record["entryIndex"],entryId=f'{info["sha256"]}:{record["entryIndex"]}',
                runtimeSha256=runtime["sha256"],runtime=runtime,states=observed,
                allSelectedPresent=all(s["allPresent"] for s in observed),
                evidence="exact_png_bytes_in_runtime",runtimeCompared=True,**_boundary())


def _grid(args, context):
    rows,columns = args["rows"],args["columns"];blank = args["blank_state"]
    if rows*columns > 128 or not 0 <= blank <= rows*columns:raise ValueError("grid requires <=128 cells and a valid blank_state")
    info,data,records = _one(args,context);record = _select(records,args["entry"],info["sha256"])
    images = record["states"]
    if len(images) != rows*columns+1 or any(len(state) != 1 for state in images):
        raise ValueError("grid requires one single-image state per cell plus exactly one blank state")
    w,h = images[0][0]["width"],images[0][0]["height"]
    if (w < columns or h < rows or w*h > 8_000_000 or w*h*len(images) > 80_000_000
            or any((s[0]["width"],s[0]["height"]) != (w,h) for s in images)):
        raise ValueError("inconsistent dimensions, invalid grid or excessive decoded pixels")
    try:from PIL import Image
    except ImportError as exc:raise ValueError("grid mode requires optional Pillow (pip install Pillow)") from exc
    observed = []
    for index,(image,) in enumerate(images):
        with Image.open(io.BytesIO(_bytes(data,image))) as bitmap:
            if bitmap.format != "PNG" or bitmap.size != (w,h) or getattr(bitmap,"n_frames",1) != 1:
                raise ValueError("grid image is not a matching static PNG")
            box = bitmap.convert("RGBA").getchannel("A").getbbox()
        if index == blank:
            observed.append(dict(state=index,row=None,column=None,cell=None,visibleBox=list(box) if box else None,matches=box is None));continue
        position = index-int(index > blank)
        if args["order"] == "column_major":column,row = divmod(position,rows)
        else:row,column = divmod(position,columns)
        cell = [column*w//columns,row*h//rows,(column+1)*w//columns,(row+1)*h//rows]
        matches = box is not None and cell[0] <= box[0] and cell[1] <= box[1] and cell[2] >= box[2] and cell[3] >= box[3]
        observed.append(dict(state=index,row=row+1,column=column+1,cell=cell,
                             visibleBox=list(box) if box else None,matches=bool(matches)))
    return dict(ok=all(s["matches"] for s in observed),library=info["library"],librarySha256=info["sha256"],
                entry=record["entry"],entryIndex=record["entryIndex"],imageSize=[w,h],rows=rows,columns=columns,
                order=args["order"],blankState=blank,states=observed,evidence="alpha_bounds_in_source_png",
                runtimeCompared=False,**_boundary())


def _catalog(args, context):
    info,data,records = _one(args,context)
    base = dict(ok=True,library=info["library"],sha256=info["sha256"],entryCount=len(records),
                stateCount=sum(len(r["states"]) for r in records),
                imageCount=sum(len(s) for r in records for s in r["states"]),runtimeCompared=False,**_boundary())
    if "entry" not in args:
        matches = [r for r in records if args.get("query","").casefold() in r["entry"].casefold()]
        rows = [dict(name=r["entry"],index=r["entryIndex"],entryId=f'{info["sha256"]}:{r["entryIndex"]}',
                     states=len(r["states"]),firstImageSize=[r["states"][0][0][k] for k in ("width","height")]) for r in matches]
        page = _page(rows,args,50);page["entries"] = page.pop("items")
        return dict(base,**page)
    record = _select(records,args["entry"],info["sha256"]);groups = record["states"]
    base.update(name=record["entry"],entryIndex=record["entryIndex"],entryId=f'{info["sha256"]}:{record["entryIndex"]}')
    if "state" not in args:
        return dict(base,states=[dict(state=i,images=len(s),firstImageSize=[s[0]["width"],s[0]["height"]]) for i,s in enumerate(groups)])
    state = args["state"];index = args.get("image_index",0)
    if state >= len(groups) or index >= len(groups[state]):raise ValueError("state or image_index out of range")
    image = groups[state][index]
    result = dict(base,state=state,imageIndex=index,image={k:v for k,v in image.items() if k not in ("offset","metadataHex")})
    if "output_png" in args:
        out = Path(args["output_png"]).resolve()
        if out.suffix.lower() != ".png":raise ValueError("output_png must be a new PNG path")
        _unchanged(context)
        with out.open("xb") as f:f.write(_bytes(data,image))
        result["outputPng"] = str(out)
    return result


def run(args):
    """Dispatch one pinned offline check. See SCHEMA for exact per-mode fields.

    ok means the requested check was completed (grid additionally asserts alpha
    geometry). For match/coverage, inspect allSelectedPresent or totals: absent
    PNGs are valid negative observations, not parser errors. Partial libraries
    set ok=false and completeInputCoverage=false, with per-library errors.
    """
    _validate(args);context = dict(pins={},readBytes=0);mode = args["mode"]
    if mode == "grid":result = _grid(args,context)
    elif mode == "match":result = _match(args,context)
    elif mode == "catalog":result = _catalog(args,context)
    elif mode == "find":result = _find(args,context)
    else:result = _coverage(args,context)
    _unchanged(context)
    result.update(mode=mode,schema="weintek-art-checks/1")
    if mode == "coverage":
        result["completeResultReturned"] = True
        if "output_json" in args:
            out = Path(args["output_json"]).resolve()
            if out.suffix.lower() != ".json":raise ValueError("output_json must be a new JSON path")
            encoded = json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False)
            with out.open("x",encoding="utf8") as f:f.write(encoded)
            result["report"] = str(out)
        if "offset" in args or "limit" in args:
            flat = [dict(library=lib["library"],librarySha256=lib["sha256"],**entry)
                    for lib in result["libraries"] for entry in lib["entries"]]
            result = copy.copy(result);result.update(_page(flat,args,100))
            result["libraries"] = [{k:v for k,v in lib.items() if k != "entries"} for lib in result["libraries"]]
            result["completeResultReturned"] = args.get("offset",0) == 0 and len(result["items"]) == len(flat)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--args",help="JSON arguments to run")
    parser.add_argument("--schema",action="store_true")
    args = parser.parse_args()
    if args.schema:result = SCHEMA
    elif args.args is not None:result = run(json.loads(args.args))
    else:parser.error("provide --args or --schema")
    print(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False))


if __name__ == "__main__":main()
