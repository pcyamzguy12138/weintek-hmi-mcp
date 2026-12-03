# Source: pcyamzguy12138/weintek-hmi-mcp
"""Reusable source-pinned revision jobs; no device or existing-window actions.

SCHEMA/run modes: properties, capture-properties, preflight, pair, prepare,
commit, compare-control. GUI-producing calls require execute=true; default is
non-GUI. This module composes record_transaction/editor_ops/vendor/
machine_checks; it does not implement another compiler, editor or test engine.
Property evidence validates a local receipt contract, not a digital signature.
No jobs => explicitly NOT offline accepted. All machine acceptance is limited
to the provided selected cases, never field/production acceptance.
"""
import json
from pathlib import Path
import tarfile

if __package__:
    from . import engine,native,file_audit_core as files,record_transaction,vendor,editor_ops,project_ops,interaction
    from . import reviewed_jobs_evidence as evidence,reviewed_jobs_acceptance as acceptance
else:
    import engine,native,file_audit_core as files,record_transaction,vendor,editor_ops,project_ops,interaction
    import reviewed_jobs_evidence as evidence,reviewed_jobs_acceptance as acceptance

TEXT=dict(type="string",minLength=1);SHA=dict(type="string",pattern="^[a-f0-9]{64}$")
TARGET=dict(type="object",required=["window","page","object_id"],additionalProperties=False,
    properties=dict(window=dict(type="integer",minimum=0),page=TEXT,object_id=TEXT,control=TEXT,kind=TEXT,
        input_enabled=dict(type="boolean"),target_window=dict(type="integer",minimum=0),
        property_expectations=dict(type="object"),tab=dict(type="integer",minimum=0)))
PIN=dict(type="object",required=["path","sha256"],additionalProperties=False,properties=dict(path=TEXT,sha256=SHA))
JOB=dict(type="object",required=["id","mode","page"],additionalProperties=False,
    properties=dict(id=TEXT,mode=dict(enum=["navigate","numeric","switch"]),page=TEXT,control=TEXT,cases=dict(type="array")))
PROPERTIES=dict(project=TEXT,expected_sha256=SHA,index=TEXT,targets=dict(type="array",minItems=1,maxItems=128,items=TARGET),
    receipts=dict(type="array",items=PIN),pair_root=TEXT,dest=TEXT,execute=dict(type="boolean",default=False),
    executable_path=TEXT,viewer=TEXT,template_path=TEXT,operations=record_transaction.SCHEMA["properties"]["operations"],
    after_request_path=TEXT,jobs=dict(type="array",maxItems=128,items=JOB),job=TEXT,expected_job_sha256=SHA,
    confirmed_result_sha256=SHA,before_project=TEXT,before_expected_sha256=SHA,before_index=TEXT,
    after_project=TEXT,after_expected_sha256=SHA,after_index=TEXT,window=TEXT,control=TEXT)
FIELDS={
    "properties":(("project","expected_sha256","targets"),("index","receipts")),
    "capture-properties":(("project","expected_sha256","targets"),("index","dest","execute","executable_path")),
    "pair":(("project","expected_sha256","pair_root"),("index",)),
    "preflight":(("project","expected_sha256"),("index","pair_root","targets","receipts")),
    "prepare":(("project","expected_sha256","operations","dest"),("index","after_request_path","jobs","pair_root","targets","receipts")),
    "commit":(("job","expected_job_sha256","confirmed_result_sha256","dest"),("execute","executable_path","viewer","template_path","jobs","targets","receipts")),
    "compare-control":(("before_project","before_expected_sha256","after_project","after_expected_sha256","window","control"),
                       ("before_index","after_index","execute","dest","executable_path")),
}
SCHEMA=dict(type="object",oneOf=[dict(type="object",required=["mode",*required],additionalProperties=False,
    properties=dict({k:PROPERTIES[k] for k in (*required,*optional)},mode=dict(const=mode))) for mode,(required,optional) in FIELDS.items()])
LIMITATIONS=["No field-device/PLC operations; execute is false unless explicitly enabled.",
    "Source-aware target/revision modes require the matching public layout index; standalone pair discovery does not.",
    "Official compilation and capture use new owned copies/processes through existing public interfaces.",
    "Missing receipts, jobs or a matching final request remain unverified/partial, never automatic passes.",
    "Basic numeric property receipts prove requested identity/device/input mode, not format, limits, scaling or permissions.",
    "No universal navigation-property field is guessed; native target and explicit raw property expectations are reported separately.",
    "Window proof means activated window identity, not a universal window-settings dialog decoder.",
    "Offline selection is conservative and covers only supplied navigate/numeric/switch cases; other differences remain unsupported.",
    "compare-control compiles TWO entire projects separately; it does not compile an extracted object or prove screenshot equivalence."]
EXAMPLES={
    "preflight":dict(mode="preflight",project="Demo.cmtp",expected_sha256="<source SHA256>",pair_root="existing-builds"),
    "properties":dict(mode="properties",project="Demo.cmtp",expected_sha256="<source SHA256>",targets=[
        dict(window=10,page="HOME",control="Speed.数值输入",object_id="NE_2",kind="数值输入",input_enabled=True)],
        receipts=[dict(path="property-job/editor-operation.json",sha256="<receipt SHA256>")]),
    "commit":dict(mode="commit",job="proposal/job.json",expected_job_sha256="<job SHA256>",
        confirmed_result_sha256="<expectedResultSha256 from prepare>",dest="new-delivery",execute=False),
}


def new_folder(path):
    path=Path(path).absolute()
    if path.exists() or path.is_symlink():raise ValueError("Job output must be a new directory")
    path.mkdir(parents=True,exist_ok=False)
    return path.resolve()


def save(folder,name,value):
    path=folder/name
    with path.open("x",encoding="utf8") as stream:json.dump(value,stream,ensure_ascii=False,indent=2,allow_nan=False)
    return dict(path=str(path),sha256=files.sha(path))


def preflight(args):
    source_path=Path(args["project"]).resolve(strict=True)
    if files.sha(source_path)!=args["expected_sha256"]:raise ValueError("Preflight source SHA256 differs")
    try:
        project,index,view=evidence.source(args)
        layout=project_ops.layout_check(dict(project=str(project),index=str(index)))
    except (ValueError,KeyError,OSError) as exc:
        return dict(ok=True,status="partial",sourceSha256=args["expected_sha256"],layout=dict(ok=False,status="unsupported",reason=str(exc)),
            compilePair=evidence.pairs(source_path,args["expected_sha256"],args.get("pair_root")),
            properties=dict(allTargetsVerified=False,fullyProven=False,status="unsupported-source-adapter",results=[]),
            offlineAccepted=False,fieldVerified=False,deviceActions=False)
    pair=evidence.pairs(project,view["sourceSha256"],args.get("pair_root"))
    properties=evidence.properties(project,view["sourceSha256"],view,args["targets"],args.get("receipts")) if args.get("targets") else dict(allTargetsVerified=False,fullyProven=False,results=[],status="not-provided")
    if files.sha(project)!=view["sourceSha256"]:raise ValueError("Preflight source changed")
    complete=layout["ok"] and pair["verified"] and properties["allTargetsVerified"] and properties["fullyProven"]
    return dict(ok=True,status="ready-evidence-scope" if complete else "partial",sourceSha256=view["sourceSha256"],layout=layout,
                compilePair=pair,properties=properties,offlineAccepted=False,fieldVerified=False,deviceActions=False)


def capture(args):
    project,index,view=evidence.source(args);targets=evidence.targets(view,args["targets"])
    if args.get("execute",False) is not True:
        return dict(ok=True,status="planned-not-executed",executed=False,sourceSha256=view["sourceSha256"],targets=args["targets"],officialPropertiesVerified=False)
    if "dest" not in args:raise ValueError("Capture execution requires a new destination")
    folder=new_folder(args["dest"]);receipts=[]
    for i,target in enumerate(targets):
        spec=target["spec"];options=dict(window_id=spec["window"],object_id=spec["object_id"])
        if "tab" in spec:options["property_tab_index"]=spec["tab"]
        params=dict(mode="properties",project=str(project),expected_source_sha256=view["sourceSha256"],dest=str(folder/f"object-{i:03d}"),options=options)
        if args.get("executable_path"):params["executable_path"]=args["executable_path"]
        result=editor_ops.run(params)
        if result.get("ok") is not True:raise ValueError("Official property capture failed: "+str(result.get("error")))
        receipts.append(dict(path=result["receipt"],sha256=files.sha(Path(result["receipt"]))))
    checked=evidence.properties(project,view["sourceSha256"],view,args["targets"],receipts)
    report=dict(ok=True,status="verified-requested-fields" if checked["fullyProven"] else "partial",executed=True,
                sourceSha256=view["sourceSha256"],properties=checked,receipts=receipts,fieldVerified=False,deviceActions=False)
    proof=save(folder,"properties.json",report);report.update(receipt=proof["path"],receiptSha256=proof["sha256"])
    return report


def prepare(args):
    project,index,view=evidence.source(args)
    initial=preflight({k:v for k,v in args.items() if k in {"project","expected_sha256","index","pair_root","targets","receipts"}})
    plan=record_transaction.run(dict(mode="plan",project=str(project),index=str(index),expected_sha256=view["sourceSha256"],operations=args["operations"]))
    request=None
    if args.get("after_request_path"):
        path=Path(args["after_request_path"]).resolve(strict=True);_,pin=evidence.document(path)
        request=dict(path=str(path),sha256=pin)
    folder=new_folder(args["dest"])
    job=dict(schema="public-reviewed-job/1",baseline=dict(project=str(project),index=str(index),sourceSha256=view["sourceSha256"],indexSha256=files.sha(index)),
        operations=args["operations"],expectedResultSha256=plan["resultSha256"],plan=plan,preflight=initial,
        afterRequest=request,jobs=args.get("jobs"),compiled=False,offlineAccepted=False,fieldVerified=False,deviceActions=False)
    proof=save(folder,"job.json",job)
    return dict(ok=True,status="prepared-not-committed",job=proof["path"],jobSha256=proof["sha256"],
                sourceSha256=view["sourceSha256"],expectedResultSha256=job["expectedResultSha256"],preflight=initial,
                compiled=False,offlineAccepted=False,limitations=LIMITATIONS)


def compiled(project,dest,executable=None):
    arguments=dict(project=str(project),dest=str(dest))
    if executable:arguments["executable_path"]=executable
    result=vendor.compile_project(arguments)
    if result.get("ok") is not True:return result
    if __package__:from . import handoff
    else:import handoff
    proof=handoff.compile_pair(result["project"],result["runtime"],result["receipt"])
    if any(result.get(k)!=proof[k] for k in ("sourceSha256","runtimeSha256","errors")):
        raise ValueError("Compiler returned fields inconsistent with its actual receipt/files")
    if files.sha(Path(project))!=result["sourceSha256"]:raise ValueError("Compiler input pin changed")
    return result


def commit(args):
    path=Path(args["job"]).resolve(strict=True);job,pin=evidence.document(path)
    if pin!=args["expected_job_sha256"] or job.get("schema")!="public-reviewed-job/1":raise ValueError("Reviewed job fingerprint/schema differs")
    if args["confirmed_result_sha256"]!=job["expectedResultSha256"]:raise ValueError("Expected result was not explicitly confirmed")
    baseline=job["baseline"];project=Path(baseline["project"]);index=Path(baseline["index"])
    if files.sha(project)!=baseline["sourceSha256"] or files.sha(index)!=baseline["indexSha256"]:raise ValueError("Reviewed source/index changed")
    request=job.get("afterRequest")
    if request and files.sha(Path(request["path"]))!=request["sha256"]:raise ValueError("Final request changed after review")
    folder=new_folder(args["dest"])
    report=dict(schema="public-reviewed-job-result/1",ok=False,complete=False,status="failed",jobSha256=pin,sourceSha256=baseline["sourceSha256"],
                compiled=False,offlineAccepted=False,finalPropertiesVerified=False,fieldVerified=False,deviceActions=False,stages={})
    try:
        result=record_transaction.run(dict(mode="apply",project=str(project),index=str(index),expected_sha256=baseline["sourceSha256"],operations=job["operations"],dest=str(folder/"modified")))
        report["stages"]["transaction"]=result
        if result["resultSha256"]!=job["expectedResultSha256"]:raise ValueError("Committed result differs from the confirmed plan")
        after=Path(result["project"]);after_index=after.with_name("layout-index.json");after_index_pin=files.sha(after_index)
        _,_,view=evidence.source(dict(project=str(after),index=str(after_index),expected_sha256=result["resultSha256"]))
        diff=evidence.difference(project,after,index,after_index);report["difference"]=diff
        selection=acceptance.select(diff,args.get("jobs",job.get("jobs")),view);report["acceptance"]=selection
        report.update(ok=True,status="modified-not-compiled",project=str(after),resultSha256=result["resultSha256"])
        if args.get("targets"):
            props=evidence.properties(after,result["resultSha256"],view,args["targets"],args.get("receipts"))
            report["properties"]=props;report["finalPropertiesVerified"]=props["fullyProven"]
        if args.get("execute",False) is True:
            pair=compiled(after,folder/"compiled",args.get("executable_path"));report["stages"]["compile"]=pair
            if pair.get("ok") is not True:report.update(ok=False,status="compile-failed")
            else:
                if pair["sourceSha256"]!=result["resultSha256"]:raise ValueError("Compiler did not compile the confirmed modified source")
                compile_receipt_pin=files.sha(Path(pair["receipt"]))
                report.update(compiled=True,status="partial",runtime=pair["runtime"],runtimeSha256=pair["runtimeSha256"],warnings=pair.get("warnings"))
                accepted=acceptance.execute(selection,pair,request["path"] if request else None,folder/"offline",execute=True,
                    viewer=args.get("viewer"),template_path=args.get("template_path"))
                report["acceptance"]=accepted;report["offlineAccepted"]=accepted["accepted"]
                if accepted["accepted"] and report["finalPropertiesVerified"]:report.update(status="complete-requested-scope",complete=True)
                if (files.sha(Path(pair["project"]))!=pair["sourceSha256"] or files.sha(Path(pair["runtime"]))!=pair["runtimeSha256"]
                        or files.sha(Path(pair["receipt"]))!=compile_receipt_pin):raise ValueError("Compiled artifacts changed during the reviewed job")
        if files.sha(after)!=result["resultSha256"] or files.sha(after_index)!=after_index_pin:
            raise ValueError("Modified source/index changed during the reviewed job")
        if files.sha(project)!=baseline["sourceSha256"] or files.sha(index)!=baseline["indexSha256"] or files.sha(path)!=pin:
            raise ValueError("Reviewed inputs changed during commit")
    except Exception as exc:report.update(ok=False,complete=False,offlineAccepted=False,status="failed",error=f"{type(exc).__name__}: {exc}")
    report["limitations"]=LIMITATIONS;proof=save(folder,"job-result.json",report)
    report.update(receipt=proof["path"],receiptSha256=proof["sha256"])
    return report


def compare_control(args):
    before,bi,bv=evidence.source(args,"before_");after,ai,av=evidence.source(args,"after_")
    def target(view):
        matches=[(p,o) for p in view["pages"] if p["title"]==args["window"] for o in p["objects"] if o["key"]==args["control"]]
        if len(matches)!=1:raise ValueError("Same-name control must uniquely exist in both source versions")
        p,o=matches[0];return dict(window=p["id"],page=p["title"],**o)
    a,b=target(bv),target(av)
    report=dict(ok=True,status="planned-not-executed",before=a,after=b,executed=False,compiled=False,
                beforeSha256=bv["sourceSha256"],afterSha256=av["sourceSha256"],scope=LIMITATIONS[-1],fieldVerified=False,deviceActions=False)
    if args.get("execute",False) is not True:return report
    if "dest" not in args:raise ValueError("Separate compilation needs a new destination")
    folder=new_folder(args["dest"]);results=[]
    for name,project,obj in (("before",before,a),("after",after,b)):
        try:pair=compiled(project,folder/name,args.get("executable_path"))
        except Exception as exc:pair=dict(ok=False,error=f"{type(exc).__name__}: {exc}")
        row=dict(version=name,compile=pair,runtimeControlVerified=False)
        results.append(row)
        if pair.get("ok") is not True:break
        try:
            windows,_=interaction.decoded(pair["runtime"],pair["runtimeSha256"])
            actual=interaction.control(windows,dict(window=obj["window"],rect=obj["rect"]),{obj["kind"]})
            for key in ("device","area","address","dataType","decimals","limits","target","writable","engineering"):
                if key in obj and actual.get(key)!=obj[key]:raise ValueError("Runtime control differs: "+key)
            if obj["kind"]=="文本" and (not actual.get("textStates") or actual["textStates"][0].get("text")!=obj["text"]):
                raise ValueError("Runtime text differs from the selected source control")
            row.update(runtimeControlVerified=True,runtimeControl=actual)
        except (ValueError,KeyError,OSError,tarfile.TarError) as exc:row["unproven"]=str(exc)
    report.update(executed=True,results=results,compiled=len(results)==2 and all(r["compile"].get("ok") is True for r in results),
                  status="partial",offlineAccepted=False)
    report["ok"]=report["compiled"]
    if (files.sha(before)!=bv["sourceSha256"] or files.sha(after)!=av["sourceSha256"]
            or files.sha(bi)!=bv["indexSha256"] or files.sha(ai)!=av["indexSha256"]):raise ValueError("Comparison sources/indexes changed")
    proof=save(folder,"control-comparison.json",report);report.update(receipt=proof["path"],receiptSha256=proof["sha256"])
    return report


def run(args):
    if not isinstance(args,dict) or args.get("mode") not in FIELDS:raise ValueError("Unsupported reviewed job mode")
    mode=args["mode"];required,optional=FIELDS[mode];engine.keys(args,("mode",*required),optional)
    if "execute" in args and type(args["execute"]) is not bool:raise ValueError("execute must be boolean")
    if mode=="prepare":return prepare(args)
    if mode=="commit":return commit(args)
    if mode=="compare-control":return compare_control(args)
    if mode=="capture-properties":return capture(args)
    if mode=="preflight":return preflight(args)
    if mode=="pair":
        project=Path(args["project"]).resolve(strict=True)
        return evidence.pairs(project,args["expected_sha256"],args["pair_root"])
    project,index,view=evidence.source(args)
    result=evidence.properties(project,view["sourceSha256"],view,args["targets"],args.get("receipts"))
    return dict(ok=True,status="verified-requested-fields" if result["fullyProven"] else "partial",sourceSha256=view["sourceSha256"],properties=result,
                fieldVerified=False,deviceActions=False,limitations=LIMITATIONS)
