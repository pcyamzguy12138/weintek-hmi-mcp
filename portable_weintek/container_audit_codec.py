# Source: pcyamzguy12138/weintek-hmi-mcp
"""Ordinary authorized CMTP storage codec, not a password/access-control tool.

Legacy (<240, pre-6.04) is an already-plain payload. Modern ordinary storage
uses the existing public native codec exactly once and requires its sentinel.
No user key/password, key search, protected-format fallback, or flag rewriting.
An ordinary-unprotected declaration is required by the public entrypoint;
it is not a universal detector of project-level access-control settings.
"""
import re
import struct

if __package__:
    from . import file_audit_core as files,native
else:
    import file_audit_core as files,native

MAX_FILE=64*1024**2


def envelope(raw):
    result=files.envelope(raw)
    result["validation_scope"]="ordinary container framing; not project permission/password discovery"
    errors=result["errors"]
    version=result.get("version","")
    if not isinstance(version,str) or not re.fullmatch(r"6\.\d{2}\.\d{2}(?:\.\d{1,4})?",version):errors.append("unsupported_version_profile")
    code=result.get("format_code",0);repeat=result.get("repeated_format_code")
    if type(code) is not int:code=0
    # Current manufacturer's ordinary public factory uses this measured pair.
    paired=(version,code,repeat)==("6.09.01.617",433,437)
    if result.get("format_code_repeated") is not True and not paired:errors.append("unknown_or_protected_code_pair")
    if not 0<code<1024:errors.append("unknown_or_protected_format_code")
    if code<240:
        if version and version[:4]>="6.04":errors.append("unsupported_legacy_version_code_combination")
        result["family"]="legacy_plain_payload"
    else:
        result["family"]="modern_aes_envelope"
        if version and version[:4]<"6.04":errors.append("unsupported_modern_version_code_combination")
    result["valid"]=not errors
    return result


def decode(raw):
    env=envelope(raw)
    if not env["valid"]:raise ValueError("Unsupported, protected or damaged ordinary container: "+", ".join(env["errors"]))
    offset=env["body_offset"]
    if env["family"]=="legacy_plain_payload":
        payload=raw[offset:];header=raw[:offset];rebuilt=header+payload
        sentinel=None;padding=0
    else:
        # This is ordinary format serialization, not password decryption.
        # Missing sentinel refuses export; never return guessed decrypted data.
        try:header,payload=native.decode(raw)
        except (ValueError,IndexError,struct.error) as exc:
            raise ValueError("Ordinary storage sentinel failed; no protected-format fallback") from exc
        rebuilt=native.encode(header,payload);sentinel=True
        padding=(-len(payload)-1)%16
    if rebuilt!=raw:raise ValueError("Ordinary container reconstruction was not byte exact")
    return dict(envelope=env,payload=payload,header=header,raw=raw,sourceSha256=native.digest(raw),
                payloadSha256=native.digest(payload),sentinelValid=sentinel,zeroPadding=padding,byteExactRoundTrip=True)


def read(path,expected=None):
    from pathlib import Path
    path=Path(path).absolute()
    if path.suffix.lower() not in (".cmtp",".emtp"):raise ValueError("Expected an ordinary CMTP/EMTP source")
    raw=files.read_bytes(path,MAX_FILE)
    if expected is not None and native.digest(raw)!=expected:raise ValueError("Source SHA256 differs")
    decoded=decode(raw);decoded["path"]=path.resolve()
    return decoded


def unchanged(decoded):
    if files.sha(decoded["path"])!=decoded["sourceSha256"]:raise ValueError("Source changed during container audit")


def summary(decoded):
    return {k:decoded[k] for k in ("envelope","sourceSha256","payloadSha256","sentinelValid","zeroPadding","byteExactRoundTrip")}|dict(
        fileBytes=len(decoded["raw"]),payloadBytes=len(decoded["payload"]),
        permissionScope="caller-authorized ordinary unprotected offline source only; no access-control changes")
