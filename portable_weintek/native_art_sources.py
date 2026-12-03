# Source: pcyamzguy12138/weintek-hmi-mcp
"""Pinned manifest -> FLBX entry labels -> every original PNG byte comparison.

run({manifest, manifest_sha256, output_json?}); stdlib/public modules only.
State labels are declarations, not inferred operating semantics or GUI proof.
"""
import json
from pathlib import Path
import re

if __package__:
    from . import art_library as art
else:
    import art_library as art


def _sha(value):
    if not isinstance(value,str) or not re.fullmatch("[0-9a-f]{64}",value):
        raise ValueError("requires lowercase SHA256")
    return value


def run(args):
    if (not isinstance(args,dict) or not {"manifest","manifest_sha256"} <= set(args)
            or set(args)-{"manifest","manifest_sha256","output_json"}):
        raise ValueError("requires manifest, manifest_sha256; optional output_json")
    path = Path(args["manifest"]).resolve(strict=True)
    raw = art._read_file(path,art.LIB_LIMIT)
    if art._sha(raw) != _sha(args["manifest_sha256"]):raise ValueError("manifest SHA256 mismatch")
    def unique(pairs):
        value = dict(pairs)
        if len(value) != len(pairs):raise ValueError("duplicate manifest JSON keys")
        return value
    spec = json.loads(raw.decode("utf-8-sig"),object_pairs_hook=unique)
    if not isinstance(spec,dict) or set(spec) != {"schema","library","entries"} or spec["schema"] != "weintek-art-source-manifest/1":
        raise ValueError("unsupported source manifest schema")
    library = spec["library"]
    if not isinstance(library,dict) or set(library) != {"path","sha256"}:raise ValueError("library requires path/sha256")
    lib = (path.parent/library["path"]).resolve(strict=True);blob = art._read_file(lib,art.LIB_LIMIT)
    if art._sha(blob) != _sha(library["sha256"]):raise ValueError("manifest library SHA256 mismatch")
    parsed = art._parse(blob);entries = spec["entries"]
    if not isinstance(entries,list) or not entries:raise ValueError("nonempty manifest entries required")
    results = [];seen = set()
    for e in entries:
        if not isinstance(e,dict) or set(e) != {"entry","label","states"}:raise ValueError("entry requires entry index, label, states")
        index = e["entry"]
        if type(index) is not int or not 0 <= index < len(parsed) or index in seen:raise ValueError("duplicate/out-of-range FLBX entry index")
        seen.add(index);source = parsed[index]
        if not isinstance(e["label"],str) or not isinstance(e["states"],list):raise ValueError("invalid label/states")
        rows = [];states_seen = set()
        for state in e["states"]:
            if (not isinstance(state,dict) or not {"state","images"} <= set(state)
                    or set(state)-{"state","images","label"}):raise ValueError("state requires index and images; optional declared label")
            si = state["state"]
            if type(si) is not int or not 0 <= si < len(source["states"]) or si in states_seen:
                raise ValueError("duplicate/out-of-range state index")
            states_seen.add(si);images = state["images"]
            if not isinstance(images,list) or not images:raise ValueError("nonempty original PNG image list required")
            checks = []
            for ii,image in enumerate(images):
                if not isinstance(image,dict) or set(image) != {"path","sha256"}:raise ValueError("original image requires path/sha256")
                expected = _sha(image["sha256"]);png_path = (path.parent/image["path"]).resolve()
                row = dict(image=ii,path=str(png_path),declaredSha256=expected,matched=False)
                try:
                    png = art._read_file(png_path,art.LIB_LIMIT);info = art._png(png)
                    row.update(info,declaredSha256Matched=info["sha256"] == expected)
                    if ii < len(source["states"][si]):
                        original = source["states"][si][ii]
                        stored = blob[original["offset"]:original["offset"]+original["length"]]
                        row.update(libraryImageSha256=original["sha256"],exactBytesMatched=png == stored,
                                   dimensionsMatched=(info["width"],info["height"]) == (original["width"],original["height"]))
                        row["matched"] = row["declaredSha256Matched"] and row["exactBytesMatched"] and row["dimensionsMatched"]
                    else:row["error"] = "manifest image has no corresponding FLBX image"
                except (OSError,ValueError) as exc:row["error"] = str(exc)
                checks.append(row)
            count_ok = len(images) == len(source["states"][si])
            rows.append(dict(state=si,declaredLabel=state.get("label"),labelSemanticsVerified=False,
                             imageCountMatched=count_ok,images=checks,matched=count_ok and all(c["matched"] for c in checks)))
        complete = states_seen == set(range(len(source["states"])))
        label_ok = e["label"] == source["entry"]
        results.append(dict(entry=index,declaredLabel=e["label"],libraryLabel=source["entry"],libraryLabelMatched=label_ok,
                            completeStateCoverage=complete,states=rows,matched=complete and label_ok and all(r["matched"] for r in rows)))
    complete = seen == set(range(len(parsed)))
    result = dict(schema="weintek-art-source-check/1",manifest=str(path),manifestSha256=art._sha(raw),
                  library=str(lib),librarySha256=art._sha(blob),completeLibraryCoverage=complete,
                  allRequestedMatched=all(e["matched"] for e in results),
                  allMatched=complete and all(e["matched"] for e in results),entries=results,
                  evidence="pinned declaration, actual FLBX labels/state order and exact original PNG bytes",
                  trustedPublisherVerified=False,stateSemanticsVerified=False,nativeBindingVerified=False,
                  runtimeCompared=False,screenVerified=False)
    if "output_json" in args:
        with Path(args["output_json"]).open("x",encoding="utf8") as f:json.dump(result,f,ensure_ascii=False,indent=2)
    return result
