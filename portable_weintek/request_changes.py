# Source: pcyamzguy12138/weintek-hmi-mcp
"""Apply reviewed per-discipline changes against the same immutable requirement baseline."""
import copy
import hashlib
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

if __package__:from . import engine,review
else:import engine,review


def digest(q):
    return hashlib.sha256(json.dumps(q,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode()).hexdigest()


def parts(path):
    if not isinstance(path,str) or not path.startswith("/") or re.search(r"~(?![01])",path):raise ValueError("字段位置须为 JSON Pointer，如 /点位/2/上限")
    return [v.replace("~1","/").replace("~0","~") for v in path[1:].split("/")]


def key(a,k):
    if isinstance(a,list):
        if not re.fullmatch(r"0|[1-9][0-9]*",k) or int(k)>=len(a):raise ValueError("数组行号不存在："+k)
        return int(k)
    if not isinstance(a,dict):raise ValueError("该位置不是可寻址的容器")
    return k


def apply(args):
    engine.keys(args,("request_path","packages","dest"),("expected_request_sha256",))
    base=engine.load(args["request_path"]);pin=digest(base)
    if args.get("expected_request_sha256",pin)!=pin:raise ValueError("需求基线版本不符")
    packages=args["packages"]
    if not isinstance(packages,list) or not 1<=len(packages)<=32:raise ValueError("需要 1~32 份专业变更")
    q=copy.deepcopy(base);claimed=[];edits=[];owners=set()
    for pkg in packages:
        engine.keys(pkg,("owner","changes"));owner=engine.text(pkg["owner"],64)
        if owner in owners:raise ValueError("专业来源重名："+owner)
        owners.add(owner)
        if not isinstance(pkg["changes"],list) or not 1<=len(pkg["changes"])<=200:raise ValueError("每份变更需要 1~200 行")
        for row,c in enumerate(pkg["changes"],1):
            op=c.get("op","replace");path=c["path"];p=tuple(parts(path))
            if op not in ("replace","add","remove"):raise ValueError("操作支持 replace、add、remove")
            req={"path"}|({"before"} if op!="add" else set())|({"value"} if op!="remove" else set())
            engine.keys(c,req,("op",))
            obj=q
            for k in p[:-1]:obj=obj[key(obj,k)]
            # An insertion/deletion shifts array indices: reserve that entire array.
            span=p[:-1] if isinstance(obj,list) and op in ("add","remove") else p
            if any(span[:len(t)]==t or t[:len(span)]==span for t in claimed):raise ValueError("变更位置冲突（含父项/数组移位）："+path)
            claimed.append(span)
            if op=="add":
                if isinstance(obj,list):
                    if p[-1]!="-":raise ValueError("数组新增须使用 /- 追加，或一次替换经核对的整个数组")
                    obj.append(copy.deepcopy(c["value"]))
                else:
                    k=key(obj,p[-1])
                    if k in obj:raise ValueError("新增字段已经存在："+path)
                    obj[k]=copy.deepcopy(c["value"])
            else:
                k=key(obj,p[-1])
                if digest(obj[k])!=digest(c["before"]):raise ValueError("原值与专业变更单不符："+path)
                if op=="remove":del obj[k]
                else:obj[k]=copy.deepcopy(c["value"])
            edits.append(dict(owner=owner,row=row,**c))
    out=Path(args["dest"]).resolve()
    if out.exists():raise ValueError("核对目录必须是新目录")
    out.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as temp:
        d=Path(temp)/"review";r=review.export(dict(request=q,dest=d))
        proof=dict(baseRequestSha256=pin,requestSha256=digest(q),reviewSha256=r["reviewSha256"],changes=edits)
        (d/"变更来源.json").write_text(json.dumps(proof,indent=2,ensure_ascii=False),encoding="utf8")
        d.rename(out)
    return dict(reviewDir=str(out),reviewSha256=r["reviewSha256"],preview=str(out/"预览.html"),changes=len(edits),requestSha256=digest(q))
