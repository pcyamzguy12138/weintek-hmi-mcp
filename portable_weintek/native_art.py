# Source: pcyamzguy12138/weintek-hmi-mcp
"""Offline native CMTP bitmap-group binding for the qualified clean-lab factory.

run(args): mode inventory/verify/bind_existing/import_flbx; project, factory_path;
optional index. Writes additionally require dest, source_sha256, targets (a list
of {window, control}); bind_existing requires group (GUID or numeric index),
import_flbx requires library, library_sha256, entry (exact name or index), name.
Writes optionally accept state_indices (exactly two source indexes); import_flbx
also accepts layer_mode=reject/composite. Native controls remain BOOL/two-state.
verify optionally accepts runtime, runtime_sha256, targets; actual TS resource
references and ordered GL/BE states are compared with the selected CMTP objects.
The destination is a NEW directory. No GUI/compiler/device action is performed.
"""
import argparse
import copy
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

if __package__:
    from . import native, source_view, art_library
    from . import native_art_core as core, native_art_runtime, native_art_images
else:
    import native, source_view, art_library
    import native_art_core as core
    import native_art_runtime
    import native_art_images


def _group(parsed, selector):
    matches = [g for g in parsed["groups"] if (g["index"] == selector if type(selector) is int
                                               else g["guid"] == selector)]
    if len(matches) != 1:raise ValueError("select exactly one native group by GUID or numeric index")
    return matches[0]


def _read(project, index=None):
    view,spans,raw,idx = source_view.records(project,index)
    header,body = native.decode(raw);parsed = core.banks(body)
    bindings = []
    for (window,key),(at,size) in spans.items():
        rec = body[at:at+size]
        if rec[2] not in (23,25,27):continue
        info = core.drawing(rec)
        row = dict(window=window,control=key,**source_view.control(rec),
                   group=info["group"],pictureEnabled=info["selector"] == 0)
        if row["pictureEnabled"]:
            group = _group(parsed,row["group"])
            row.update(groupName=group["name"],states=[dict(asset=s["asset"],sha256=s["sha256"],
                       codec=s["codec"],length=s["length"]) for s in group["states"]])
        bindings.append(row)
    return view,spans,raw,idx,header,body,parsed,bindings


def _pngs(args):
    path = Path(args["library"]).resolve(strict=True)
    blob = art_library._read_file(path,art_library.LIB_LIMIT)
    if native.digest(blob) != args["library_sha256"]:raise ValueError("FLBX SHA256 mismatch")
    return _selected_pngs(blob,art_library._parse(blob),args)


def _selected_pngs(blob,entries,args):
    selector = args["entry"]
    entries = [e for e in entries if (e["entryIndex"] == selector if type(selector) is int else e["entry"] == selector)]
    if len(entries) != 1:raise ValueError("select one unambiguous FLBX entry by name or index")
    ent = entries[0]
    indices = native_art_images.selection(len(ent["states"]),args.get("state_indices"))
    images = [image for i in indices for image in ent["states"][i]]
    if any(i["metadataHex"] != core.FLBX_META.hex() for i in images):
        raise ValueError("FLBX state metadata has no qualified native translation")
    states = [[blob[i["offset"]:i["offset"]+i["length"]] for i in state] for state in ent["states"]]
    pngs,preparation = native_art_images.prepare(states,indices,args.get("layer_mode","reject"))
    return pngs,dict(
        librarySha256=native.digest(blob),entry=ent["entry"],entryIndex=ent["entryIndex"],
        stateSha256=[native.digest(p) for p in pngs],preparation=preparation,
        stateOrder="selected indexes map in order to BOOL 0/1; caller assigns OFF/ON semantics")


def run(args):
    if not isinstance(args,dict):raise ValueError("arguments must be an object")
    mode = args.get("mode","inventory")
    common = {"mode","project","index","factory_path"}
    write = {"dest","source_sha256","targets"}
    extra = {"bind_existing":{"group","state_indices","name"},"import_flbx":{"library","library_sha256","entry","name","state_indices","layer_mode"},
             "inventory":set(),"verify":{"runtime","runtime_sha256","targets"}}
    if mode not in extra or set(args)-(common | (write if mode in ("bind_existing","import_flbx") else set()) | extra[mode]):
        raise ValueError("unsupported mode or arguments")
    required = {"project","factory_path"} | (write | ({"group"} if mode == "bind_existing" else {"library","library_sha256","entry","name"}) if mode in ("bind_existing","import_flbx") else set())
    if not required <= set(args):raise ValueError("missing required arguments: "+", ".join(sorted(required-set(args))))
    if mode == "verify" and (("runtime" in args) != ("runtime_sha256" in args) or "targets" in args and "runtime" not in args):
        raise ValueError("runtime verification requires paired runtime/runtime_sha256")
    project = Path(args["project"]).resolve(strict=True)
    qualification = core.qualify(Path(args["factory_path"]).read_bytes())
    view,spans,raw,idx,header,body,parsed,bindings = _read(project,args.get("index"))
    evidence = dict(sourceNativeReferenceVerified=True,officialCompileVerified=False,
                    runtimeNativeBindingVerified=False,screenStateVerified=False,fieldPlcVerified=False,
                    boundary="qualified CMTP reference readback only; embedded PNG is not runtime binding evidence")
    capabilities = dict(controlTypes=["BOOL lamp (23)","BOOL bit button (25)","state-following Local HMI LB / standard Modbus 0x bit button (27)"],nativeControlStateCount=2,
                        nativeLayersPerState=1,explicitStateProjection=True,nativeMultistateControl=False,
                        nativeMultilayerControl=False,composition="opt-in, same-origin equal-size 8-bit PNG layers")
    if mode in ("inventory","verify"):
        runtime = None
        if mode == "verify" and "runtime" in args:
            selected = [b for b in bindings if b["pictureEnabled"]]
            if "targets" in args:
                wanted = [(t["window"],t["control"]) for t in args["targets"]]
                selected = [b for b in selected if (b["window"],b["control"]) in wanted]
                if len(selected) != len(wanted) or len(set(wanted)) != len(wanted):
                    raise ValueError("runtime targets must select unique picture-enabled source controls")
            windows = {p["title"]:p["id"] for p in view["pages"]}
            stations={"Local HMI":0,**{d["name"]:d["station"] for d in view["devices"]}}
            runtime = native_art_runtime.run(dict(runtime=args["runtime"],runtime_sha256=args["runtime_sha256"],
                targets=[dict(window=windows[b["window"]],rect=b["rect"],state_sha256=[s["sha256"] for s in b["states"]],
                              device=b["device"],station=stations[b["device"]],area=b["area"],address=b["address"],action=b["kind"])
                         for b in selected]))
            evidence["runtimeNativeBindingVerified"] = runtime["allMatched"]
            evidence["boundary"] = "CMTP and actual CXOB TS/BL GL ordered reference comparison; no compiler receipt, GUI or field proof"
        return dict(schema="weintek-native-art/1",sourceSha256=native.digest(raw),qualification=qualification,
                    evidence=evidence,capabilities=capabilities,runtime=runtime,bindings=bindings,groups=[dict(index=g["index"],name=g["name"],guid=g["guid"],
                    states=[dict(asset=s["asset"],sha256=s["sha256"],codec=s["codec"]) for s in g["states"]])
                    for g in parsed["groups"]])
    if args["source_sha256"] != native.digest(raw):raise ValueError("source SHA256 mismatch")
    targets = args["targets"]
    if not isinstance(targets,list) or not targets:raise ValueError("nonempty explicit targets required")
    keys = []
    for t in targets:
        if not isinstance(t,dict) or set(t) != {"window","control"}:raise ValueError("target requires window/control")
        key = (t["window"],t["control"])
        if key in keys or key not in spans:raise ValueError("duplicate or unknown target control")
        keys.append(key)
    edits = [];provenance = dict(route=mode)
    if mode == "bind_existing":
        group = _group(parsed,args["group"])
        indices = native_art_images.selection(len(group["states"]),args.get("state_indices"))
        guid = group["guid"];expected = [s["sha256"] for s in group["states"]]
        if indices != [0,1] or len(group["states"]) != 2:
            if "name" not in args:raise ValueError("projecting an existing group requires a new unique ASCII name")
            edits,guid = core.project_group(parsed,group,indices,args["name"])
            expected = [group["states"][i]["sha256"] for i in indices]
        elif "name" in args:raise ValueError("name is only used when projecting an existing group")
        provenance.update(group=guid,name=args.get("name",group["name"]),stateSha256=expected)
        provenance.update(sourceGroup=group["guid"],sourceStateCount=len(group["states"]),stateIndices=indices,
                          nativeStateCount=2,nativeLayersPerState=1,nativeMultistateControl=False,nativeMultilayerControl=False)
    else:
        pngs,origin = _pngs(args)
        edits,guid,infos = core.add_group(body,parsed,pngs,args["name"])
        expected = [i["sha256"] for i in infos];provenance.update(origin,group=guid,name=args["name"])
    updated = copy.deepcopy(idx)
    for key in keys:
        at,size = spans[key];old = body[at:at+size]
        new = core.bind_record(old,guid,qualification)
        if source_view.control(old) != source_view.control(new):raise ValueError("native binding changed control semantics")
        edits.append((at,at+size,new));updated["pages"][key[0]][key[1]]["sha"] = native.digest(new)
    output = native.encode(header,native.splice(body,edits))
    updated["sourceSha256"] = native.digest(output)
    dest = Path(args["dest"]).resolve()
    if dest.exists():raise ValueError("destination directory must not already exist")
    dest.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(prefix=".native-art-",dir=dest.parent) as temp:
        root = Path(temp)/"result";root.mkdir()
        out = root/"Demo.cmtp";out.write_bytes(output)
        (root/"layout-index.json").write_text(json.dumps(updated,ensure_ascii=False,indent=2),"utf8")
        after = _read(out)
        for section in ("devices","recipes","macros","alarms","sampling"):
            if view[section] != after[0][section]:raise ValueError("non-artwork source table changed: "+section)
        if set(after[1]) != set(spans):raise ValueError("output control set changed")
        for key,(at,size) in spans.items():
            a,n = after[1][key];actual = after[5][a:a+n];old = body[at:at+size]
            if source_view.control(old) != source_view.control(actual):raise ValueError("readback semantics changed")
            if key not in keys and actual != old:raise ValueError("unselected control bytes changed")
        selected = [b for b in after[7] if (b["window"],b["control"]) in keys]
        if len(selected) != len(keys) or any(not b["pictureEnabled"] or b["group"] != guid
                or [s["sha256"] for s in b["states"]] != expected for b in selected):
            raise ValueError("control/group/state ordered hash chain did not read back")
        report = dict(schema="weintek-native-art/1",sourceSha256=native.digest(raw),
                      outputSha256=native.digest(output),project=str(dest/"Demo.cmtp"),
                      qualification=qualification,evidence=evidence,capabilities=capabilities,provenance=provenance,bindings=selected,
                      unselectedControlBytesPreserved=True,controlSemanticsPreserved=True,
                      nonArtworkTablesPreserved=True,sameSourceIndexUpdated=True)
        (root/"native-art.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),"utf8")
        if project.read_bytes() != raw:raise ValueError("source changed during binding")
        os.rename(root,dest)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("args",help="JSON argument file")
    print(json.dumps(run(json.loads(Path(parser.parse_args().args).read_text("utf-8-sig"))),ensure_ascii=False,indent=2))
