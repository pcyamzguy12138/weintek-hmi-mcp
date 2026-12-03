# Source: pcyamzguy12138/weintek-hmi-mcp
"""Read committed SQLite snapshots; never infer events from screenshots/models."""
import math
import statistics

if __package__:
    from .cold_acceptance import file,sha,document,module,runtime,stable
else:
    from cold_acceptance import file,sha,document,module,runtime,stable


def snapshot(path):
    return module("field_exports_recipe").database(path)


def compiled_recipes(data,start):
    rr=module("runtime_records");recipes=rr.recipes(data,start)
    for rec in recipes:
        # The shared decoder already byte-compares each full header and all
        # values with the mirror; its intervening framing is not identical.
        pos=rec["recordOffsets"][0]+2+len(rec["name"])+4
        for field in rec["fields"]:
            name,fmt=rr.text(data,pos+7)
            if name!=field["name"] or data[fmt:fmt+3]!=b"\0\x05\0":
                raise ValueError("Unqualified compiled recipe precision/display metadata")
            pos=fmt+7+6*rec["slots"]
    return recipes


def table(db,name):
    if name not in db["tables"]:raise ValueError("Actual SQLite table absent: "+name)
    t=db["tables"][name]
    return t["fields"],[r[1:] for r in t["records"]]


def recipe(db,compiled):
    checks=module("field_exports").Cells(200);unsupported=[]
    if not compiled:return dict(ok=False,unsupported=["No compiled recipe tables"],checkedCells=0)
    expected_names={n for t in compiled for n in (t["name"],t["name"]+".info")}
    checks.check("recipe/table-set",sorted(expected_names),sorted(db["tables"]))
    for t in compiled:
        name=t["name"];names=[f["name"] for f in t["fields"]]
        fields,rows=table(db,name)
        business=names[4:]
        if names[:4]!=["Selection","Count","Command","Result"] or fields not in (names,business):
            unsupported.append(name+": unsupported field layout");continue
        checks.check(name+"/rowids",list(range(1,len(rows)+1)),[r[0] for r in db["tables"][name]["records"]])
        checks.check(name+"/slots",len(t["rows"]),len(rows))
        for i in range(max(len(rows),len(t["rows"]))):
            for j,f in enumerate(fields):
                want=t["rows"][i].get(f) if i<len(t["rows"]) else None
                got=rows[i][j] if i<len(rows) else None
                checks.check(dict(table=name,slot=i+1,field=f),want,got)
        if name+".info" not in db["tables"]:unsupported.append(name+": missing field metadata");continue
        mf,mr=table(db,name+".info")
        required=["ItemName","ItemType","Size","Decimal_PT"]
        if not set(required)<=set(mf):unsupported.append(name+": unknown metadata columns");continue
        checks.check(name+"/metadata-count",len(fields),len(mr))
        for i in range(max(len(fields),len(mr))):
            expected=[fields[i],6,2,0] if i<len(fields) else [None]*4
            actual=[mr[i][mf.index(k)] for k in required] if i<len(mr) else [None]*4
            for j,k in enumerate(required):checks.check(f"{name}/metadata/{i+1}/{k}",expected[j],actual[j])
        extra=set(mf)-set(required)
        if extra:unsupported.append(name+": optional metadata not decoded from CXOB: "+",".join(sorted(extra)))
    result=checks.result()
    return dict(result,ok=result["ok"] and not unsupported,unsupported=unsupported,
                evidence="actual mirrored CXOB UINT16 recipe cells versus committed SQLite slots/common metadata",
                systemColumnsExcluded=any(table(db,t["name"])[0]!=[f["name"] for f in t["fields"]] for t in compiled))


def sampling(db,group):
    fields,rows=table(db,"data");mf,metadata=table(db,"data_format")
    if fields!=["data_index","time@timestamp","data_format_0"] or mf!=["data_format_index","comment","data_type","size"]:
        raise ValueError("Unsupported actual sampling SQLite layout")
    if len(metadata)!=1 or metadata[0][0]!=0 or metadata[0][2:]!=["UINT16",1] or not metadata[0][1]:
        raise ValueError("Sampling channel schema differs from supported UINT16")
    if group["dataType"]!="UINT16" or group.get("channelCount",1)!=1:raise ValueError("Unsupported compiled sampling type")
    rows=sorted(rows,key=lambda x:x[0]);errors=[]
    for i,row in enumerate(rows):
        if (type(row[0]) is not int or type(row[1]) not in (int,float) or not math.isfinite(row[1])
                or type(row[2]) is not int or not 0<=row[2]<=65535):raise ValueError("Malformed actual sample row")
        if i and (row[0]!=rows[i-1][0]+1 or row[1]<=rows[i-1][1]):errors.append("sample indexes/timestamps are not adjacent and increasing")
    if len(rows)<13:errors.append("fewer than 13 actual committed sample rows")
    deltas=[(b[1]-a[1])*1000 for a,b in zip(rows,rows[1:])]
    period=group["periodMs"]
    median=statistics.median(deltas) if deltas else None
    mean=statistics.mean(deltas) if deltas else None
    inside=sum(abs(x-period)<=max(40,.35*period) for x in deltas)
    timed=bool(deltas) and abs(median-period)<=max(15,.10*period) and abs(mean-period)<=max(15,.10*period) and inside>=.9*len(deltas)
    if not timed:errors.append("actual timestamp deltas do not satisfy the compiled period/jitter limits")
    return dict(ok=not errors,problems=errors,rows=len(rows),compiledPeriodMs=period,medianMs=median,meanMs=mean,
                intervals=len(deltas),withinJitterBand=inside,channelMetadata=metadata,
                channelLabelsDecodedFromRuntime=False,firstRow=rows[0] if rows else None,lastRow=rows[-1] if rows else None,
                distinctValues=len({r[2] for r in rows}),physicalStorageVerified=False,
                evidence="actual SQLite time@timestamp deltas, not host screenshot timestamps")


def events(db,compiled,require_recovery=False):
    ef,rows=table(db,"event");df,defs=table(db,"event_log")
    required={"event_index","event_log_index","trigger_time@timestamp","recover_time@timestamp","occurrence_count"}
    if not required<=set(ef) or not {"event_log_index","language1","priority"}<=set(df):raise ValueError("Unsupported event SQLite schema")
    definitions={r[df.index("event_log_index")]:r for r in defs}
    if len(definitions)!=len(defs):raise ValueError("Duplicate native event definition IDs")
    known={(a["message"],a["level"]) for a in compiled};problems=[];observed=[]
    for row in rows:
        r=dict(zip(ef,row));definition=definitions.get(r["event_log_index"])
        if definition is None:raise ValueError("Event refers to a missing definition")
        message,priority=(definition[df.index(k)] for k in ("language1","priority"))
        if (message,priority) not in known:problems.append("event message/priority not in compiled runtime")
        trigger,recover=r["trigger_time@timestamp"],r["recover_time@timestamp"]
        if type(trigger) not in (int,float) or not math.isfinite(trigger):raise ValueError("Invalid actual trigger timestamp")
        if recover is not None and (type(recover) not in (int,float) or not math.isfinite(recover) or recover<trigger):raise ValueError("Invalid actual recovery timestamp")
        if type(r["occurrence_count"]) is not int or r["occurrence_count"]<1:raise ValueError("Invalid actual occurrence count")
        if require_recovery and recover is None:problems.append("event has no committed recovery timestamp")
        observed.append(dict(id=r["event_index"],message=message,priority=priority,triggered=trigger,recovered=recover,occurrences=r["occurrence_count"]))
    if not observed:problems.append("no committed alarm events")
    return dict(ok=not problems,problems=problems,events=observed[:200],eventsTruncated=len(observed)>200,
                count=len(observed),recoveredCount=sum(r["recovered"] is not None for r in observed),
                acknowledgementVerified=False,evidence="actual event/event_log rows joined by event_log_index")


def differences(a,b):
    out=[]
    for name in sorted(a["tables"].keys()|b["tables"].keys()):
        if name.endswith(".info"):continue
        af,ar=table(a,name) if name in a["tables"] else ([],[])
        bf,br=table(b,name) if name in b["tables"] else ([],[])
        if af!=bf:raise ValueError("Recipe export schemas differ; cell-only expected_changes is insufficient")
        for i in range(max(len(ar),len(br))):
            for j,f in enumerate(af):
                x=ar[i][j] if i<len(ar) else None;y=br[i][j] if i<len(br) else None
                if type(x)!=type(y) or x!=y:out.append(dict(table=name,slot=i+1,field=f,before=x,after=y))
    return out


def retained(a,b,kind):
    name="data" if kind=="sampling" else "event"
    key="data_index" if kind=="sampling" else "event_index"
    af,ar=table(a,name);bf,br=table(b,name)
    if af!=bf:return dict(ok=False,reason="history columns changed")
    idx=af.index(key);left={r[idx]:r for r in ar};right={r[idx]:r for r in br}
    if len(left)!=len(ar) or len(right)!=len(br):raise ValueError("Duplicate history keys")
    missing=[]
    for k,old in left.items():
        new=right.get(k)
        if new is None:missing.append(k);continue
        for i,f in enumerate(af):
            if kind=="events" and f=="recover_time@timestamp" and old[i] is None and new[i] is not None:
                trigger=new[af.index("trigger_time@timestamp")]
                if type(new[i]) in (int,float) and math.isfinite(new[i]) and new[i]>=trigger:continue
            if kind=="events" and f=="occurrence_count" and type(new[i]) is int and new[i]>=old[i]:continue
            if type(old[i])!=type(new[i]) or old[i]!=new[i]:missing.append(k);break
    # Definition/channel metadata must survive too, not just data IDs.
    metadata="data_format" if kind=="sampling" else "event_log"
    if table(a,metadata)!=table(b,metadata):missing.append("metadata")
    added=set(right)-set(left)
    appended=bool(added) and bool(left) and all(type(k) is int and k>max(left) for k in added)
    return dict(ok=bool(ar) and not missing and (kind!="sampling" or appended),
                retainedRows=len(left)-sum(k in left for k in missing),missingOrChanged=missing[:200],
                newRows=len(added),scope="private SQLite history retained; no external-media durability claim")


def history(args):
    p,data,devs,pos,meta=runtime(args);path=file(args["path"])
    proofs={str(p):sha(p),str(path):sha(path)};db=snapshot(path)
    if args["kind"]=="sampling":
        if "sampling_group" not in args:raise ValueError("sampling_group required for compiled-period comparison")
        group=module("interaction_sampling")._group(p,sha(p),args["sampling_group"])
        result=sampling(db,group)
    elif args["kind"]=="events":
        rr=module("runtime_records");result=events(db,rr.alarms(data,devs,rr.assets(data)),args.get("require_recovery",False))
    else:raise ValueError("Unknown history kind")
    if "other" in args:
        other=file(args["other"]);proofs[str(other)]=sha(other)
        result["retention"]=retained(db,snapshot(other),args["kind"])
    bound=False
    if "log" in args:
        if args["kind"]!="sampling":raise ValueError("Legacy log binding currently supports sampling only")
        runtime(args,local_only=True)
        log=file(args["log"]);proofs[str(log)]=sha(log);doc=document(log)
        matches=[r for r in doc.get("measurements",[]) if r.get("runtimeSha256")==sha(p) and r.get("databaseSha256")==sha(path)]
        if len(matches)!=1:raise ValueError("Legacy sampling log is not uniquely hash-bound to these actual bytes")
        session=matches[0].get("session",{});cmd=session.get("command",[])
        if (session.get("flag")!="-fs" or session.get("runtimeSha256")!=sha(p) or session.get("runtimeUnchanged") is not True
                or type(session.get("pid")) is not int or type(session.get("started")) not in (int,float)
                or not math.isfinite(session["started"]) or len(cmd)!=4 or cmd[1]!="-fs" or cmd[-1]!="-allinone"):
            raise ValueError("Legacy sample log has no owned offline session identity")
        bound=True
    stable(proofs)
    return dict(ok=bound and result["ok"] and result.get("retention",{"ok":True})["ok"],
                status="legacy-session-bound" if bound else "unbound-sqlite",databaseChecks=result,
                runtimeBehaviorVerified=bound and result["ok"],originVerified=False,files=proofs,guiUsed=False,
                coldEmptyMemoryVerified=False,recordAuthenticityVerified=False,
                note="Actual rows decoded; use an owned-session manifest to prove a launch/worker association")
