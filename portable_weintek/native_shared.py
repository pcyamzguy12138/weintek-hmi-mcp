# Source: pcyamzguy12138/weintek-hmi-mcp
"""SCHEMA/run: qualified public CMTP post-build Bottom/startup bindings.

Modes catalog, qualify(factory_path,sample_path), inspect(project,index?,same
official paths), apply(same + source_sha256,dest,underlays?,startup?), and
editor_plan(project,source_sha256,dest,underlays?,startup?). No GUI or compiler.
Output is a NEW directory with Demo.cmtp and a matching layout-index.json.
The generator request does not encode these changes: preserve/replay this
explicit post-build operation and use the final source/index/hash downstream.
"""
import argparse
import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory

if __package__:
    from . import native, engine
    from . import native_shared_core as core
else:
    import native, engine
    import native_shared_core as core


STR={"type":"string","minLength":1}
SCHEMA={"type":"object","required":["mode"],"additionalProperties":False,"properties":{
    "mode":{"enum":["catalog","qualify","inspect","apply","editor_plan"]},
    **{k:STR for k in ("factory_path","sample_path","project","index","dest")},
    "source_sha256":{"type":"string","pattern":"^[0-9a-f]{64}$"},
    "underlays":{"type":"array","maxItems":6,"items":{"type":"object","required":["window","before","after"],"additionalProperties":False,
        "properties":{"window":STR,"before":{"type":"integer","minimum":0,"maximum":1999},"after":{"type":["string","null"]}}}},
    "startup":{"type":"array","maxItems":512,"items":{"type":"object","required":["macro","body_sha256","before","after"],"additionalProperties":False,
        "properties":{"macro":STR,"body_sha256":{"type":"string","pattern":"^[0-9a-f]{64}$"},
            "before":{"enum":["manual","startup_once"]},"after":{"enum":["manual","startup_once"]}}}}}}


def _evidence():
    return dict(sourceBindingVerified=True,officialCompileVerified=False,runtimeBindingVerified=False,coldStartupVerified=False,
        visibleSharedBackgroundVerified=False,fieldVerified=False,guiStarted=False,deviceActions=False,
        limitation="qualified source fields only; original manual macro buttons/calls remain possible; startup_once is not a global one-shot latch")


def _inventory(data,qualification):
    try:core.graph(data["windows"]);closed=True;reason=None
    except ValueError as exc:closed=False;reason=str(exc)
    evidence=_evidence();evidence["sourceBindingVerified"]=closed
    return dict(schema="weintek-native-shared/1",sourceSha256=native.digest(data["raw"]),qualification=qualification,
                windows=data["windows"],macros=data["macros"],slotTableOffset=data["slotTableOffset"],
                managedGraphClosed=closed,graphIssue=reason,evidence=evidence)


def _editor(args):
    raw=core.read(args["project"])
    if native.digest(raw)!=args["source_sha256"]:raise ValueError("source SHA256 guard mismatch")
    if Path(args["project"]).suffix.lower()!=".cmtp":raise ValueError("manual plan expects a CMTP copy")
    out=Path(args["dest"]).resolve()
    if out.exists():raise ValueError("destination must be a new directory")
    plan=dict(schema="weintek-native-shared-editor-plan/1",sourceSha256=native.digest(raw),project=str(out/"Demo.cmtp"),
        requested=dict(underlays=args.get("underlays",[]),startup=args.get("startup",[])),configured=False,guiStarted=False,
        steps=["Open ONLY the new Demo.cmtp copy in the original EBPro editor; do not download/connect hardware.",
            "For the requested base windows, open Window Settings and select the shared window in Underlay window / Bottom. Keep Middle/Top unchanged.",
            "In the requested macro editor enable Execute one time when HMI starts, or disable it for manual. Do not substitute Periodical Execution or window Open/Cycle/Close triggers.",
            "Save the new copy. Treat the old layout index as stale after an editor save; re-establish source identity before further managed edits.",
            "Compile and independently verify shared rendering and cold-start effects. This plan has NOT configured or accepted anything."],
        documents=[core.WINDOW_DOC,core.MACRO_DOC],nativeStructureVerified=False,compileVerified=False,coldStartupVerified=False)
    out.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as temp:
        folder=Path(temp)/"result";folder.mkdir();(folder/"Demo.cmtp").write_bytes(raw)
        (folder/"editor-plan.json").write_text(json.dumps(plan,ensure_ascii=False,indent=2),"utf8")
        if core.read(args["project"])!=raw:raise ValueError("source changed while preparing the editor copy")
        folder.rename(out)
    return plan


def run(args):
    if not isinstance(args,dict):raise ValueError("arguments must be an object")
    mode=args.get("mode");official={"factory_path","sample_path"};source={"project","index"}
    variants={"catalog":set(),"qualify":official,"inspect":official|source,
              "apply":official|source|{"source_sha256","dest","underlays","startup"},
              "editor_plan":{"project","source_sha256","dest","underlays","startup"}}
    if mode not in variants or set(args)-variants[mode]-{"mode"}:raise ValueError("unsupported mode or arguments")
    required=({"project","source_sha256","dest"} if mode=="editor_plan" else
              official|({"project"} if mode in ("inspect","apply") else set())|({"source_sha256","dest"} if mode=="apply" else set()) if mode!="catalog" else set())
    if not required<=set(args):raise ValueError("missing required arguments: "+", ".join(sorted(required-set(args))))
    if mode=="catalog":return dict(schema="weintek-native-shared/1",inputSchema=SCHEMA,
        capabilities=dict(bottomUnderlay=True,startupOnlyTrigger=True,globalCommonWindow4Replacement=False,middleTop=False,nestedUnderlays=False),
        coverage={"3":"native managed-window Bottom links, not copied objects or global Window4 replacement",
                  "4":"same common managed base may be referenced by several managed pages; rendered occlusion and native compile not accepted",
                  "140":"existing public macro startup-only flag, ID/body guards, no macro body translation; cold execution not proven"},
        editorFallback="editor_plan copies source unchanged and supplies official configuration steps; never launches the editor",
        documents=[core.WINDOW_DOC,core.MACRO_DOC])
    if mode=="editor_plan":return _editor(args)
    qualification=core.qualify(args["factory_path"],args["sample_path"])
    if mode=="qualify":return qualification
    data=core.inspect(args["project"],args.get("index"));report=_inventory(data,qualification)
    if mode=="inspect":return report
    if args["source_sha256"]!=report["sourceSha256"]:raise ValueError("source SHA256 guard mismatch")
    body,events=core.changes(data,args.get("underlays",[]),args.get("startup",[]))
    output=native.encode(data["header"],body);idx=copy.deepcopy(data["index"]);idx["sourceSha256"]=native.digest(output)
    out=Path(args["dest"]).resolve()
    if out.exists() or out.is_relative_to(Path(args["factory_path"]).resolve().parent):raise ValueError("destination must be a new directory outside official factory folder")
    out.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(prefix=".native-shared-",dir=out.parent) as temp:
        folder=Path(temp)/"result";folder.mkdir();project=folder/"Demo.cmtp";project.write_bytes(output)
        (folder/"layout-index.json").write_text(json.dumps(idx,ensure_ascii=False,indent=2),"utf8")
        after=core.inspect(project)
        for key,(at,size) in data["spans"].items():
            if after["spans"].get(key)!=(at,size) or after["body"][at:at+size]!=data["body"][at:at+size]:
                raise ValueError("window control record changed")
        for section in ("devices","recipes","macros","alarms","sampling"):
            if data["view"][section]!=after["view"][section]:raise ValueError("non-trigger table or macro body changed")
        for event in events:
            actual=(next(w["bottom"] for w in after["windows"] if w["name"]==event["window"]) if event["kind"]=="bottom-underlay" else
                    next(m["trigger"] for m in after["macros"] if m["name"]==event["macro"]))
            if actual!=event["after"]:raise ValueError("native binding readback failed")
        result=dict(_inventory(after,qualification),project=str(out/"Demo.cmtp"),parentSourceSha256=report["sourceSha256"],changes=events,
                    allControlsUnchanged=True,macroBodiesUnchanged=True,nonTriggerTablesUnchanged=True,
                    onlyRequestedFixedWidthFieldsChanged=True,sameSourceIndexUpdated=True)
        (folder/"native-shared.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),"utf8")
        if core.read(args["project"])!=data["raw"]:raise ValueError("source changed during postprocessing")
        folder.rename(out)
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("args",help="JSON arguments file")
    print(json.dumps(run(engine.load(p.parse_args().args)),ensure_ascii=False,indent=2))
