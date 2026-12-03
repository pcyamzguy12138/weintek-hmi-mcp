# Source: pcyamzguy12138/weintek-hmi-mcp
"""Named local-bit gates for generated toggle switches on the clean template."""
import copy
import json
if __package__:from . import native
else:import native

SHEET="控件条件"
COLS={"控件","条件点","启用值","不满足时"}


def attach(page,objects,points,profile):
    rows=page.get(SHEET,[])
    if not isinstance(rows,list) or len(rows)>64:raise ValueError("控件条件应为最多 64 条规则")
    by_key={o["key"]:o for o in objects};used=set()
    for row in rows:
        if not isinstance(row,dict) or set(row)!=COLS or not all(isinstance(v,str) for v in row.values()):
            raise ValueError("控件条件需要控件、条件点、启用值和不满足时")
        o=by_key.get(row["控件"]);point=row["条件点"];b=points.get(point,{})
        if profile["id"]!="clean-lab" or not o or (o["kind"],o.get("device"),o.get("area"))!=("切换","Local HMI","LB"):
            raise ValueError("目前条件规则仅适用于 clean-lab 的本机 LB 切换按钮："+row["控件"])
        if (b.get("dataType"),b.get("device"),b.get("area"))!=("BOOL","Local HMI","LB"):
            raise ValueError("条件点必须是已声明的本机 LB 位："+point)
        if o.get("condition") or point==o["point"]:raise ValueError("重复规则或使用按钮自身点位作条件")
        if row["启用值"] not in ("ON","OFF") or row["不满足时"] not in ("隐藏","禁用"):raise ValueError("启用值为 ON/OFF，不满足时为隐藏/禁用")
        o["condition"]=dict(point=point,area="LB",device="Local HMI",address=b["address"],enableOn=row["启用值"]=="ON",hide=row["不满足时"]=="隐藏")
        used.add(point)
    return used


def flatten(project):
    q=copy.deepcopy(project);rows=[]
    for p in q["页面"]:
        if p.get(SHEET):
            rows.extend({"窗口":p["窗口"],**r} for r in p.pop(SHEET))
    return q,rows


def restore(q,rows):
    pages={p["窗口"]:p for p in q["页面"]}
    if not isinstance(rows,list) or len(rows)>64*len(pages) or any(p.get(SHEET) for p in pages.values()):
        raise ValueError("控件条件表重复或超出容量")
    for r in rows:
        if not isinstance(r,dict) or r.keys()!=COLS|{"窗口"} or not all(isinstance(v,str) for v in r.values()) or r["窗口"] not in pages:raise ValueError("无效的控件条件表行")
        pages[r["窗口"]].setdefault(SHEET,[]).append({k:v for k,v in r.items() if k!="窗口"})
    return q


def _layout(r):
    f=native.fields(r)
    if r[2] not in (25,27) or len(f)<16 or f[3][2]!="Local HMI" or r[f[4][0]-1]!=0 or f[10][2]:
        raise ValueError("不是已适配的本机位条件原型")
    return f,f[10][1]+32


def write(r,cond):
    f,pos=_layout(r)
    if r[pos] not in (0,2) or f[6][2]!="0":raise ValueError("按钮原型已有未知启用条件")
    flags=1 | (2 if cond["hide"] else 0) | (0 if cond["enableOn"] else 8)
    return native.splice(r,[(*f[6][:2],native.string(str(cond["address"]))),(pos,pos+1,bytes([flags]))])


def read(r):
    f=native.fields(r);pos=f[10][1]+32
    if not r[pos]&1:return None
    _layout(r);flags=r[pos]
    if flags not in (1,3,9,11) or not f[6][2].isascii() or not f[6][2].isdecimal():
        raise ValueError("不支持的位条件行为或寄存器")
    return dict(device="Local HMI",area="LB",address=int(f[6][2]),enableOn=not bool(flags&8),hide=bool(flags&2))


def apply(project,gates):
    if __package__:from . import source_view
    else:import source_view
    _,spans,raw,index=source_view.records(project);head,b=native.decode(raw);edits=[]
    for (page,key),rule in gates.items():
        a,l=spans[page,key];rec=write(b[a:a+l],rule);edits.append((a,a+l,rec))
        index["pages"][page][key].update(length=len(rec),sha=native.digest(rec))
    out=native.encode(head,native.splice(b,edits));index["sourceSha256"]=native.digest(out)
    project.write_bytes(out);project.with_name("layout-index.json").write_text(json.dumps(index,ensure_ascii=False,indent=2),"utf8")
    view=source_view.inspect(project)
    actual={(p["title"],o["key"]):o["condition"] for p in view["pages"] for o in p["objects"] if "condition" in o}
    if actual!={k:{f:x for f,x in v.items() if f!="point"} for k,v in gates.items()}:raise ValueError("原生条件读回不同于需求")
    return out
