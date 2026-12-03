# Source: pcyamzguy12138/weintek-hmi-mcp
"""Ordinary readable CMTP audits: SCHEMA/run, no GUI or private imports.

authorized_ordinary=true explicitly declares that these are user-authorized,
ordinary UNPROTECTED offline projects. Unknown/protected/damaged storage is
refused, not unlocked. There is no password/key-recovery or access-control
editing interface. Native storage serialization is not project authentication.
Modes: structure, diff, corpus, model, transaction, repair-plan, apply-plan.
Read-only modes may export into a NEW dest. Mutations remain known-record,
modern-only, source-pinned operations through the existing transaction adapter.
"""
from collections import Counter
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory

if __package__:
    from . import engine,file_audit_core as files,native
    from . import container_audit_codec as codec,container_audit_analysis as analysis
else:
    import engine,file_audit_core as files,native
    import container_audit_codec as codec,container_audit_analysis as analysis

TEXT=dict(type="string",minLength=1);SHA=dict(type="string",pattern="^[a-f0-9]{64}$")
PROPERTIES=dict(project=TEXT,other=TEXT,root=TEXT,dest=TEXT,index=TEXT,expected_sha256=SHA,other_expected_sha256=SHA,
    limit=dict(type="integer",minimum=1,maximum=1000),block_size=dict(type="integer",minimum=16,maximum=4096),
    include_emtp=dict(type="boolean",default=True),export_plaintext=dict(type="boolean",default=False),
    carve_assets=dict(type="boolean",default=False),apply=dict(type="boolean",default=False),
    operations=dict(type="array",minItems=1,maxItems=128,items=dict(type="object")),
    signing_key_file=TEXT,plan=TEXT,expected_plan_sha256=SHA)
FIELDS={"structure":(("project",),("expected_sha256","dest","limit","export_plaintext","carve_assets")),
    "diff":(("project","other"),("expected_sha256","other_expected_sha256","dest","limit","block_size")),
    "corpus":(("root",),("include_emtp","dest","limit")),
    "model":(("project",),("expected_sha256","index","dest","limit")),
    "transaction":(("project","expected_sha256","operations"),("index","apply","dest")),
    "repair-plan":(("project","expected_sha256","operations","signing_key_file","dest"),("index",)),
    "apply-plan":(("project","expected_sha256","plan","expected_plan_sha256","signing_key_file","dest"),("index",))}
SCHEMA=dict(type="object",oneOf=[dict(type="object",required=["mode","authorized_ordinary",*required],additionalProperties=False,
    properties=dict({k:PROPERTIES[k] for k in (*required,*optional)},mode=dict(const=mode),authorized_ordinary=dict(type="boolean",const=True)))
    for mode,(required,optional) in FIELDS.items()])
for branch in SCHEMA["oneOf"]:
    if branch["properties"]["mode"]["const"]=="transaction":
        branch["allOf"]=[{"if":{"properties":{"apply":{"const":True}},"required":["apply"]},"then":{"required":["dest"]}}]
CAPABILITIES={
    "11":dict(status="equivalent-recognized-ordinary",reason="Legacy plain + ordinary modern framing, strict round-trip, strings/assets/plaintext export; no protected fallback."),
    "12":dict(status="equivalent-bounded-ordinary",reason="Logical payload, same-offset and block alignment, complete structured/ASCII/asset deltas including multiplicity; explicit bounds."),
    "13":dict(status="equivalent-bounded-ordinary",reason="Recursive ordinary corpus validation, SHA deduplication, versions/families, sentinel/roundtrip/PNG CRC checks and failures."),
    "14":dict(status="partial",reason="Variable-length CStrings only in indexed known text/font roles; no global arbitrary/legacy field replacement."),
    "18":dict(status="partial",reason="Typed known-object address edits; logical object counts and paired bit fields, not arbitrary standalone/tag/legacy address fields."),
    "23":dict(status="partial",reason="Managed model + site-independent string/layout/macro/address/asset candidates; no old CXOB/editor-audit enrichment or full object schema."),
    "24":dict(status="partial",reason="Existing atomic modern record transactions composed; no legacy writes, unknown bytes, macros or access-policy edits."),
    "27":dict(status="partial",reason="Source/result/index-pinned explicit repair plans with HMAC-SHA256; no automatic old layout-audit-to-fix algorithm or public-key identity signature.")}


def bounded(value,lo,hi,name):
    if type(value) is not int or not lo<=value<=hi:raise ValueError("Invalid "+name)
    return value


def basic(decoded,limit):
    inv=analysis.inventory(decoded["payload"])
    report=dict(codec.summary(decoded),ok=inv["pngCrcFailures"]==0,
        payloadEntropy=round(analysis.entropy(decoded["payload"]),6),
        strings=dict(total=inv["stringCount"],items=inv["strings"][:limit],truncated=inv["stringCount"]>limit,
                     structuredFields=len(inv["structured"]),candidateOnly=True),
        assets=dict(total=len(inv["assets"]),items=inv["assets"][:limit],truncated=len(inv["assets"])>limit,
                    scan=inv["assetScan"],pngCrcFailures=inv["pngCrcFailures"],objectBindingVerified=False))
    if decoded["envelope"]["family"]=="modern_aes_envelope":
        data=decoded["raw"][decoded["envelope"]["body_offset"]:]
        if len(data)//16<=analysis.MAX_BLOCKS*4:
            blocks=Counter(data[i:i+16] for i in range(0,len(data),16))
            report["ordinaryStorageCipher"]=dict(supported=True,algorithm="AES-128-ECB storage serialization",blockSize=16,
                blockCount=sum(blocks.values()),uniqueBlocks=len(blocks),mostRepeated=max(blocks.values(),default=0))
        else:report["ordinaryStorageCipher"]=dict(supported=False,reason="bounded storage-block statistics budget exceeded")
    return report,inv


def export(args,report,decoded=None,inventory=None,plan=None):
    if "dest" not in args:return report
    destination=Path(args["dest"]).absolute()
    if destination.exists() or destination.is_symlink():raise ValueError("Audit output must be a new directory")
    if decoded and decoded["path"].is_relative_to(destination.resolve()):raise ValueError("Output overlaps its input")
    if args["mode"]=="corpus" and destination.resolve().is_relative_to(Path(args["root"]).resolve()):raise ValueError("Corpus output must be outside the input tree")
    destination.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=destination.parent,prefix="public-container-audit-") as temporary:
        out=Path(temporary)/"report";out.mkdir();outputs=[]
        if plan is not None:
            path=out/"repair-plan.json";path.write_text(json.dumps(plan,ensure_ascii=False,indent=2),encoding="utf8")
            report.update(plan="repair-plan.json",planSha256=files.sha(path));outputs.append(path.name)
        if inventory is not None:
            path=out/"strings.csv"
            with path.open("w",newline="",encoding="utf-8-sig") as stream:
                writer=csv.writer(stream);writer.writerow(["offset","encoding","text"])
                for row in inventory["strings"]:
                    text=row["text"];text="'"+text if text.startswith(("=","+","-","@","\t","\r")) else text
                    writer.writerow([row["offset"],row["encoding"],text])
            report["csvFormulaEscaped"]=True;outputs.append(path.name)
            if args.get("carve_assets",False):
                assets=out/"assets";assets.mkdir()
                for i,asset in enumerate(inventory["assetData"]):
                    path=assets/f"{i:05d}-{asset['offset']:010d}.{asset['type']}";path.write_bytes(asset["data"])
                report["assetsExported"]=len(inventory["assetData"]);outputs.append("assets/")
            if args.get("export_plaintext",False):
                (out/"payload.bin").write_bytes(decoded["payload"]);outputs.append("payload.bin")
        report["outputs"]=outputs
        (out/"audit.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
        if decoded:codec.unchanged(decoded)
        if plan is not None:
            if __package__:from . import container_audit_transaction as transaction
            else:import container_audit_transaction as transaction
            if transaction.index_pin(args)!=plan["indexSha256"]:raise ValueError("Source index changed before publishing the repair plan")
        if args["mode"]=="diff" and files.sha(Path(args["other"]).absolute())!=report["after"]["sourceSha256"]:
            raise ValueError("Second source changed before publishing its difference report")
        out.rename(destination)
    result=dict(report,report=str(destination/"audit.json"),reportSha256=files.sha(destination/"audit.json"))
    if plan is not None:result["plan"]=str(destination/"repair-plan.json")
    return result


def corpus(args,limit):
    root=Path(args["root"]).resolve(strict=True)
    if not root.is_dir():raise ValueError("Corpus root must be an explicit directory")
    paths,issues=files.inventory_files(root);suffixes={".cmtp",".emtp"} if args.get("include_emtp",True) else {".cmtp"}
    paths=[p for p in paths if p.suffix.lower() in suffixes];groups={};pins=[];unreadable=[]
    for path in paths:
        try:
            raw=files.read_bytes(path,codec.MAX_FILE);pin=native.digest(raw);pins.append((path,pin))
            if pin in groups:groups[pin]["copies"].append(str(path.relative_to(root)));continue
            item=dict(sourceSha256=pin,copies=[str(path.relative_to(root))],ok=False,envelope=codec.envelope(raw))
            groups[pin]=item
            try:
                decoded=codec.decode(raw);inv=analysis.inventory(decoded["payload"])
                item.update(codec.summary(decoded),ok=inv["pngCrcFailures"]==0,
                    structuredFields=len(inv["structured"]),stringCandidates=inv["stringCount"],assetCount=len(inv["assets"]),
                    pngCrcFailures=inv["pngCrcFailures"],assetCandidates=inv["assetScan"])
            except (ValueError,IndexError,UnicodeError) as exc:item["error"]=str(exc)
        except (OSError,ValueError) as exc:unreadable.append(dict(file=str(path.relative_to(root)),error=str(exc)))
    unchanged=True
    for path,pin in pins:
        try:
            if files.sha(path)!=pin:unchanged=False
        except (OSError,ValueError):unchanged=False
    end_paths,end_issues=files.inventory_files(root)
    if {p for p in end_paths if p.suffix.lower() in suffixes}!=set(paths):unchanged=False
    rows=list(groups.values());failures=sum(not r["ok"] for r in rows)+len(unreadable)
    return dict(ok=bool(paths) and failures==0 and unchanged and not issues and not end_issues,fileCount=len(paths),
        uniqueFileCount=len(rows),duplicateCopyCount=len(pins)-len(rows),failureCount=failures,
        versionCountsUnique=dict(Counter(r["envelope"].get("version") or "unknown" for r in rows)),
        familyCountsUnique=dict(Counter(r["envelope"].get("family") for r in rows)),
        exactRoundTrips=sum(r.get("byteExactRoundTrip") is True for r in rows),
        sentinelValidModernCount=sum(r.get("sentinelValid") is True for r in rows),items=rows[:limit],omitted=max(0,len(rows)-limit),
        unreadable=unreadable,scanIssues=[*issues,*end_issues],sourceUnchanged=unchanged,
        scope="ordinary storage roundtrip + candidate/PNG CRC checks; not official editor semantic acceptance")


def run(args):
    if not isinstance(args,dict) or args.get("mode") not in FIELDS:raise ValueError("Unsupported container audit mode")
    mode=args["mode"];required,optional=FIELDS[mode]
    engine.keys(args,("mode","authorized_ordinary",*required),optional)
    if args["authorized_ordinary"] is not True:raise ValueError("Only user-authorized ordinary UNPROTECTED offline projects may be processed")
    for field in ("include_emtp","export_plaintext","carve_assets","apply"):
        if field in args and type(args[field]) is not bool:raise ValueError(field+" must be boolean")
    limit=bounded(args.get("limit",100),1,1000,"limit")
    base=dict(mode=mode,guiUsed=False,compiled=False,deviceActions=False,fieldVerified=False,
              protectionBypassSupported=False,equivalence=CAPABILITIES)
    if mode=="corpus":return export(args,dict(base,**corpus(args,limit)))
    decoded=codec.read(args["project"],args.get("expected_sha256"))
    if mode=="diff":
        other=codec.read(args["other"],args.get("other_expected_sha256"))
        if decoded["path"]==other["path"]:raise ValueError("Select two independent input files")
        ai=analysis.inventory(decoded["payload"]);bi=analysis.inventory(other["payload"])
        size=bounded(args.get("block_size",64),16,4096,"block_size")
        result=analysis.diff(decoded["payload"],other["payload"],ai,bi,size,limit)
        codec.unchanged(decoded);codec.unchanged(other)
        return export(args,dict(base,ok=True,before=codec.summary(decoded),after=codec.summary(other),difference=result,sourceUnchanged=True,
            coverage="complete" if result["blockAlignment"]["supported"] else "partial-block-alignment",
            beforePngCrcFailures=ai["pngCrcFailures"],afterPngCrcFailures=bi["pngCrcFailures"]),decoded)
    if mode in ("structure","model"):
        report,inv=basic(decoded,limit)
        if mode=="model":
            report["profiles"]=analysis.profile_model(decoded["payload"],inv,limit)
            report["managed"]=None;report["managedUnsupported"]="No matching public index supplied; managed object roles are not inferred"
            index=Path(args.get("index") or decoded["path"].with_name("layout-index.json"))
            if decoded["envelope"]["family"]=="legacy_plain_payload":report["managedUnsupported"]="Legacy is modeled read-only from recognized site-independent records; no managed writer is assumed"
            elif "index" in args or index.exists():
                if __package__:from . import record_transaction
                else:import record_transaction
                try:report["managed"]=record_transaction.run(dict(mode="model",project=str(decoded["path"]),index=str(index),expected_sha256=decoded["sourceSha256"],limit=limit))
                except (ValueError,IndexError,OSError) as exc:report["managedUnsupported"]=str(exc)
        codec.unchanged(decoded)
        return export(args,dict(base,**report,sourceUnchanged=True),decoded,inv)
    if __package__:from . import container_audit_transaction as transaction
    else:import container_audit_transaction as transaction
    if mode=="repair-plan":
        plan=transaction.plan(decoded,args);codec.unchanged(decoded)
        return export(args,dict(base,ok=True,sourceSha256=decoded["sourceSha256"],plannedOnly=True,
            resultSha256=plan["expectedResultSha256"],signatureAlgorithm="HMAC-SHA256",signatureScope=plan["signatureScope"]),decoded,plan=plan)
    if mode=="apply-plan":
        plan=transaction.verify_plan(decoded,args)
        return dict(base,**transaction.publish(decoded,args,plan["operations"],plan["expectedResultSha256"],plan["indexSha256"]))
    if args.get("apply",False):
        if "dest" not in args:raise ValueError("Applying a transaction requires a new destination")
        return dict(base,**transaction.publish(decoded,args,args["operations"]))
    result=transaction.call(decoded,args,args["operations"],"plan");codec.unchanged(decoded)
    return dict(base,**result)
