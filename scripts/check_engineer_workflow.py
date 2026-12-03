# Source: pcyamzguy12138/weintek-hmi-mcp
"""One end-to-end engineering example for grouped menus, model advice and durable edits."""
import argparse
import copy
import json
from pathlib import Path
import re
from xml.etree import ElementTree as ET
from zipfile import ZipFile
from catalog import ROOT,rpc
from portable_weintek import engine,group_navigation,model_advice,source_view,xlsx_input


def tool(name,fail=False,**args):
    _,reply=rpc("tools/call",dict(name=name,arguments=args))
    assert bool(reply.get("isError"))==fail,reply
    return None if fail else json.loads(reply["content"][0]["text"])


def flow(mode,**kw):return tool("hmi_engineering_pipeline",mode=mode,**kw)


def sheet_gap(src,dest,title):
    # Put blank rows before the data without changing engineer sequence numbers.
    with ZipFile(src) as zin,ZipFile(dest,"x") as zout:
        book=ET.fromstring(zin.read("xl/workbook.xml"))
        sheet=next(s for s in book.iter() if s.get("name")==title)
        rid=next(v for k,v in sheet.attrib.items() if k.endswith("}id"))
        rel=next(r for r in ET.fromstring(zin.read("xl/_rels/workbook.xml.rels")) if r.get("Id")==rid)
        path=rel.get("Target").lstrip("/")
        if not path.startswith("xl/"):path="xl/"+path
        for entry in zin.infolist():
            data=zin.read(entry.filename)
            if entry.filename==path:
                tree=ET.fromstring(data)
                for row in tree.iter(xlsx_input.Q+"row"):
                    n=int(row.get("r"))
                    if n<2:continue
                    row.set("r",str(n+5))
                    for c in row:c.set("r",re.sub(r"\d+$",str(n+5),c.get("r")))
                data=ET.tostring(tree,encoding="utf8")
            zout.writestr(entry,data)


def check(folder,native=False,factory=None):
    base=folder/"engineer-workflow";base.mkdir()
    starter=engine.load(ROOT/"examples/starter/request.json");prof=engine.profiles()["clean-lab"]
    many=copy.deepcopy(starter);many["页面"]=[dict(窗口=f"设备{i}",标题=f"设备{i}",工段=f"段{i//7}",行=[]) for i in range(50)]
    _,graph=group_navigation.expand(many,prof)
    assert not graph["unreachable"] and len(graph["groups"])==50
    assert all(len(v)<=6 for v in graph["links"].values()) and len({r["directory"] for r in graph["groups"]})>1
    for a in graph["groups"]:assert a["menu"] in graph["links"][a["page"]] and a["page"] in graph["links"][a["menu"]]
    big=copy.deepcopy(many);big["页面"]=[dict(窗口=f"P{i}",标题=f"P{i}",工段="工段",行=[]) for i in range(100)]
    rejected=flow("prepare",request=big,dest=str(base/"too-many"))
    assert not rejected["ok"] and "100" in str(rejected["feasibility"]["blockers"]) and not (base/"too-many").exists()
    isolated=copy.deepcopy(starter);isolated["页面"][0]["按钮"]=[]
    assert flow("assess",request=isolated)["navigation"]["unreachable"]==["参数"]
    bad=copy.deepcopy(starter);bad["通讯"]=[dict(动作="新增设备",设备名="PLC1",驱动="Unregistered example",传输="tcp",IP="192.0.2.9",端口=502,站号=1)]
    xlsx_input.write(bad,base/"unsupported.xlsx",engineering_tables=True,feature_tables=True)
    sheet_gap(base/"unsupported.xlsx",base/"driver-row-7.xlsx","通讯设备")
    adverse=flow("assess",workbook=str(base/"driver-row-7.xlsx"),dest=str(base/"driver-advice"))
    e=next(x for x in adverse["modelAssessment"]["items"] if x["path"]=="/通讯/0")
    assert not adverse["ready"] and e["status"]==model_advice.MANUAL and e["source"]==dict(path="/通讯/0",sheet="通讯设备",row=7)
    bad["母版"]="unregistered";assert any(r["path"]=="/母版" and r["status"]==model_advice.MANUAL for r in flow("assess",request=bad)["modelAssessment"]["items"])
    heat=ROOT/"examples/packs/heating";q=engine.load(heat/"input.json")
    for pg in q["页面"]:pg["工段"]="热工" if pg["窗口"]!="传动巡检" else "传动"
    xlsx_input.write(q,base/"engineer.xlsx",engineering_tables=True,feature_tables=True)
    opt=dict(workbook=str(base/"engineer.xlsx"),pack_path=str(heat/"pack.json"))
    prep=flow("prepare",**opt,dest=str(base/"review"));assert prep["ok"],prep
    groups=engine.load(prep["assessmentFiles"]["navigation"]);assert groups["windowCount"]==6 and not groups["unreachable"]
    assert not list((base/"review").glob("*.xlsx"))
    if not native:return
    factory_arg={"template_path":str(factory)} if factory else {}
    def build(review,dest):
        r=flow("deliver",review_dir=review["reviewDir"],confirmed_sha256=review["reviewSha256"],dest=str(dest),**factory_arg)
        assert r["ok"],r.get("error");return r
    old=build(prep,base/"original");view=source_view.inspect(old["project"])
    edit=tool("hmi_patch_controls",project=old["project"],expected_sha256=view["sourceSha256"],dest=str(base/"edited"),
              group_edit=dict(window="温度参数",group="温度参数",role="feedback",rows=list(range(1,9)),style={"文字对齐":"右对齐"}))
    changes=engine.load(edit["changeSet"])
    select=[{k:v for k,v in c.items() if k in ("window","control")} for c in changes["items"][:2]]
    small=flow("merge-changes",**opt,change_set=edit["changeSet"],select=select,dest=str(base/"two"),**factory_arg)
    assert small["merged"]==2 and not small["excel"] and not list((base/"two").glob("*.xlsx"))
    stale=copy.deepcopy(q);stale["页面"][0]["标题"]="另一版"
    tool("hmi_engineering_pipeline",True,mode="merge-changes",request=stale,pack_path=opt["pack_path"],change_set=edit["changeSet"],dest=str(base/"stale"),**factory_arg)
    assert not (base/"stale").exists()
    all8=flow("merge-changes",**opt,change_set=edit["changeSet"],dest=str(base/"merged"),excel=True,**factory_arg)
    assert all8["merged"]==8 and all8["rebuiltSha256"]==edit["resultSha256"] and all8["deviceRequest"]
    assert xlsx_input.read(all8["excel"])==engine.load(all8["request"])
    rev=flow("prepare",request_path=all8["deviceRequest"],pack_path=opt["pack_path"],dest=str(base/"final-review"))
    final=build(rev,base/"final")
    assert source_view.inspect(final["project"])["sourceSha256"]==edit["resultSha256"] and not all8["audit"]["bindingChanges"]
    print("Grouped navigation, actual Excel row, selected merge, stale rejection, eight native records and final project: OK")

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--out",type=Path,required=True);p.add_argument("--native",action="store_true")
    args=p.parse_args();args.out.mkdir(parents=True,exist_ok=False);check(args.out.resolve(),args.native)
