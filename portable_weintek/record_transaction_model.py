# Source: pcyamzguy12138/weintek-hmi-mcp
"""Bounded record models: indexed typed objects plus existing profile candidates."""
import json
from pathlib import Path

if __package__:
    from . import file_audit_core as files,native,source_view,typed_controls as typed,record_profile,native_candidates
else:
    import file_audit_core as files,native,source_view,typed_controls as typed,record_profile,native_candidates


def token(count,index,record):
    return dict(count=count,index=index,recordSha256=native.digest(json.dumps(record,sort_keys=True,separators=(",",":")).encode()))


def load(args):
    path=Path(args["project"]).absolute();raw=files.read_bytes(path);path=path.resolve()
    header,body=native.decode(raw)
    if len(body)>64*1024**2 or native.encode(header,body)!=raw:raise ValueError("Unsupported size or non-exact ordinary CMTP envelope")
    pin=native.digest(raw)
    if args.get("expected_sha256",pin)!=pin:raise ValueError("Source SHA256 differs")
    index=Path(args.get("index") or path.with_name("layout-index.json"))
    view=manifest=None;spans={};index_pin=None
    if "index" in args or index.exists():
        files.read_bytes(index,files.MAX_TEXT_FILE)
        index_pin=files.sha(index)
        try:
            view,spans,index_raw,manifest=source_view.records(path,index)
            if index_raw!=raw:raise ValueError("Source changed during model inspection")
        except (ValueError,IndexError,KeyError) as exc:
            if args.get("mode") not in ("model","candidates"):raise
            view=None;spans={};manifest=None;adapter_error=str(exc)
    result=dict(path=path,raw=raw,header=header,body=body,pin=pin,index=index,
                indexPin=index_pin,view=view,manifest=manifest,spans=spans,records=[],unsupported=[])
    if view is None:
        result["unsupported"].append(dict(reason="typed addresses and object strings require a matching public layout index"))
        if "adapter_error" in locals():result["unsupported"].append(dict(reason=adapter_error,scope="source adapter rejected this index/record set"))
        return result
    for page in view["pages"]:
        for obj in page["objects"]:
            key=(page["title"],obj["key"]);at,size=spans[key];rec=body[at:at+size]
            row=dict(window=key[0],control=key[1],windowId=page["id"],offset=at,length=size,
                     type=rec[2],recordSha256=native.digest(rec),object=obj,raw=rec,strings=[])
            fields=native.fields(rec)
            roles={21:{12:"text"},33:{12:"text",14:"text"},25:{12:"text",14:"text"},23:{13:"text",15:"text"}}
            fonts={21:(13,),33:(13,15),25:(13,15),23:(14,16),29:(24,),30:(24,)}
            permitted=dict(roles.get(rec[2],{}));permitted.update({i:"font" for i in fonts.get(rec[2],())})
            for field,role in permitted.items():
                a,z,text=fields[field]
                row["strings"].append(dict(field=field,role=role,text=text,offset=at+a,end=at+z,
                    encoding="u8" if rec[a+3]<255 else "u16le",utf16Units=len(text.encode("utf-16le"))//2))
            if rec[2] in (23,25,29,30):
                try:
                    if any(fields[j][2] for j in (7,8,9,10)):
                        raise ValueError("Tag/index/indirect binding CStrings are not qualified")
                    spec=dict(obj,span=1 if obj["dataType"]=="BOOL" else typed.TYPES[obj["dataType"]][1])
                    row["binding"]=typed.read_binding(rec,spec)
                    binding=row["binding"];local=binding["device"]=="Local HMI"
                    areas=({"LB"} if local else {"0x","1x"}) if binding["dataType"]=="BOOL" else ({"LW"} if local else {"3x","4x"})
                    if (binding["area"] not in areas or binding["writable"] and binding["area"] in ("1x","3x")
                            or not (0 if local else 1)<=binding["address"]<=65536-binding["span"]):
                        raise ValueError("Actual address area/type/access/span is not qualified")
                    row["addressFields"]=[4,5] if rec[2]==25 else [4]
                except (ValueError,IndexError,KeyError) as exc:
                    row.pop("binding",None)
                    result["unsupported"].append(dict(window=key[0],control=key[1],reason=str(exc)))
            result["records"].append(row)
    return result


def public_record(row):
    return {k:v for k,v in row.items() if k!="raw"}


def candidates(model,kind,term=None):
    if kind=="address":
        rows=[dict(window=r["window"],control=r["control"],recordSha256=r["recordSha256"],
                   offset=r["offset"],binding=r["binding"],fields=r["addressFields"],recognized=True)
              for r in model["records"] if "binding" in r]
        if term is not None:rows=[r for r in rows if str(r["binding"]["address"])==term]
    elif kind=="string":
        rows=[dict(window=r["window"],control=r["control"],recordSha256=r["recordSha256"],recognized=True,**s)
              for r in model["records"] for s in r["strings"] if term is None or s["text"]==term]
        permitted={s["offset"] for r in model["records"] for s in r["strings"]}
        scanned=native_candidates._structured_string_records(model["body"])
        if len(scanned)>100000:raise ValueError("Too many structured string candidates; select a smaller source")
        rows.extend(dict(recognized=False,reason="length prefix only; semantic write role is unqualified",**s)
                    for s in scanned if s["record_offset"] not in permitted and (term is None or s["text"]==term))
        rows.sort(key=lambda s:s.get("offset",s.get("record_offset",0)))
    elif kind in ("text","palette","navigation"):
        if kind=="text" and (not isinstance(term,str) or not term):raise ValueError("Text profile needs an exact term")
        rows=record_profile.locate(model["body"],kind,term)
    else:raise ValueError("Candidate kind: address/string/text/palette/navigation")
    return [dict(record=r,guard=token(len(rows),i,r)) for i,r in enumerate(rows)]


def unchanged(model):
    if files.sha(model["path"])!=model["pin"]:raise ValueError("Source changed during transaction")
    if model["indexPin"] is not None and files.sha(model["index"])!=model["indexPin"]:
        raise ValueError("Source index changed during transaction")
