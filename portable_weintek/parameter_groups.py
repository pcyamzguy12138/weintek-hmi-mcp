# Source: pcyamzguy12138/weintek-hmi-mcp
"""Public parameter/zone pages: SCHEMA and run(args), offline and data-driven.

Modes generate(spec|spec_path), audit(request|request_path, mapping?, project?,
index?), update(request|request_path, expected_request_sha256, mapping?, limits?,
styles?), compare(left,right), catalog. Generate/update optionally accept dest,
build(bool), template_path. Writes use a NEW folder; no GUI/compiler/PLC action.
The returned request is ordinary engine.build input. Mapping stays a sidecar.
expected_request_sha256 is the canonical JSON digest returned by audit, NOT the
JSON file's byte hash. dest also emits a same-request review bundle/HTML; it
does not imply the user viewed or confirmed that preview.
"""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

if __package__:
    from . import engine
    from . import parameter_groups_core as core
else:
    import engine
    import parameter_groups_core as core


STR={"type":"string","minLength":1}
OBJ={"type":"object"}
SCHEMA={"type":"object","additionalProperties":False,"required":["mode"],"properties":{
    "mode":{"enum":["catalog","generate","audit","update","compare"]},
    **{k:STR for k in ("spec_path","request_path","dest","template_path","project","index")},
    **{k:OBJ for k in ("spec","request","mapping","left","right")},
    "build":{"type":"boolean"},"min_touch":{"type":"array","items":{"type":"integer","minimum":1},"minItems":2,"maxItems":2},
    "expected_request_sha256":{"type":"string","pattern":"^[0-9a-f]{64}$"},
    "limits":{"type":"array","items":{"type":"object","additionalProperties":False,"required":["point","before","after"],"properties":{
        "point":STR,"before":{"type":"array","minItems":2,"maxItems":2},"after":{"type":"array","minItems":2,"maxItems":2}}}},
    "styles":{"type":"array","items":{"type":"object","required":["select","style"],"additionalProperties":False,
        "properties":{"select":OBJ,"style":OBJ,"expected_matches":{"type":"integer","minimum":1}}}}}}
SCHEMA["$defs"]={"spec":{"type":"object","additionalProperties":False,
    "required":["schema","project","template","points","groups","pages"],"properties":{
        "schema":{"const":core.SPEC},"project":STR,"template":STR,
        "points":{"type":"array","items":OBJ,"description":"Existing public engine point dictionaries, address MUST remain a string."},
        "communications":{"type":"array","items":OBJ},"styles":{"type":"array","items":OBJ},
        "min_touch":SCHEMA["properties"]["min_touch"],
        "groups":{"type":"array","minItems":1,"maxItems":100,"items":{"type":"object","additionalProperties":False,
            "required":["id","title","rows"],"properties":{"id":STR,"title":STR,"rows":{"type":"array","minItems":1,"items":{
                "type":"object","additionalProperties":False,"required":["id","columns"],"properties":{
                    "id":STR,"label":STR,"origin":{},"columns":{"type":"array","minItems":1,"maxItems":4,"items":{
                        "type":"object","additionalProperties":False,"required":["id","point","role"],"properties":{
                            "id":STR,"point":STR,"role":{"enum":sorted(core.ROLES)},"label":STR,"kind":STR,"unit":STR,
                            "range":{"type":"array","minItems":2,"maxItems":2},"type":STR,"span":{"type":"integer","minimum":1},
                            "style":OBJ,"rect":{"type":"array","minItems":4,"maxItems":4},"label_rect":{"type":"array","minItems":4,"maxItems":4},"origin":{}}}}}}}}}},
        "pages":{"type":"array","minItems":1,"items":{"type":"object","additionalProperties":False,"required":["id","groups"],
            "properties":{"id":STR,"title":STR,"groups":{"type":"array","minItems":1,"items":STR},"navigation":{"type":"boolean"},"nav_label":STR}}}}}}
SCHEMA["properties"]["spec"]={"$ref":"#/$defs/spec"}

COVERAGE={
    "3":"Grouped public pages and explicit inter-page navigation; no private background/master-window inheritance.",
    "4":"Same generated requirement can feed review and native build; no original W36 donor or GUI acceptance.",
    "5":"Guarded semantic group/row/column/point/role styles and explicit source rectangles; not arbitrary native attributes.",
    "73":"Pinned mapping and same-source build/readback; original W21 source identity is not inferred.",
    "76":"Groups/rows/columns share canonical typed points over multiple pages; no customer six-by-five REAL data copied.",
    "88":"One guarded point-range update propagates to every use; no keypad endpoint/overflow behavior proof.",
    "92":"Before-SHA/old-bounds guards and same-point assertions; declared provenance is not original customer qualification.",
    "93":"Cross-request physical span/type/limit conflict candidates, including equivalent endpoint aliases; no binary window merge.",
    "100":"Public managed source binding/format/rect/style readback; no unknown objects or independently measured GUI hotzone.",
    "101":"Existing typed widths/spans/ranges/scaling and configurable touch-frame policy; no new donor capacity database.",
    "107":"Up to 100 classified cells reviewed, constrained by actual profile page/row capacity for generation; no promise of 100-row build.",
    "108":"Uses declared points and established native classes; no scan/qualification of imported unbound private symbols.",
    "131":"Per-cell origin, canonical binding, every page use, limits and requested styles audited; private remainder/prototype identities unsupported.",
    "142":"Native zone page generation for supported public point types; no private symbol/prototype authorization or official compile chain.",
    "144":"Write roles and feedback/status must be separate addresses; readout explicitly means command echo, not PLC feedback proof."}

CONTRACT={
    "spec":"groups[].rows[].columns[] define semantic cells; pages[].groups references reusable groups; points are canonical engine point dictionaries",
    "roles":{"setpoint":"numeric input","command":"numeric input or explicit BOOL action","enable":"BOOL action",
             "feedback":"read-only display on a separate address","status":"BOOL lamp on a separate address","readout":"display/echo; not independent feedback"},
    "styles":"select by window/group/row/column/point/role/kind; part=control|label|both; all=true is explicit; optional expected_matches guards scope",
    "limits":"point, before:[low,high], after:[low,high]; whole-request canonical SHA guard; every native-model point occurrence listed",
    "mapping":"pinned sidecar keeps source declarations/origin IDs separate from engine JSON; source project audit returns actual record SHA/offset identity",
    "capacity":"maximum 100 classified definitions; actual template pages/row slots remain hard bounds, not a 100-row native build promise",
    "dependencies":"existing public engine and its Crypto dependency; no new runtime dependency, private donor, GUI or network access",
    "build":"optional build=true plus new dest; uses engine.build, never compiler/simulator/device I/O",
    "evidence":"typed/layout/source-byte readback only; no private prototype authorization, GUI hotzone, keypad endpoints or actual PLC feedback proof"}


def _input(args,name):
    if (name in args)==(name+"_path" in args):raise ValueError("supply exactly one of "+name+" / "+name+"_path")
    value=args[name] if name in args else engine.load(args[name+"_path"])
    if not isinstance(value,dict):raise ValueError(name+" must be an object")
    return value


def _save(args,result):
    if "build" in args and type(args["build"]) is not bool:raise ValueError("build must be boolean")
    if args.get("build") and "dest" not in args:raise ValueError("build requires a new dest directory")
    if "dest" not in args:return result
    out=Path(args["dest"]).resolve()
    if out.exists():raise ValueError("destination must be a new directory")
    out.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(prefix=".parameter-groups-",dir=out.parent) as temp:
        folder=Path(temp)/"result";folder.mkdir()
        if __package__:from . import review
        else:import review
        reviewed=review.export(dict(request=result["request"],dest=folder/"review"))
        result["review"]=dict(reviewSha256=reviewed["reviewSha256"],reviewDir=str(out/"review"),preview=str(out/"review"/"预览.html"),visibleVerified=False)
        if args.get("build"):
            if not result["audit"]["canBuild"]:raise ValueError("audit failed; no project generated")
            built=engine.build(dict(request=result["request"],dest=folder/"build",template_path=args.get("template_path")))
            result["audit"]=core.audit(result["request"],result["mapping"],result["audit"]["minTouch"],project=built["project"])
            if not result["audit"]["canBuild"]:raise ValueError("native source readback failed")
            result["build"]=dict(built,project=str(out/"build"/"Demo.cmtp"))
        for name,value in (("request.json",result["request"]),("mapping.json",result["mapping"]),("parameter-groups.json",result)):
            (folder/name).write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False),"utf8")
        folder.rename(out)
    result["dest"]=str(out)
    return result


def run(args):
    if not isinstance(args,dict):raise ValueError("arguments must be an object")
    mode=args.get("mode")
    allowed={"catalog":set(),"generate":{"spec","spec_path","dest","build","template_path"},
             "audit":{"request","request_path","mapping","min_touch","project","index"},
             "update":{"request","request_path","mapping","expected_request_sha256","limits","styles","dest","build","template_path"},
             "compare":{"left","right"}}
    if mode not in allowed or set(args)-allowed[mode]-{"mode"}:raise ValueError("unsupported mode or arguments")
    if mode=="catalog":return dict(schema=core.SPEC,inputSchema=SCHEMA,contract=CONTRACT,roles=sorted(core.ROLES),coverage=COVERAGE,
        profiles=[dict(id=p["id"],pages=p["maxPages"],nativeCellRowsPerPage=p["maxRows"],canvas=p["canvas"]) for p in engine.profiles().values()],
        deviceActions=False,limitation="business adapters, not full equivalence to private donors or GUI/PLC acceptance")
    if mode=="compare":
        if not {"left","right"}<=set(args):raise ValueError("compare requires left and right requests")
        return dict(schema=core.SPEC,**core.compare(args["left"],args["right"]),coverage=COVERAGE)
    if mode=="generate":
        request,mapping,audit=core.generate(_input(args,"spec"))
        return _save(args,dict(schema=core.SPEC,request=request,mapping=mapping,audit=audit,coverage=COVERAGE,deviceActions=False))
    q=_input(args,"request");mapping=args.get("mapping")
    if mode=="audit":
        if "index" in args and "project" not in args:raise ValueError("index requires project")
        return dict(schema=core.SPEC,audit=core.audit(q,mapping,args.get("min_touch"),args.get("project"),args.get("index")),coverage=COVERAGE,deviceActions=False)
    if args.get("expected_request_sha256")!=core.digest(q):raise ValueError("request SHA256 guard mismatch")
    if not args.get("limits") and not args.get("styles"):raise ValueError("update requires limits and/or styles")
    request,mapping,changes=core.update(q,mapping,args.get("limits",[]),args.get("styles",[]))
    audit=core.audit(request,mapping)
    if not audit["canBuild"]:raise ValueError("updated request failed audit: "+json.dumps(audit["issues"],ensure_ascii=False))
    return _save(args,dict(schema=core.SPEC,request=request,mapping=mapping,audit=audit,changes=changes,coverage=COVERAGE,deviceActions=False))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("args",help="JSON argument file")
    print(json.dumps(run(engine.load(p.parse_args().args)),ensure_ascii=False,indent=2))
