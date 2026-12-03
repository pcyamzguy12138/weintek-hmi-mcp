# Source: pcyamzguy12138/weintek-hmi-mcp
"""Guarded public source records: model/candidates/plan/apply, never global writes.

run(args), SCHEMA. Address counts are LOGICAL objects (a bit writer's read and
write CStrings are changed together). Device, area, data type and source pin
are mandatory; changing those binding types is deliberately unsupported.
String counts include only indexed text/font fields, never address/macro blobs.
Profile operations reuse record_profile guards/patch/readback. Existing
control/texts/macro operations delegate to source_transaction. All input edits
are planned against ONE source, then jointly checked before atomic publication.
No GUI/compiler/device operation or dependency on an installation/customer path.
"""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

if __package__:
    from . import engine,native,source_transaction
    from . import record_transaction_model as models,record_transaction_ops as ops
else:
    import engine,native,source_transaction
    import record_transaction_model as models,record_transaction_ops as ops

TEXT=dict(type="string",minLength=1)
SHA=dict(type="string",pattern="^[a-f0-9]{64}$")
BINDING=dict(type="object",required=["device","area","address","dataType"],additionalProperties=False,
    properties=dict(device=TEXT,area=dict(enum=["LB","LW","0x","1x","3x","4x"]),
        address=dict(type="integer",minimum=0,maximum=65535),dataType=dict(enum=["BOOL","UINT16","INT16","UINT32","INT32","FLOAT32"])))
OPERATIONS={
    "address":dict(type="object",required=["op","before","after","expected_count"],additionalProperties=False,
        properties=dict(op=dict(const="address"),before=BINDING,
            after=dict(type="object",required=["address"],additionalProperties=False,properties=dict(address=dict(type="integer",minimum=0,maximum=65535))),
            expected_count=dict(type="integer",minimum=1),selector=dict(type="object",additionalProperties=False,properties=dict(window=TEXT,control=TEXT)),
            record_guards=dict(type="array",items=dict(type="object")))),
    "string":dict(type="object",required=["op","before","after","expected_count"],additionalProperties=False,
        properties=dict(op=dict(const="string"),before=dict(type="string"),after=dict(type="string"),expected_count=dict(type="integer",minimum=1),
            selector=dict(type="object",additionalProperties=False,properties=dict(window=TEXT,control=TEXT,field=dict(type="integer",minimum=0),role=dict(enum=["text","font"]))))),
    "profile":dict(type="object",required=["op","kind","guard","value"],additionalProperties=False,
        properties=dict(op=dict(const="profile"),kind=dict(enum=["text","palette","navigation"]),term=TEXT,guard=dict(type="object"),value={})),
}
GUARD=dict(type="object",required=["count","index","recordSha256"],additionalProperties=False,
    properties=dict(count=dict(type="integer",minimum=1),index=dict(type="integer",minimum=0),recordSha256=SHA))
OPERATIONS["profile"]["properties"]["guard"]=GUARD
for name,required,properties in (
    ("control",["change"],dict(change=dict(type="object"),record_sha256=SHA)),
    ("texts",["before","after","count"],dict(before=TEXT,after=dict(type="string"),count=dict(type="integer",minimum=1),window=TEXT)),
    ("macro",["name","before","after","count","body_sha256"],dict(name=TEXT,before=TEXT,after=dict(type="string"),
        count=dict(type="integer",minimum=1),body_sha256=SHA))):
    OPERATIONS[name]=dict(type="object",required=["op",*required],additionalProperties=False,
                         properties=dict(op=dict(const=name),**properties))
SCHEMA=dict(type="object",required=["mode","project"],additionalProperties=False,properties=dict(
    mode=dict(enum=["model","candidates","plan","apply"]),project=TEXT,index=TEXT,expected_sha256=SHA,
    kind=dict(enum=["address","string","text","palette","navigation"]),term=dict(type="string"),
    offset=dict(type="integer",minimum=0),limit=dict(type="integer",minimum=1,maximum=1000),dest=TEXT,
    operations=dict(type="array",minItems=1,maxItems=128,items=dict(oneOf=list(OPERATIONS.values())))))
MODE_FIELDS={"model":("index","expected_sha256","offset","limit"),
    "candidates":("index","expected_sha256","kind","term","offset","limit"),
    "plan":("index","expected_sha256","operations"),"apply":("index","expected_sha256","operations","dest")}
MODE_REQUIRED={"model":(),"candidates":("kind",),"plan":("expected_sha256","operations"),
               "apply":("expected_sha256","operations","dest")}
SCHEMA["oneOf"]=[dict(type="object",required=["mode","project",*MODE_REQUIRED[mode]],additionalProperties=False,
    properties=dict({k:SCHEMA["properties"][k] for k in ("project",*fields)},mode=dict(const=mode))) for mode,fields in MODE_FIELDS.items()]
SCHEMA["allOf"]=[
    {"if":{"properties":{"mode":{"enum":["plan","apply"]}}},"then":{"required":["expected_sha256","operations"]}},
    {"if":{"properties":{"mode":{"const":"apply"}}},"then":{"required":["dest"]}},
    {"if":{"properties":{"mode":{"const":"candidates"}}},"then":{"required":["kind"]}}]
LIMITATIONS=["Writes to typed bindings/text/font fields require a matching public layout index.",
    "Only direct existing bindings on source types 23/25/29/30 are qualified; tags, indexes and unknown records are refused.",
    "Address replacement changes only the integer address, not device/area/data type; bit read/write fields are one logical match.",
    "Object address edits do not implicitly rebind macro operands, recipe addresses or sampling groups.",
    "Length-prefix recognition alone is read-only; macro/address/unknown strings cannot bypass typed binding guards.",
    "Overlapping writes, no-ops, unqualified profiles and stale counts/pins are refused.",
    "Delegated control/texts/macro changes cannot overlap low-level objects; profile+delegated composition is not qualified.",
    "Structural readback is not official compilation, offline simulation or field acceptance."]
EXAMPLES={
    "address":dict(mode="plan",project="input.cmtp",index="layout-index.json",expected_sha256="<source SHA256>",
        operations=[dict(op="address",before=dict(device="Local HMI",area="LB",address=100,dataType="BOOL"),
            after=dict(address=110),expected_count=1)]),
    "mixed":dict(mode="apply",project="input.cmtp",index="layout-index.json",expected_sha256="<source SHA256>",dest="new-result",
        operations=[dict(op="string",before="Old",after="New caption",expected_count=1,selector=dict(window="HOME",control="caption",field=12)),
            dict(op="profile",kind="palette",term="LB-100",guard=dict(count=1,index=0,recordSha256="<guard from candidates>"),value=8)]),
}


def delegated_keys(model,operations):
    touched=set()
    if operations and model["view"] is None:raise ValueError("Existing source transactions require a matching index")
    for op in operations:
        if op["op"]=="control":
            c=op["change"];touched.add((c["window"],c["control"]))
        elif op["op"]=="texts":
            touched.update((r["window"],r["control"]) for r in model["records"] if r["object"].get("kind")=="文本"
                           and r["object"].get("text")==op["before"] and r["window"]==op.get("window",r["window"]))
    return touched


def run(args):
    if not isinstance(args,dict):raise ValueError("args must be an object")
    mode=args.get("mode")
    if mode not in MODE_FIELDS:raise ValueError("mode: model/candidates/plan/apply")
    engine.keys(args,("mode","project",*MODE_REQUIRED[mode]),MODE_FIELDS[mode])
    if mode in ("plan","apply") and not {"expected_sha256","operations"}<=set(args):raise ValueError("Source SHA256 and explicit operations are mandatory")
    model=models.load(args)
    if mode in ("model","candidates"):
        start,limit=args.get("offset",0),args.get("limit",100)
        if type(start) is not int or start<0 or type(limit) is not int or not 1<=limit<=1000:raise ValueError("Invalid result pagination")
        if mode=="model":items=[models.public_record(r) for r in model["records"]]
        else:items=models.candidates(model,args["kind"],args.get("term"))
        models.unchanged(model)
        report=dict(ok=True,sourceSha256=model["pin"],total=len(items),items=items[start:start+limit],
            nextOffset=start+limit if len(items)>start+limit else None,unsupported=model["unsupported"],limitations=LIMITATIONS,
            scope="indexed managed objects + signature-qualified profiles; not a complete CMTP object decoder",
            compiled=False,deviceActions=False)
        if mode=="model":
            report["nativeTables"]={k:model["view"][k] for k in ("devices","recipes","macros","alarms","sampling")} if model["view"] else None
            report["profileCandidates"]={k:models.candidates(model,k)[start:start+limit] for k in ("palette","navigation")}
        return report
    dest=None
    if mode=="apply":
        if "dest" not in args:raise ValueError("apply requires a new destination")
        dest=Path(args["dest"]).absolute()
        if dest.exists() or dest.is_symlink() or model["path"].is_relative_to(dest.resolve()):raise ValueError("Use a new independent output directory")
        dest.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=dest.parent if dest else None,prefix="public-record-transaction-") as temporary:
        temp=Path(temporary)
        patches,checks,managed=ops.plan(model,args["operations"],temp)
        lowkeys={tuple(c["key"]) for c in checks if "key" in c}
        if lowkeys&delegated_keys(model,managed):raise ValueError("Delegated and low-level changes overlap the same object")
        if managed and any(c["op"]=="profile" for c in checks):raise ValueError("Profile plus delegated transaction composition is not qualified")
        payload=native.splice(model["body"],patches);result=native.encode(model["header"],payload)
        manifest=ops.update_index(model,patches,result)
        work=temp/"stage";work.mkdir();project=work/"Demo.cmtp";project.write_bytes(result)
        index=work/"layout-index.json"
        if manifest is not None:index.write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding="utf8")
        staged=models.load(dict(project=str(project),**({"index":str(index)} if manifest is not None else {})))
        if staged["body"]!=payload:raise ValueError("Encoded payload differs from the exact planned edit union")
        delegated=None
        if managed:
            delegated=source_transaction.run(dict(project=str(project),index=str(index),expected_sha256=staged["pin"],
                operations=managed,dest=str(temp/"delegated")))
            project=Path(delegated["project"]);index=project.with_name("layout-index.json")
        final=models.load(dict(project=str(project),**({"index":str(index)} if manifest is not None else {})))
        readback=ops.verify(model,final,patches,checks)
        # A delegated edit may not silently alter a previously patched object.
        stage_records={(r["window"],r["control"]):r["raw"] for r in staged["records"]}
        final_records={(r["window"],r["control"]):r["raw"] for r in final["records"]}
        if any(stage_records[k]!=final_records.get(k) for k in lowkeys):raise ValueError("Delegated transaction changed a low-level record")
        models.unchanged(model)
        report=dict(ok=True,sourceSha256=model["pin"],resultSha256=final["pin"],operations=len(args["operations"]),
            patchFields=len(patches),payloadGrowth=len(final["body"])-len(model["body"]),jointReadback=readback,
            delegated={k:v for k,v in delegated.items() if k!="project"} if delegated else None,
            sourceUnchanged=True,indexUnchanged=True,plannedOnly=dest is None,
            unsupported=model["unsupported"],compiled=False,deviceActions=False,fieldVerified=False)
        if dest:
            out=temp/"published";out.mkdir();(out/"Demo.cmtp").write_bytes(final["raw"])
            if final["manifest"] is not None:
                (out/"layout-index.json").write_text(json.dumps(final["manifest"],ensure_ascii=False,indent=2),encoding="utf8")
            # No artifact escapes staging until all operations and pins pass.
            (out/"transaction.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
            models.unchanged(model);out.rename(dest)
            report.update(project=str(dest/"Demo.cmtp"),receipt=str(dest/"transaction.json"))
        return report
