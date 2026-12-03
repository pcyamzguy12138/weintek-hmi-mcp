# Source: pcyamzguy12138/weintek-hmi-mcp
"""Read actual vendor exports, distinguish origin records, revise pinned sampling.

SCHEMA/run are the public API. No GUI, compilation or editable review Excel.
No checksum or caller-written receipt can authenticate official production.
"""
import copy
import importlib
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory


def module(name):
    return importlib.import_module((__package__+"." if __package__ else "")+name)


def file(path):
    return module("field_exports").file(path)


def sha(path):
    return module("field_exports").digest(path)


def document(path):
    return module("field_exports").document(path)


def stable(proofs):
    module("field_exports").unchanged(proofs)


def save(path,obj):
    with Path(path).open("x",encoding="utf-8") as f:json.dump(obj,f,ensure_ascii=False,indent=2,allow_nan=False)


def source(args):
    features=module("feature_revisions")
    p,idx,view,proofs=features.managed(args)
    pin=args.get("expected_source_sha256")
    if pin is not None and sha(p)!=pin.lower():raise ValueError("Source fingerprint differs; nothing written")
    return p,idx,view,proofs


def verify(args):
    p,idx,view,proofs=source(args)
    export=file(args["export_path"]);proofs[str(export)]=sha(export)
    tables=module("export_lineage_tables")
    parsed=tables.read(args["kind"],export,args.get("table"))
    comparison=tables.against(args["kind"],parsed,view,p,args.get("table"),args.get("limit",100))
    lineage=module("export_lineage_receipts").check(args["kind"],p,export,args.get("receipt_path"),args.get("trusted_producer_sha256"))
    proofs.update(lineage["files"])
    stable(proofs)
    return dict(comparison,sourceSha256=sha(p),exportSha256=sha(export),format=parsed["format"],
                lineage=lineage,files=proofs,sourceUnchanged=True,
                independentOfficialExportVerified=False,
                note="Content/schema coverage and production provenance are separate; no trigger/history/GUI behavior is inferred")


def compare_exports(args):
    a,b=file(args["export_path"]),file(args["other"])
    if a.samefile(b):raise ValueError("Two independent export files are required")
    common={k:args[k] for k in ("kind","project","index","table","limit","trusted_producer_sha256") if k in args}
    left=verify(dict(common,export_path=str(a),**({"receipt_path":args["receipt_path"]} if "receipt_path" in args else {})))
    right_args=dict(common,project=args.get("other_project",args["project"]),export_path=str(b))
    if "other_project" in args and args["other_project"]!=args["project"]:right_args.pop("index",None)
    if "other_index" in args:right_args["index"]=args["other_index"]
    if "other_receipt_path" in args:right_args["receipt_path"]=args["other_receipt_path"]
    right=verify(right_args)
    parser=module("export_lineage_tables");pa=parser.read(args["kind"],a,args.get("table"));pb=parser.read(args["kind"],b,args.get("table"))
    if pa["format"]==pb["format"]=="recipe-sqlite":
        cells=module("field_exports_recipe").compare_tables(pa["database"],pb["database"],pa["table"],None,args.get("limit",100))
    else:
        if "raw" not in pa or "raw" not in pb:raise ValueError("Select comparable stored-table export formats")
        check=module("field_exports").Cells(args.get("limit",100))
        module("field_exports_recipe").compare_rows(check,"export-cells",pa["raw"],pb["raw"]);cells=check.result()
    proofs=dict(left["files"])
    for path,pin in right["files"].items():
        if path in proofs and proofs[path]!=pin:raise ValueError("Shared evidence changed between the two export checks")
        proofs[path]=pin
    stable(proofs)
    jobs=[r["lineage"] for r in (left,right)]
    distinct_jobs=all(j.get("observationRecordVerified") for j in jobs) and len({
        (j["process"]["pid"],j["process"]["started"],j["exportedAt"]) for j in jobs})==2
    return dict(ok=left["ok"] and right["ok"] and cells["ok"],sourceComparisons=[left,right],cellComparison=cells,
                allComparedCellsMatch=cells["ok"],mappedNativeFieldsMatch=left["contentMatch"] and right["contentMatch"],
                independentFiles=True,sameSourceBytes=left["sourceSha256"]==right["sourceSha256"],
                independentExportJobsRecorded=distinct_jobs,independentOfficialProductionVerified=False,
                fullNativeConfigurationCoverage=left["fullNativeConfigurationCoverage"] and right["fullNativeConfigurationCoverage"],
                officialProductionVerified=False,files=proofs,writtenToCMTP=False)


def sampling_change(args):
    p,idx,view,proofs=source(args)
    changes=args["changes"]
    if not isinstance(changes,list) or not 1<=len(changes)<=8:raise ValueError("Use 1..8 explicit sampling changes")
    native=module("native");old_raw=p.read_bytes();head,old=native.decode(old_raw)
    offsets=module("feature_revisions").period_offsets(old,view["sampling"])
    groups={g["name"]:g for g in view["sampling"]};body=bytearray(old);seen=set();log=[]
    for c in changes:
        if not isinstance(c,dict) or set(c)!={"name","before_ms","period_ms"}:raise ValueError("Change requires name, before_ms, period_ms")
        name=c["name"]
        if not isinstance(name,str) or name in seen or name not in groups:raise ValueError("Duplicate/unknown sampling group")
        before,after=c["before_ms"],c["period_ms"]
        if type(before) is not int or type(after) is not int:raise ValueError("Integer millisecond old/new values required")
        if before!=groups[name]["periodMs"]:raise ValueError("Sampling old-value guard failed")
        if after==before:raise ValueError("No-op sampling change")
        if module("trends")._period(after/1000)!=after:raise ValueError("Unqualified sampling period")
        at=offsets[name]
        if struct.unpack_from("<I",body,at)[0]!=before:raise ValueError("Actual native period guard failed")
        struct.pack_into("<I",body,at,after);seen.add(name)
        log.append(dict(name=name,beforeMs=before,afterMs=after,payloadOffset=at))
    updated_request=None
    if "request_path" in args:
        engine=module("engine");req=file(args["request_path"]);proofs[str(req)]=sha(req)
        q=engine.load(req);profile=engine.profiles()[q["母版"]];base=engine.find_factory(profile,args.get("template_path"));proofs[str(base)]=sha(base)
        model,net,tables,ops=engine.plan(q,profile,origins=True)
        if engine.rebuild_digest(q,profile,model,tables,net,ops,base)!=sha(p):raise ValueError("Request does not byte-rebuild this source")
        updated_request=copy.deepcopy(q)
        for row in updated_request.get("趋势",[]):
            if row["名称"] in seen:row["周期秒"]=next(c["afterMs"] for c in log if c["name"]==row["名称"])/1000
        model,net,tables,ops=engine.plan(updated_request,profile,origins=True)
        candidate=native.encode(head,bytes(body))
        if engine.rebuild_digest(updated_request,profile,model,tables,net,ops,base)!=native.digest(candidate):
            raise ValueError("Period-only native copy differs from revised request rebuild")
    blob=native.encode(head,bytes(body));index=document(idx);index["sourceSha256"]=native.digest(blob)
    out=Path(args["dest"]).resolve()
    if out.exists() or out.is_relative_to(p.parent):raise ValueError("Use a new directory outside source folder")
    out.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as temp:
        folder=Path(temp)/"copy";folder.mkdir()
        with (folder/"Demo.cmtp").open("xb") as f:f.write(blob)
        save(folder/"layout-index.json",index)
        actual=module("source_view").inspect(folder/"Demo.cmtp")
        expected=copy.deepcopy(view["sampling"])
        for g in expected:
            if g["name"] in seen:g["periodMs"]=next(c["afterMs"] for c in log if c["name"]==g["name"])
        if actual["sampling"]!=expected:raise ValueError("Native sampling reread differs")
        for k in ("pages","devices","recipes","macros","alarms"):
            if actual[k]!=view[k]:raise ValueError("Unrequested native section changed: "+k)
        if native.decode(blob)[1]!=bytes(body):raise ValueError("CMTP payload reconstruction failed")
        if updated_request is not None:save(folder/"request.json",updated_request)
        report=dict(ok=True,sourceSha256=sha(p),resultSha256=native.digest(blob),changes=log,
                    onlySamplingPeriodPayloadBytesChanged=True,nativeRereadVerified=True,sourceUnchanged=True,
                    requestRebuildVerified=updated_request is not None,writtenToCMTP=True,
                    officialCompileVerified=False,officialExportProduced=False)
        save(folder/"change.json",report);stable(proofs);folder.rename(out)
    return dict(report,project=str(out/"Demo.cmtp"),index=str(out/"layout-index.json"),
                request=str(out/"request.json") if updated_request is not None else None)


_TEXT={"type":"string","minLength":1}
_FIELDS={k:_TEXT for k in ("project","index","export_path","receipt_path","dest","table","request_path","template_path","vendor_template","group","other","other_project","other_index","other_receipt_path")}
_FIELDS.update(kind={"enum":["sampling","alarms","recipes","tags"]},
               expected_source_sha256={"type":"string","pattern":"^[0-9a-fA-F]{64}$"},
               trusted_producer_sha256={"type":"string","pattern":"^[0-9a-fA-F]{64}$"},
               limit={"type":"integer","minimum":1,"maximum":1000,"default":100},
               format={"enum":["review-tsv","vendor-v4-xlsx","vendor-xls","vendor-csv"]},
               changes={"type":"array","minItems":1,"maxItems":8,"items":{"type":"object","required":["name","before_ms","period_ms"],"additionalProperties":False,
                   "properties":{"name":_TEXT,"before_ms":{"type":"integer","minimum":100},"period_ms":{"type":"integer","minimum":100,"maximum":9000}}}})
MODES={"read":(("kind","export_path"),("table","limit")),
       "verify":(("kind","project","export_path"),("index","table","receipt_path","trusted_producer_sha256","expected_source_sha256","limit")),
       "receipt":(("kind","project","export_path","receipt_path","dest"),("trusted_producer_sha256","table")),
       "compare":(("kind","project","export_path","other"),("index","other_project","other_index","receipt_path","other_receipt_path","trusted_producer_sha256","table","limit")),
       "sampling-change":(("project","expected_source_sha256","changes","dest"),("index","request_path","template_path")),
       "emit":(("kind","project","format","dest"),("index","group","vendor_template"))}
SCHEMA={"$schema":"https://json-schema.org/draft/2020-12/schema","title":"weintek-export-lineage/1","oneOf":[
    {"type":"object","required":["mode",*r],"additionalProperties":False,"properties":{"mode":{"const":m},**{k:_FIELDS[k] for k in (*r,*o)}}} for m,(r,o) in MODES.items()]}


def run(args):
    if not isinstance(args,dict) or args.get("mode") not in MODES:raise ValueError("Unknown mode; see SCHEMA")
    mode=args["mode"];req,opt=MODES[mode]
    if not set(req)<=args.keys()<={"mode",*req,*opt}:raise ValueError("Invalid mode fields")
    n=args.get("limit",100)
    if type(n) is not int or not 1<=n<=1000:raise ValueError("limit must be 1..1000; all rows still checked")
    for k in set(args)&_FIELDS.keys()-{"changes","limit"}:
        if not isinstance(args[k],str) or not args[k]:raise ValueError("Nonempty text required: "+k)
    if "kind" in args and args["kind"] not in ("sampling","alarms","recipes","tags"):raise ValueError("Unknown kind")
    if mode=="verify":result=verify(args)
    elif mode=="compare":result=compare_exports(args)
    elif mode=="sampling-change":result=sampling_change(args)
    elif mode=="read":
        p=file(args["export_path"]);pin=sha(p);parsed=module("export_lineage_tables").read(args["kind"],p,args.get("table"))
        if sha(p)!=pin:raise ValueError("Export changed during read")
        result=dict(ok=True,format=parsed["format"],rows=parsed["rows"][:n],total=len(parsed["rows"]),
                    columns=parsed.get("columns"),detailsTruncated=len(parsed["rows"])>n,
                    exportSha256=pin,officialProductionVerified=False,writtenToCMTP=False)
        if parsed["format"]=="recipe-sqlite":result["metadata"]=parsed["database"]["tables"].get(parsed["table"]+".info")
    elif mode=="receipt":
        module("native").decode(file(args["project"]).read_bytes())
        parsed=module("export_lineage_tables").read(args["kind"],file(args["export_path"]),args.get("table"))
        result=module("export_lineage_receipts").check(args["kind"],file(args["project"]),file(args["export_path"]),args["receipt_path"],args.get("trusted_producer_sha256"))
        result["format"]=parsed["format"]
        if Path(args["dest"]).suffix.lower()!=".json":raise ValueError("Lineage record output must be a new JSON file")
        save(args["dest"],dict(schema="weintek-export-lineage-record/1",**result));result=dict(result,path=str(Path(args["dest"]).resolve()))
    else:
        if args["kind"]=="tags":
            if args["format"]!="vendor-csv" or any(k in args for k in ("group","vendor_template","index")):raise ValueError("Tag emit supports only vendor-csv, without other options")
            result=module("data_ops").run(dict(mode="tags-export",path=args["project"],dest=args["dest"]))
        elif args["kind"] in ("sampling","alarms"):
            result=module("feature_revisions").run({("mode" if k=="mode" else k):v for k,v in args.items() if k!="kind" and k!="mode"}|{"mode":"sampling-export" if args["kind"]=="sampling" else "alarm-table"})
        else:raise ValueError("Recipe manufacturer-format emission is not qualified; read existing SQLite/CSV instead")
    return dict(result,guiUsed=False,deviceActions=False,engineerWorkbookCreated=False)
