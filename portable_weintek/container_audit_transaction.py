# Source: pcyamzguy12138/weintek-hmi-mcp
"""Narrow ordinary-source transactions and MAC-authenticated repair plans.

No legacy binary writes or project/account/security flag operations. The
transaction implementation is the existing public record_transaction module.
HMAC authenticates an explicit plan with a caller-owned key, NOT a project
password, unlock key, public-key signature or proof of an engineer's identity.
"""
import hashlib
import hmac
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

if __package__:
    from . import native,file_audit_core as files,record_transaction
    from . import container_audit_codec as codec
else:
    import native,file_audit_core as files,record_transaction
    import container_audit_codec as codec


def canonical(value):return json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()


def check_operations(operations):
    if not isinstance(operations,list) or not 1<=len(operations)<=128:raise ValueError("Need 1..128 explicit safe record operations")
    for operation in operations:
        kind=operation.get("op") if isinstance(operation,dict) else None
        if kind not in ("address","string","profile","control","texts"):
            raise ValueError("No arbitrary bytes, macro source, passwords or access-control edits are supported")
        if kind=="profile" and operation.get("kind") not in ("text","palette"):
            raise ValueError("Container repair profiles are text/palette only; no access/navigation policy changes")
        if kind=="control":
            change=operation.get("change",{})
            if not isinstance(change,dict) or set(change)-{"window","control","rect","text","style","align_to","limits"}:
                raise ValueError("Only known visual/numeric-limit control changes are qualified")
        if kind=="address":
            before=operation.get("before",{});after=operation.get("after",{})
            if before.get("device")=="Local HMI" and any(type(v) is not int or not 100<=v<=7999 for v in (before.get("address"),after.get("address"))):
                raise ValueError("Local address repair is restricted to the public user-work area 100..7999")


def index_pin(args):
    path=Path(args.get("index") or Path(args["project"]).with_name("layout-index.json"))
    return files.sha(path) if path.exists() else None


def call(decoded,args,operations,mode,dest=None):
    if decoded["envelope"]["family"]!="modern_aes_envelope":raise ValueError("Legacy payloads are read-only; no legacy write adapter is qualified")
    check_operations(operations)
    params=dict(mode=mode,project=str(decoded["path"]),expected_sha256=decoded["sourceSha256"],operations=operations)
    if "index" in args:params["index"]=args["index"]
    if dest is not None:params["dest"]=str(dest)
    return record_transaction.run(params)


def key(path):
    value=files.read_bytes(Path(path).absolute(),4096)
    if len(value)<32:raise ValueError("Plan MAC needs a caller-owned signing key of at least 32 bytes")
    return value


def plan(decoded,args):
    before_index=index_pin(args)
    preview=call(decoded,args,args["operations"],"plan")
    codec.unchanged(decoded)
    if index_pin(args)!=before_index:raise ValueError("Input index changed while preparing the authenticated plan")
    body=dict(schema="public-container-repair-plan/1",sourceSha256=decoded["sourceSha256"],indexSha256=before_index,
        operations=args["operations"],expectedResultSha256=preview["resultSha256"],
        protectionPolicy="ordinary-authorized-unprotected-only; no password/access-control changes",
        signatureScope="shared-key message authentication; not a public-key identity signature")
    signature=hmac.new(key(args["signing_key_file"]),canonical(body),hashlib.sha256).hexdigest()
    return dict(body,signature=dict(algorithm="HMAC-SHA256",value=signature))


def verify_plan(decoded,args):
    raw=files.read_bytes(Path(args["plan"]).absolute(),files.MAX_TEXT_FILE)
    if native.digest(raw)!=args["expected_plan_sha256"]:raise ValueError("Repair-plan file SHA256 differs")
    value=json.loads(raw.decode("utf-8-sig"));expected={"schema","sourceSha256","indexSha256","operations","expectedResultSha256","protectionPolicy","signature","signatureScope"}
    if not isinstance(value,dict) or set(value)!=expected or value["schema"]!="public-container-repair-plan/1":raise ValueError("Unknown repair-plan schema")
    body={k:v for k,v in value.items() if k!="signature"}
    signature=value["signature"]
    if (not isinstance(signature,dict) or set(signature)!={"algorithm","value"} or signature["algorithm"]!="HMAC-SHA256"
            or not isinstance(signature["value"],str) or not re.fullmatch(r"[a-f0-9]{64}",signature["value"])
            or not hmac.compare_digest(signature["value"],hmac.new(key(args["signing_key_file"]),canonical(body),hashlib.sha256).hexdigest())):
        raise ValueError("Repair-plan MAC does not verify")
    if value["sourceSha256"]!=decoded["sourceSha256"] or value["indexSha256"]!=index_pin(args):raise ValueError("Repair-plan source/index differs")
    preview=call(decoded,args,value["operations"],"plan")
    if preview["resultSha256"]!=value["expectedResultSha256"]:raise ValueError("Repair plan no longer reconstructs its confirmed result")
    if index_pin(args)!=value["indexSha256"]:raise ValueError("Authenticated plan index changed during verification")
    codec.unchanged(decoded)
    return value


def publish(decoded,args,operations,expected_result=None,expected_index=None):
    destination=Path(args["dest"]).absolute()
    if destination.exists() or destination.is_symlink() or decoded["path"].is_relative_to(destination.resolve()):
        raise ValueError("Transaction destination must be new and independent")
    destination.parent.mkdir(parents=True,exist_ok=True)
    before_index=index_pin(args)
    if expected_result and before_index!=expected_index:raise ValueError("Authenticated plan index changed before apply")
    if expected_result and files.sha(Path(args["plan"]).absolute())!=args["expected_plan_sha256"]:
        raise ValueError("Authenticated plan file changed before apply")
    with TemporaryDirectory(dir=destination.parent,prefix="public-container-transaction-") as temporary:
        result=call(decoded,args,operations,"apply",Path(temporary)/"result")
        output=Path(result["project"]);verified=codec.read(output,result["resultSha256"])
        if expected_result and verified["sourceSha256"]!=expected_result:raise ValueError("Applied plan differs from its authenticated expected result")
        codec.unchanged(decoded)
        if index_pin(args)!=before_index:raise ValueError("Input index changed during container transaction")
        if expected_result and files.sha(Path(args["plan"]).absolute())!=args["expected_plan_sha256"]:
            raise ValueError("Authenticated plan file changed during apply")
        report={k:v for k,v in result.items() if k not in ("project","receipt")}
        report.update(mode="apply-plan" if expected_result else "transaction",ordinaryStorageRoundTrip=True,
                      passwordOrAccessControlModified=False,guiUsed=False,compiled=False,fieldVerified=False,
                      accessControlScope="No project/account/security flag writes; application-level register semantics are not inferred")
        if expected_result:
            report.update(authenticatedPlanSha256=args["expected_plan_sha256"],planMacVerified=True,planSignatureAlgorithm="HMAC-SHA256")
        proof=output.parent/"container-transaction.json"
        proof.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
        output.parent.rename(destination)
    return dict(report,project=str(destination/"Demo.cmtp"),receipt=str(destination/"container-transaction.json"))
