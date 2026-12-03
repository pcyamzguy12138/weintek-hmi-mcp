# Source: pcyamzguy12138/weintek-hmi-mcp
"""Authenticate reviewed public modules by full CMTP reconstruction, not labels.

Local-edit adoption requires a CURRENT matching index. Only representable
rectangle/uniform-font/literal-text/explicit-navigation/coherent-limit edits
are candidates. A complete second byte reconstruction is mandatory afterward.
"""
import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory

if __package__:
    from . import engine,native,review,source_view
else:
    import engine,native,review,source_view


def digest(value):return native.digest(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode())


def read(path,limit=64*1024**2):
    p=Path(path).resolve(strict=True)
    if not p.is_file() or not 0<p.stat().st_size<=limit:raise ValueError("module input is absent, empty or too large")
    return p,p.read_bytes()


def index_identity(index):
    result=copy.deepcopy(index)
    for objects in result["pages"].values():
        for entry in objects.values():entry.pop("origin",None)
    return result


def model(q):return engine.plan(q,engine.profiles()[q["母版"]],origins=True)


def rebuild(q,template_path):
    with TemporaryDirectory(prefix="module-cert-") as temp:
        p=engine.build(dict(request=q,dest=Path(temp)/"build",template_path=template_path))["project"]
        return Path(p).read_bytes(),engine.load(Path(p).with_name("layout-index.json")),source_view.records(p)[0]


def adopt(q,expected,actual):
    candidate=copy.deepcopy(q);changes=[]
    old={(p["title"],o["key"]):o for p in expected["pages"] for o in p["objects"]}
    new={(p["title"],o["key"]):o for p in actual["pages"] for o in p["objects"]}
    if set(old)!=set(new):raise ValueError("local edit changed object/page identities")
    pages={p["窗口"]:p for p in candidate["页面"]};ids={p["id"]:p["title"] for p in actual["pages"]}
    planned=model(q)[0];planned_objs={(p["title"],o["key"]):o for p in planned for o in p["objects"]}
    limit_changes={}
    for key,a in new.items():
        b=old[key];page=pages[key[0]];kind=b["kind"];fields={k for k in set(a)|set(b) if a.get(k)!=b.get(k)}
        fields-={"recordSha256","origin"}
        if not fields:continue
        if fields-{"rect","fonts","text","target","limits"}:raise ValueError("local edit is outside the representable whitelist: "+str(key))
        if a["kind"]!=kind:raise ValueError("local control type change is not allowed")
        entry=page.setdefault("控件调整",{}).setdefault(key[1],{})
        if "rect" in fields:entry["矩形"]=copy.deepcopy(a["rect"])
        if "fonts" in fields:
            old_fonts=b.get("fonts",[]);new_fonts=a.get("fonts",[])
            if len(old_fonts)!=len(new_fonts) or not new_fonts:raise ValueError("unsupported local font layout")
            st={}
            for attr,prop in (("family","字体"),("size","字号"),("color","文字色")):
                if [f[attr] for f in old_fonts]!=[f[attr] for f in new_fonts]:
                    values={f[attr] for f in new_fonts}
                    if len(values)!=1:raise ValueError("per-state font differences cannot be expressed by one public style")
                    st[prop]=next(iter(values))
            if st:entry.setdefault("样式",{}).update(st)
            # Font anchor translation is allowed only if the final byte rebuild
            # proves the public rectangle/style writer reproduced it exactly.
        origin=planned_objs[key]["origin"].split("/")
        if "text" in fields:
            if kind!="文本":raise ValueError("local captions on action controls are not in this whitelist")
            if key[1]=="标题":page["标题"]=a["text"]
            elif len(origin)==5 and origin[3]=="行":
                row=page["行"][int(origin[4])]
                if "文本" in row:row["文本"]=a["text"]
                elif "点位" in row and key[1].endswith(".标签"):
                    suffix=" ("+row["单位"]+")" if "单位" in row else ""
                    if suffix and not a["text"].endswith(suffix):raise ValueError("unit-bearing local label changed its unit")
                    row["标签"]=a["text"][:-len(suffix)] if suffix else a["text"]
                else:raise ValueError("operation-generated local text is not adoptable")
            else:raise ValueError("unmapped local text edit")
        if "target" in fields:
            if kind!="换页" or a["target"] not in ids or "按钮" not in page:raise ValueError("local navigation needs an explicit managed button/target")
            button=next((v for v in page["按钮"] if "按钮."+v.get("标识",v["名称"])==key[1]),None)
            if not button:raise ValueError("unmapped navigation button")
            button["目标窗口"]=ids[a["target"]]
        if "limits" in fields:
            if kind!="数值输入":raise ValueError("local limits require a native numeric input")
            point=planned_objs[key].get("point")
            if point not in {p["名称"] for p in candidate["点位"]}:raise ValueError("internal-operation limits are not adoptable")
            limits=a["limits"]
            if point in limit_changes and limit_changes[point]!=limits:raise ValueError("local same-point input limits disagree")
            limit_changes[point]=limits
        changes.append(dict(window=key[0],control=key[1],fields=sorted(fields),beforeRecordSha256=b["recordSha256"],actualRecordSha256=a["recordSha256"]))
    for point,limits in limit_changes.items():
        peers=[o for key,o in new.items() if planned_objs[key].get("point")==point and o["kind"]=="数值输入"]
        if any(o["limits"]!=limits for o in peers):raise ValueError("local limits do not agree at all same-point input locations")
        row=next(p for p in candidate["点位"] if p["名称"]==point)
        if row.get("类型","UINT16")!="FLOAT32":
            if any(not float(v).is_integer() for v in limits):raise ValueError("fractional native bounds for integer point")
            limits=list(map(int,limits))
        row["下限"],row["上限"]=limits
    return candidate,changes


def authenticate(module,template_path):
    engine.keys(module,("id","review_dir","confirmed_sha256","project","index","source_sha256"),
                ("index_sha256","adopt_gui","runtime","compile_receipt"))
    if type(module.get("adopt_gui",False)) is not bool:raise ValueError("adopt_gui must be boolean")
    root=Path(module["review_dir"]).resolve(strict=True)
    files={};snapshots={}
    for name in ("需求.json","布局.json","核对版本.json","预览.html"):
        p,b=read(root/name,32*1024**2);snapshots[str(p)]=native.digest(b);files[name]=p
    q=engine.load(files["需求.json"]);design,_=review.prepare(q)
    stored_design=engine.load(files["布局.json"]);stored_html=files["预览.html"].read_text("utf8")
    # Reuse the published review fingerprint formula on the STORED preview.
    # A renderer-only version change must not erase an already pinned review.
    pin=digest([q,stored_design,native.digest(stored_html.encode())])
    if (pin!=module["confirmed_sha256"] or engine.load(files["核对版本.json"])!={"sha256":pin}
            or stored_design!=design):
        raise ValueError("review content/confirmation SHA mismatch: "+module["id"])
    src,raw=read(module["project"]);ip,iraw=read(module["index"],16*1024**2)
    if native.digest(raw)!=module["source_sha256"]:raise ValueError("source SHA guard mismatch: "+module["id"])
    if module.get("index_sha256",native.digest(iraw))!=native.digest(iraw):raise ValueError("index SHA guard mismatch")
    snapshots.update({str(src):native.digest(raw),str(ip):native.digest(iraw)})
    actual,spans,_,index=source_view.records(src,ip)
    rebuilt,expected_index,expected_view=rebuild(q,template_path)
    effective=copy.deepcopy(q);edits=[];reason=None
    if raw!=rebuilt:
        if module.get("adopt_gui"):
            try:
                effective,edits=adopt(q,expected_view,actual)
                rebuilt,expected_index,_=rebuild(effective,template_path)
                if raw!=rebuilt:raise ValueError("candidate requirement cannot reproduce all actual bytes; unknown/private differences remain")
            except (ValueError,KeyError,TypeError) as exc:reason=str(exc)
        else:reason="reviewed requirement cannot reconstruct actual CMTP; local adoption was not enabled"
    bytes_matched=raw==rebuilt
    index_matched=index_identity(index)==index_identity(expected_index)
    if reason is None and not index_matched:reason="index payload/semantic object identities do not match independently rebuilt index"
    receipt=None
    if ("runtime" in module)!=("compile_receipt" in module):raise ValueError("runtime and compile_receipt must be supplied together")
    if "runtime" in module:
        rp,rb=read(module["runtime"],512*1024**2);cp,cb=read(module["compile_receipt"],8*1024**2);r=engine.load(cp)
        snapshots.update({str(rp):native.digest(rb),str(cp):native.digest(cb)})
        if r.get("ok") is not True or type(r.get("errors")) is not int or r["errors"]!=0 or r.get("sourceSha256")!=native.digest(raw) or r.get("runtimeSha256")!=native.digest(rb):
            raise ValueError("supplied compile receipt is not this exact CMTP/CXOB pair")
        if __package__:from . import runtime_records
        else:import runtime_records
        _,archive=runtime_records.archive(rp)
        receipt=dict(sourceSha256=native.digest(raw),runtimeSha256=native.digest(rb),receiptSha256=native.digest(cb),
                     projectMemberSha256=archive["projectSha256"],pairMatched=True,signerAuthenticated=False,officialOriginVerified=False,
                     scope="hash-pair consistency of supplied receipt only; compiler provenance not independently attested")
    report=dict(id=module["id"],authenticated=reason is None,reason=reason,reviewSha256=pin,originalRequestSha256=digest(q),
        effectiveRequestSha256=digest(effective),sourceSha256=native.digest(raw),indexSha256=native.digest(iraw),
        reconstructedSha256=native.digest(rebuilt),fullSourceBytesMatched=bytes_matched,indexPayloadMatched=index_matched,
        adoptedEdits=edits if reason is None else [],effectiveRequestWasReviewed=not edits and reason is None,
        reviewTemplateMatchesCurrent=stored_html==review.html(design),
        reviewConfirmationEvidence="caller-supplied pinned review bundle; human interaction is not independently attested",
        localEditOrigin="actual indexed record changes; no assertion that a GUI produced them",compileReceipt=receipt,
        snapshots=snapshots,originMetadataIsDeclaration=True)
    return dict(id=module["id"],q=effective,view=actual,spans=spans,raw=raw,index=index,project=str(src),report=report)


def unchanged(modules):
    for m in modules:
        for path,pin in m["report"]["snapshots"].items():
            _,raw=read(path,512*1024**2)
            if native.digest(raw)!=pin:raise ValueError("source/review/receipt changed during merge: "+path)
