# Source: pcyamzguy12138/weintek-hmi-mcp
"""Offline field acceptance against actual source/export bytes, never GUI evidence.

SCHEMA is the tool-input JSON Schema. Content equality and provenance are
separate results: a supplied hash receipt cannot authenticate a vendor export.
"""
import hashlib
import importlib
import json
from pathlib import Path


def module(name):
    return importlib.import_module((__package__ + "." if __package__ else "") + name)


def file(path):
    p = Path(path).resolve(strict=True)
    if not p.is_file() or p.stat().st_size > 128*1024**2:
        raise ValueError("Select a regular file <=128 MiB")
    return p


def digest(path):
    return hashlib.sha256(file(path).read_bytes()).hexdigest()


def document(path):
    p = file(path)
    if p.stat().st_size > 8*1024**2:
        raise ValueError("JSON document exceeds 8 MiB")
    return module("engine").load(p)


class Cells:
    def __init__(self,limit):
        self.limit,self.items,self.checked,self.differences = limit,[],0,0

    def check(self,location,expected,actual):
        self.checked += 1
        equal = type(expected) is type(actual) and expected == actual
        if not equal:
            self.differences += 1
        if len(self.items)<self.limit:
            # Mismatches take priority over previously retained matches.
            self.items.append(dict(location=location,expected=expected,actual=actual,match=equal))
        elif not equal:
            for i,item in enumerate(self.items):
                if item["match"]:
                    self.items[i] = dict(location=location,expected=expected,actual=actual,match=False)
                    break
        return equal

    def result(self):
        return dict(ok=self.differences==0,checkedCells=self.checked,differenceCount=self.differences,
                    items=self.items,detailsTruncated=self.checked>len(self.items))


def unchanged(proofs):
    for path,expected in proofs.items():
        if digest(path)!=expected:
            raise ValueError("Input changed during acceptance: "+str(path))


def pairing(artifact, receipt=None, source=None, runtime=None):
    actual = dict(exportSha256=digest(artifact),officialProvenanceVerified=False)
    if receipt is None:
        proofs={str(file(artifact)):actual["exportSha256"]}
        for role,selected in (("source",source),("runtime",runtime)):
            if selected is not None:
                p=file(selected);got=digest(p);proofs[str(p)]=got;actual[role+"Sha256"]=got
        return dict(actual,ok=True,grade="unbound-file",hashBindingVerified=False,files=proofs)
    doc = document(receipt)
    if (not isinstance(doc,dict) or doc.get("schema")!="weintek-field-pair/1"
            or not {"schema","source","export"}<=doc.keys()<= {"schema","source","export","runtime"}):
        raise ValueError("Unsupported pairing receipt schema")
    proofs={str(file(receipt)):digest(receipt)}
    for role,selected in (("export",artifact),("source",source),("runtime",runtime)):
        if role not in doc:
            if selected is not None:
                raise ValueError("Receipt lacks selected "+role)
            continue
        bound=doc[role]
        if not isinstance(bound,dict) or set(bound)!={"path","sha256"}:
            raise ValueError("Pairing roles require path and sha256")
        if not isinstance(bound["path"],str) or not Path(bound["path"]).is_absolute():
            raise ValueError("Absolute receipt paths required")
        p=file(bound["path"])
        if selected is not None and not p.samefile(file(selected)):
            raise ValueError("Receipt points to a different "+role)
        got=digest(p)
        if got!=bound["sha256"]:
            raise ValueError("Stale pairing hash: "+role)
        actual[role+"Sha256"]=got
        proofs[str(p)]=got
    unchanged(proofs)
    return dict(actual,ok=True,grade="hash-bound-user-receipt",hashBindingVerified=True,files=proofs,
                note="Hash equality proves selected bytes, not vendor origin, launch order or GUI action")


def pair_level(reports):
    bound=all(r["hashBindingVerified"] for r in reports)
    common=all(r.get("sourceSha256")==reports[0].get("sourceSha256") for r in reports)
    runtimes=[r.get("runtimeSha256") for r in reports]
    runtime_match=not any(runtimes) or all(runtimes) and len(set(runtimes))==1
    return dict(ok=not bound or bool(common and runtime_match),
                grade="unbound-content-comparison" if not bound else "same-hash-bound-source" if common and runtime_match else "mixed-bound-sources",
                bothHashBound=bound,commonSourceVerified=bound and common,
                commonRuntimeVerified=bound and all(runtimes) and runtime_match,
                officialProvenanceVerified=False)


def communications(args):
    p=file(args["source"])
    proof={str(p):digest(p)}
    _,body=module("native").decode(p.read_bytes())
    devices=module("source_view").devices(body)
    rows=[dict(scope="source",**d) for d in devices]
    checks=Cells(args.get("limit",100))
    if "request" in args:
        request=file(args["request"]);proof[str(request)]=digest(request)
        expected=list(module("modbus").devices(document(request)["通讯"]).values())
        checks.check("request/source/device-count",len(expected),len(devices))
        for i in range(max(len(expected),len(devices))):
            for k in ("name","driver","ip","port","station"):
                checks.check(f"request/source/{i}/{k}",expected[i].get(k) if i<len(expected) else None,
                             devices[i].get(k) if i<len(devices) else None)
    unsupported=[]
    if "runtime" in args:
        rt=file(args["runtime"]);proof[str(rt)]=digest(rt)
        data=module("runtime_records").archive(rt)[0]
        actual=module("runtime_records").devices(data)[0][1:]
        checks.check("source/runtime/device-count",len(devices),len(actual))
        for i in range(max(len(devices),len(actual))):
            a=actual[i] if i<len(actual) else {}
            if a and a.get("endpointStatus")!="decoded":
                unsupported.append(dict(slot=a["slot"],reason=a.get("reason","endpoint not decoded")))
            for k in ("slot","name","driver","ip","port","station"):
                checks.check(f"source/runtime/{i}/{k}",devices[i].get(k) if i<len(devices) else None,a.get(k))
        rows.extend(dict(scope="runtime",**d) for d in actual)
    unchanged(proof)
    result=checks.result()
    return dict(result,ok=result["ok"] and not unsupported,status="unsupported" if unsupported else "mismatch" if not result["ok"] else "compared" if checks.checked else "decoded-only",
                devices=rows,files=proof,unsupported=unsupported,sourceUnchanged=True,
                sourceRuntimeCompared="runtime" in args,requestCompared="request" in args,
                provenanceGrade="decoded-config-consistency" if checks.checked else "source-bytes-only",
                livePLCVerified=False,compilePairAuthenticated=False,
                limitations=["Public driver 58 Modbus TCP endpoint profile only; no AMS/ADS, network probe or PLC identity verification"])


_TEXT={"type":"string","minLength":1}
_PROPS={k:_TEXT for k in ("request","source","database","dest","table","key_column","path","other","sheet","other_sheet","left_receipt","right_receipt","runtime")}
_PROPS.update(limit={"type":"integer","minimum":1,"maximum":1000,"default":100},
              key_value={"type":"integer","minimum":0,"maximum":65535},
              values={"type":"object","minProperties":1,"additionalProperties":{"type":"integer","minimum":0,"maximum":65535}},
              expected_old={"type":"object","minProperties":1,"additionalProperties":{"type":"integer","minimum":0,"maximum":65535}},
              kind={"enum":["recipes","alarms","sampling","general"]})
MODES={
    "recipe-audit": (("request","source","database","table"),("key_column","limit")),
    "recipe-save": (("request","source","database","dest","table","key_column","key_value","values","expected_old"),("limit",)),
    "recipe-compare": (("path","other","table"),("key_column","limit","left_receipt","right_receipt","source","runtime")),
    "table-compare": (("path","other"),("sheet","other_sheet","limit","left_receipt","right_receipt","source","runtime","kind")),
    "communications": (("source",),("request","runtime","limit")),
}
SCHEMA={"$schema":"https://json-schema.org/draft/2020-12/schema","title":"weintek-field-exports/1","oneOf":[
    {"type":"object","required":["mode",*required],"additionalProperties":False,
     "properties":{"mode":{"const":mode},**{k:_PROPS[k] for k in (*required,*optional)}}}
    for mode,(required,optional) in MODES.items()]}
_ROLE={"type":"object","required":["path","sha256"],"additionalProperties":False,
       "properties":{"path":{"type":"string","description":"Absolute selected file path"},
                     "sha256":{"type":"string","pattern":"^[0-9a-f]{64}$"}}}
PAIR_SCHEMA={"$schema":"https://json-schema.org/draft/2020-12/schema","type":"object",
             "required":["schema","source","export"],"additionalProperties":False,
             "properties":{"schema":{"const":"weintek-field-pair/1"},"source":_ROLE,"export":_ROLE,"runtime":_ROLE}}


def run(args):
    if not isinstance(args,dict) or args.get("mode") not in MODES:
        raise ValueError("Unknown mode; see field_exports.SCHEMA")
    mode=args["mode"];required,optional=MODES[mode]
    if not set(required)<=args.keys()<={"mode",*required,*optional}:
        raise ValueError("Invalid fields for "+mode)
    n=args.get("limit",100)
    if type(n) is not int or not 1<=n<=1000:
        raise ValueError("limit must be 1..1000 (all cells still checked)")
    for k in set(args)&_PROPS.keys()-{"limit","key_value","values","expected_old"}:
        if not isinstance(args[k],str) or not args[k]:
            raise ValueError("Nonempty text required: "+k)
    if mode=="communications":
        result=communications(args)
    elif mode=="table-compare":
        if args.get("kind","general") not in ("recipes","alarms","sampling","general"):
            raise ValueError("Unknown export kind")
        result=module("field_exports_tables").compare(args)
    else:
        result=module("field_exports_recipe").run(args)
    return dict(schema="weintek-field-result/1",mode=mode,guiUsed=False,deviceActions=False,
                buttonExecutionVerified=False,writtenToCMTP=False,**result)
