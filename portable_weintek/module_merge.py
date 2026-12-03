# Source: pcyamzguy12138/weintek-hmi-mcp
"""SCHEMA/run: authenticate, plan and rebuild TWO reviewed public modules.

modules: [{id, review_dir, confirmed_sha256, project, index, source_sha256,
index_sha256?, adopt_gui?, runtime?, compile_receipt?}]. Modes authenticate,
plan, build, catalog. plan/build also need project_name; build requires new
dest and expected_plan_sha256. Optional template_path, redirects, shares,
point_changes and links. No GUI/compiler/network/Excel or private record merge.
"""
import argparse
import copy
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

if __package__:
    from . import engine,native,review,source_view
    from . import module_merge_auth as auth,module_merge_plan as planner
else:
    import engine,native,review,source_view
    import module_merge_auth as auth
    import module_merge_plan as planner


STR={"type":"string","minLength":1};SHA={"type":"string","pattern":"^[0-9a-f]{64}$"};OBJ={"type":"object"}
SCHEMA={"type":"object","additionalProperties":False,"required":["mode"],"properties":{
    "mode":{"enum":["catalog","authenticate","plan","build"]},"project_name":STR,"template_path":STR,"dest":STR,"expected_plan_sha256":SHA,
    "modules":{"type":"array","minItems":2,"maxItems":2,"items":{"type":"object","additionalProperties":False,
        "required":["id","review_dir","confirmed_sha256","project","index","source_sha256"],"properties":{
            "id":{"type":"string","pattern":"^[A-Za-z][A-Za-z0-9_]{0,7}$"},
            **{k:STR for k in ("review_dir","project","index","runtime","compile_receipt")},
            **{k:SHA for k in ("confirmed_sha256","source_sha256","index_sha256")},"adopt_gui":{"type":"boolean"}}}},
    "redirects":OBJ,"shares":{"type":"array","items":{"type":"object","required":["left","right"],"additionalProperties":False,
        "properties":{"left":{"$ref":"#/$defs/point"},"right":{"$ref":"#/$defs/point"}}}},
    "point_changes":{"type":"array","items":{"type":"object","additionalProperties":False,"required":["module","point","before","after"],
        "properties":{"module":STR,"point":STR,"before":OBJ,"after":OBJ}}},
    "links":{"type":"array","items":{"type":"object","additionalProperties":False,"required":["from","to","name"],
        "properties":{"from":{"$ref":"#/$defs/page"},"to":{"$ref":"#/$defs/page"},"name":STR,"id":STR}}}},
    "$defs":{"point":{"type":"object","additionalProperties":False,"required":["module","point"],"properties":{"module":STR,"point":STR}},
              "page":{"type":"object","additionalProperties":False,"required":["module","window"],"properties":{"module":STR,"window":STR}}}}


def _trace(plan,modules,project):
    view,spans,raw,_=source_view.records(project);objects={(p["title"],o["key"]):o for p in view["pages"] for o in p["objects"]}
    parents={m["id"]:m for m in modules};traces=[]
    for item in plan["controlMap"]:
        key=(item["destinationWindow"],item["destinationControl"]);actual=objects[key];expected=copy.deepcopy(item["expected"])
        if actual["kind"]!="数值输入":expected.pop("limits",None)
        if actual["kind"] not in ("数值输入","数显"):expected.pop("decimals",None)
        if "macro" in expected:expected["macroId"]=expected.pop("macro")
        if any(actual.get(k)!=v for k,v in expected.items()):raise ValueError("merged source control did not read back its redirected semantics: "+str(key))
        source=next(o for p in parents[item["module"]]["view"]["pages"] if p["title"]==item["sourceWindow"] for o in p["objects"] if o["key"]==item["sourceControl"])
        if any(actual.get(k)!=source.get(k) for k in ("text","fonts","rect","kind")):
            raise ValueError("merge changed module presentation outside explicit redirects")
        if source.get("nativeArt") and actual.get("nativeArt",{}).get("stateSha256")!=source["nativeArt"]["stateSha256"]:
            raise ValueError("merged artwork state chain differs from authenticated source")
        at,size=spans[key]
        traces.append(dict(item,sourceSha256=parents[item["module"]]["report"]["sourceSha256"],
            sourceReviewSha256=parents[item["module"]]["report"]["reviewSha256"],destinationSourceSha256=native.digest(raw),
            destinationRecordSha256=actual["recordSha256"],destinationOffset=at,destinationBytes=size,
            destinationNativeArt=actual.get("nativeArt"),readbackMatched=True))
    added=[];ids={p["title"]:p["id"] for p in view["pages"]}
    for item in plan.get("addedLinks",[]):
        key=(item["window"],item["control"]);obj=objects[key]
        if obj["kind"]!="换页" or obj["target"]!=ids[item["target"]]:raise ValueError("added cross-module link readback mismatch")
        added.append(dict(item,destinationRecordSha256=obj["recordSha256"],destinationTarget=ids[item["target"]],readbackMatched=True))
    covered={(r["destinationWindow"],r["destinationControl"]) for r in traces}|{(r["window"],r["control"]) for r in added}
    if covered!=set(objects):raise ValueError("merged native objects are missing source/new-link lineage")
    macro_by_name={m["name"]:m for m in view["macros"]};macro_trace=[]
    if set(macro_by_name)!={m["destinationName"] for m in plan["macroMap"]}:raise ValueError("merged macro set changed outside redirect plan")
    for item in plan["macroMap"]:
        actual=macro_by_name[item["destinationName"]]
        if actual["id"]!=item["destinationId"] or native.digest(actual["body"].encode())!=item["destinationBodySha256"]:
            raise ValueError("redirected macro ID/body readback mismatch")
        macro_trace.append(dict(item,destinationSourceSha256=native.digest(raw),readbackMatched=True))
    definitions=[]
    for module in modules:
        mid=module["id"];redirects=plan["redirects"][mid]
        for category,(section,key,_) in planner.SECTIONS.items():
            for i,row in enumerate(module["q"].get(section,[])):
                definitions.append(dict(module=mid,sourcePath=f"/{section}/{i}",sourceName=row[key],
                    sourceSha256=module["report"]["sourceSha256"],destinationName=redirects[category][row[key]],
                    rawSourceDefinition=copy.deepcopy(row),definitionBasis="effective byte-reconstructing request; any adopted edits are disclosed in module authentication",
                    controls=[dict(window=r["destinationWindow"],control=r["destinationControl"],recordSha256=r["destinationRecordSha256"])
                        for r in traces if r["module"]==mid and ((category=="pages" and r["sourceWindow"]==row[key]) or (category=="points" and r["sourcePoint"]==row[key]))],
                    macros=[v for v in macro_trace if v["module"]==mid and ((category=="macros" and v["sourceName"]==row[key]) or
                        (category=="points" and any(m["名称"]==v["sourceName"] and (any(row[key] in (a.get("目标点"),a.get("来源点")) for a in m["动作"]) or m.get("条件",{}).get("点位")==row[key]) for m in module["q"]["宏"])))],
                    evidence="definition redirects plus authenticated source/rebuilt destination, not standalone tag or PLC equality"))
    shared=[]
    if any(m["q"].get("共用配置") for m in modules):
        if __package__:from . import native_shared_core
        else:import native_shared_core
        actual_shared=native_shared_core.inspect(project);windows={w["name"]:w for w in actual_shared["windows"]};macros={m["name"]:m for m in actual_shared["macros"]}
        for module in modules:
            mid=module["id"];redirects=plan["redirects"][mid]
            for i,edge in enumerate(module["q"].get("共用配置",{}).get("底层引用",[])):
                window=windows[redirects["pages"][edge["页面"]]];target=windows[redirects["pages"][edge["底层"]]]
                if window["bottom"]!=target["id"]:raise ValueError("merged underlay did not read back")
                shared.append(dict(module=mid,sourcePath=f"/共用配置/底层引用/{i}",window=window["name"],target=target["id"],offset=window["headerOffset"]+8,readbackMatched=True))
            for i,name in enumerate(module["q"].get("共用配置",{}).get("开机宏",[])):
                macro=macros[redirects["macros"][name]]
                if macro["trigger"]!="startup_once":raise ValueError("merged startup binding did not read back")
                shared.append(dict(module=mid,sourcePath=f"/共用配置/开机宏/{i}",macro=macro["name"],offset=macro["slotOffset"],readbackMatched=True))
    return dict(controls=traces,addedLinks=added,macros=macro_trace,definitions=definitions,sharedBindings=shared,sourceRows=plan["rowMap"],destinationSourceSha256=native.digest(raw))


def run(args):
    if not isinstance(args,dict):raise ValueError("arguments must be an object")
    mode=args.get("mode");common={"modules","template_path"};planning={"project_name","redirects","shares","point_changes","links"}
    allowed={"catalog":set(),"authenticate":common,"plan":common|planning,"build":common|planning|{"dest","expected_plan_sha256"}}
    if mode not in allowed or set(args)-allowed[mode]-{"mode"}:raise ValueError("unsupported merge mode or arguments")
    if mode=="catalog":return dict(schema="weintek-module-merge/1",inputSchema=SCHEMA,
        contract=dict(flow="authenticate or plan first; build re-authenticates and requires expected_plan_sha256 and a new dest",
            redirectCategories=list(planner.SECTIONS),defaultNames="module__name; deterministic hash shortening at public name limits",
            redirects="{moduleId:{pages|points|macros|devices|tags|artwork:{oldName:newName}}}; explicit shares use the left representative's canonical point",
            shares="[{left:{module,point},right:{module,point}}]; equality includes endpoint, area, address, span, type, access, decimals, scaling and limits",
            pointChanges="[{module,point,before:<complete original point dict>,after:<complete point dict>}]; only address/lower/upper fields may differ",
            links="[{from:{module,window},to:{module,window},name,id?}]; existing implicit navigation is frozen within its original module",
            localAdoption="adopt_gui=true is opt-in per source; needs a current index and exact candidate byte rebuild; does not identify an actual GUI operation",
            indexEvidence="index file SHA is pinned; independently rebuilt payload/keys are compared; non-native origin annotations are not trusted",
            receipts="optional source/runtime SHA pairing only; source compile/GUI/field acceptance never transfers to output",
            output="request.json, module-merge.json, review bundle/HTML and build/Demo.cmtp with matching index; no Excel or private data donors"),
        capabilities=["review/source/index byte authentication","explicit same-point sharing or guarded relocation/limits","page/macro/point/device redirects",
                      "direct parameter/text/control pages, named macros, tags, frozen artwork, shared bindings","actual new CMTP and source-row native readback"],
        localEditWhitelist=["rectangles","uniform public font properties","literal text/title/paired label with unchanged unit","explicit managed navigation targets","coherent all-peer constant input limits"],
        exclusions=["arbitrary private or stale-index projects","unknown/hidden GUI deltas","macro-body/type/binding GUI adoption","recipe/alarm/sampling module merge",
                    "input compile receipt authenticity signatures","inheriting old compile/GUI/PLC acceptance onto the new CMTP"],
        coverage={"93":"redirect candidates and shared-address/span/range conflicts","121":"two parent review/source/optional compile-pair hashes pinned to the output plan",
                  "122":"source row/definition/native-record to destination readback lineage","138":"new native rebuild of authenticated same-template direct-page modules"})
    entries=args.get("modules")
    if not isinstance(entries,list) or len(entries)!=2:raise ValueError("exactly two reviewed modules required")
    ids=[m.get("id") for m in entries]
    if any(not isinstance(i,str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,7}",i) for i in ids) or len(set(ids))!=2:
        raise ValueError("module IDs must be distinct 1..8 character ASCII identifiers")
    modules=[auth.authenticate(m,args.get("template_path")) for m in entries]
    reports=[m["report"] for m in modules]
    if mode=="authenticate":
        auth.unchanged(modules);return dict(schema="weintek-module-merge/1",allAuthenticated=all(r["authenticated"] for r in reports),modules=reports)
    if "project_name" not in args:raise ValueError("project_name required")
    result=planner.plan(modules,args);result.update(schema="weintek-module-merge/1",modules=reports,
        mergedCompileVerified=False,mergedGuiVerified=False,mergedFieldVerified=False,mergedReviewHumanConfirmed=False)
    result["planSha256"]=auth.digest(result)
    auth.unchanged(modules)
    if mode=="plan":return result
    if args.get("expected_plan_sha256")!=result["planSha256"]:raise ValueError("merge plan SHA guard mismatch; regenerate plan for these exact sources/options")
    if not result["canBuild"]:raise ValueError("merge blocked by conflicts: "+json.dumps(result["conflicts"],ensure_ascii=False))
    if "dest" not in args:raise ValueError("build requires a new dest")
    out=Path(args["dest"]).resolve()
    if out.exists():raise ValueError("merge destination must be a new directory")
    out.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(prefix=".module-merge-",dir=out.parent) as temp:
        root=Path(temp)/"result";root.mkdir()
        checked=review.export(dict(request=result["request"],dest=root/"review"))
        built=engine.build(dict(request=result["request"],dest=root/"build",template_path=args.get("template_path")))
        trace=_trace(result,modules,built["project"])
        independently_rebuilt,_,_=auth.rebuild(result["request"],args.get("template_path"))
        if Path(built["project"]).read_bytes()!=independently_rebuilt:raise ValueError("final source failed repeat full-byte reconstruction")
        result.update(project=str(out/"build"/"Demo.cmtp"),sourceSha256=built["sourceSha256"],nativeReadbackMatched=True,trace=trace,
            review=dict(reviewSha256=checked["reviewSha256"],reviewDir=str(out/"review"),preview=str(out/"review"/"预览.html")))
        for filename,data in (("request.json",result["request"]),("module-merge.json",result)):
            (root/filename).write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False),"utf8")
        auth.unchanged(modules);root.rename(out)
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("args",help="JSON arguments file")
    print(json.dumps(run(engine.load(p.parse_args().args)),ensure_ascii=False,indent=2))
