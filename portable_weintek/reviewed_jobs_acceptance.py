# Source: pcyamzguy12138/weintek-hmi-mcp
"""Select explicit machine_checks jobs by semantic differences; never invent tests."""
from pathlib import Path

if __package__:
    from . import engine,machine_checks
    from .reviewed_jobs_evidence import document
else:
    import engine,machine_checks
    from reviewed_jobs_evidence import document


def select(diff,jobs,after_view):
    if jobs is None:return dict(status="not-requested",selectedJobs=[],skippedJobs=[],uncovered=diff["items"],unsupported=[],accepted=False)
    if not isinstance(jobs,list) or len(jobs)>128:raise ValueError("jobs must be at most 128 explicit machine_checks cases")
    seen=set()
    for job in jobs:
        engine.keys(job,("id","mode","page"),("control","cases"))
        if not isinstance(job["id"],str) or not job["id"] or job["id"] in seen or job["mode"] not in ("navigate","numeric","switch"):
            raise ValueError("Invalid/duplicate acceptance job")
        if job["mode"]!="navigate" and "control" not in job:raise ValueError("Numeric/switch jobs need an exact control")
        seen.add(job["id"])
    objects={(p["title"],o["key"]):o for p in after_view["pages"] for o in p["objects"]}
    selected=set();uncovered=[];unsupported=[]
    for change in diff["items"]:
        identity=change["identity"];hits=[]
        if identity[0]=="控件":
            _,page,key=identity;obj=objects.get((page,key));fields=set(change.get("fields",[]))
            kind=(obj or {}).get("kind")
            route_change=kind=="换页" or "target" in fields or key=="标题"
            if change["change"]=="removed":unsupported.append(change)
            elif kind in ("数值输入","切换"):
                mode="numeric" if kind=="数值输入" else "switch"
                hits=[j for j in jobs if j["mode"]==mode and j["page"]==page and j.get("control")==key]
                if fields-{"address","device","area","dataType","limits","decimals","writable","engineering"}:
                    unsupported.append(change)
            elif not route_change:unsupported.append(change)
            if route_change:
                # Any path can traverse this navigation change; leave route
                # resolution and actual eligibility to machine_checks.plan.
                hits=list(jobs)
        elif identity[0]=="窗口":hits=list(jobs);unsupported.append(change)
        else:hits=list(jobs);unsupported.append(change)
        selected.update(j["id"] for j in hits)
        if not hits:uncovered.append(change)
    return dict(status="selected" if selected else "no-matching-jobs",selectedJobs=[j for j in jobs if j["id"] in selected],
                skippedJobs=[j["id"] for j in jobs if j["id"] not in selected],uncovered=uncovered,unsupported=unsupported,accepted=False)


def execute(selection,pair,request_path,dest,execute=False,viewer=None,template_path=None):
    report=dict(selection,executed=False,accepted=False,scope="only the explicit selected jobs, not whole-machine/PLC acceptance")
    jobs=selection["selectedJobs"]
    if not jobs:return report
    if not request_path:
        report.update(status="missing-matching-request",reason="machine_checks requires the final source's matching request");return report
    args=dict(mode="plan",request_path=str(request_path),project=pair["project"],runtime=pair["runtime"],
              compile_receipt=pair["receipt"],jobs=jobs)
    if template_path:args["template_path"]=template_path
    try:plan=machine_checks.run(args)
    except (ValueError,KeyError,OSError) as exc:
        report.update(status="unsupported-plan",reason=str(exc));return report
    report["plan"]=plan
    if not execute:report["status"]="planned-not-executed";return report
    args.update(mode="run",dest=str(dest))
    if viewer:args["viewer"]=viewer
    actual=machine_checks.run(args);report.update(executed=True,actual=actual,status="failed")
    if any(actual.get("pair",{}).get(k)!=pair[k] for k in ("sourceSha256","runtimeSha256")):
        raise ValueError("Acceptance report belongs to another source/runtime pair")
    results=actual.get("results",[])
    complete=actual.get("executed") is True and actual.get("ok") is True and len(results)==len(jobs)
    if actual.get("jobs")!=plan.get("jobs"):raise ValueError("Executed acceptance job contracts differ from the pinned plan")
    contracts={row["id"]:row["contract"] for row in plan["jobs"]}
    if {r.get("id") for r in results}!={j["id"] for j in jobs}:complete=False
    for row in results:
        if row.get("contract")!=contracts.get(row.get("id")):raise ValueError("Acceptance result contract differs from the selected job")
        receipt=Path(row["receipt"]);value,digest=document(receipt)
        if digest!=row["receiptSha256"] or value.get("runtimeSha256")!=pair["runtimeSha256"] or value.get("ok") is not True or row.get("ok") is not True:
            raise ValueError("Acceptance case receipt is stale, foreign or failed")
    report["selectedJobsPassed"]=complete
    report["accepted"]=complete and not selection["uncovered"] and not selection["unsupported"]
    report["status"]="accepted-selected-scope" if report["accepted"] else "partial" if complete else "failed"
    return report
