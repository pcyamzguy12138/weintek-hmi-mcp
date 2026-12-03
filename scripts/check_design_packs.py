# Source: pcyamzguy12138/weintek-hmi-mcp
"""Exercise the published MCP entry point with independent pack files and real point lists."""
import copy
import json
import os
from pathlib import Path
from unittest.mock import patch
from catalog import ROOT, rpc
from portable_weintek import xlsx_input


def call(mode,**args):
    _,reply=rpc("tools/call",dict(name="hmi_engineering_pipeline",arguments=dict(mode=mode,**args)))
    assert not reply.get("isError"),reply
    return json.loads(reply["content"][0]["text"])


def check_focus(project,base):
    def ask(name,must_fail=False,**args):
        _,reply=rpc("tools/call",dict(name=name,arguments=dict(project=str(project),**args)))
        assert bool(reply.get("isError"))==must_fail,reply
        if not must_fail:return json.loads(reply["content"][0]["text"])
    def query(intent,**kw):return ask("hmi_inspect_project",window="温度参数",intent=intent,**kw)
    selector=dict(group="温度参数",row=8,role="feedback")
    point=query("binding",selector=selector)
    assert point["status"]=="ok" and point["binding"]==dict(device="Local HMI",area="LW",address=408,dataType="UINT16",writable=False,decimals=0)
    assert query("layout")["groups"][0]["rowCount"]==8
    assert query("detail",selector=selector)["control"]["key"]==point["control"]
    assert query("binding",selector=dict(selector,row=9))["status"]=="not-found"
    assert query("binding",selector={"control":"标题"})["status"]=="not-bound"
    target=dict(window="温度参数",group="温度参数",role="feedback",rows=list(range(1,9)),style={"文字对齐":"右对齐"})
    opts=dict(expected_sha256=point["sourceSha256"])
    for spec in (dict(target,rows=[1,9]),dict(target,role="setpoint"),dict(target,rows=[8,8])):
        ask("hmi_patch_controls",must_fail=True,group_edit=spec,dest=str(base/"reject"),**opts)
        assert not (base/"reject").exists()
    edit=ask("hmi_patch_controls",group_edit=target,dest=str(base/"right"),**opts)
    assert edit["changedControls"]==8 and not edit["audit"]["bindingChanges"] and not edit["audit"]["nonTargetRecordChanges"]
    assert Path(edit["comparison"]).is_file()
    ledger=json.loads(Path(edit["receipt"]).read_text("utf8"))
    for item in ledger["objects"]:
        a,b=item["before"],item["after"]
        assert a["rect"]==b["rect"] and b["numericFormatMode"]==(1 if a["numericFormatMode"]==1 else 2)
        assert b["fonts"][0]["position"][0]==b["rect"][2]-75


def check(folder,native=False,factory=None):
    root=ROOT/"examples/packs";base=folder/"packs";base.mkdir()
    size=lambda x:len(json.dumps(x,ensure_ascii=False,separators=(",",":")).encode("utf8"))
    _,full=rpc("tools/list")
    for route in ("new","change","check"):
        with patch.dict(os.environ,{"WEINTEK_HMI_ROUTE":route}):
            _,listing=rpc("tools/list");tools=listing["tools"]
            assert {t["name"] for t in tools}==set(call("guide",route=route)["routes"][route]["tools"])|{"hmi_engineering_pipeline"}
            assert all("readOnlyHint" in t["annotations"] and t["_meta"]["weintek-hmi/effects"] for t in tools)
            print(f"stdio {route}: {len(tools)}/{len(full['tools'])} tools; {size(listing)}/{size(full)} UTF-8 bytes")
    for name,pages,color in (("heating",3,"#21554b"),("pumps",2,"#273e69")):
        pack=root/name/"pack.json";q=json.loads((root/name/"input.json").read_text("utf8"))
        assert xlsx_input.read(root/name/"设备需求.xlsx")==q
        assert call("inspect-pack",pack_path=str(pack))["profile"]==q["母版"]
        xl=base/(name+".xlsx")
        xlsx_input.write(q,xl,engineering_tables=True,feature_tables=True)
        assert xlsx_input.read(xl)==q
        result=call("prepare",workbook=str(xl),pack_path=str(pack),dest=str(base/name),excel=True)
        assert result["ok"],result.get("feasibility")
        d=Path(result["reviewDir"]);canonical=json.loads((d/"需求.json").read_text("utf8"))
        assert (d/"预览.html").read_text("utf8")==(root/name/"preview.html").read_text("utf8")
        assert xlsx_input.read(result["excel"])==canonical
        assert len(canonical["页面"])==pages and all("页型" not in p for p in canonical["页面"])
        if native:
            out=base/(name+"-source")
            result=call("deliver",review_dir=str(d),confirmed_sha256=result["reviewSha256"],dest=str(out),
                        **({"template_path":str(factory)} if factory else {}))
            assert result["ok"],result.get("error")
            report=json.loads((out/"竣工/as-built.json").read_text("utf8"))
            objs={o["key"]:o for p in report["source"]["pages"] for o in p["objects"]}
            feedback=objs["组.温度参数.8.实际" if name=="heating" else "组.泵组操作.2.反馈"]
            assert feedback["address"]==(408 if name=="heating" else 142) and not feedback["writable"]
            assert any(f["color"].lower()==color for o in objs.values() for f in o.get("fonts",[]))
            if name=="heating":check_focus(out/"工程/Demo.cmtp",base)
        if name=="heating":
            missing=copy.deepcopy(q);missing["点位"]=[p for p in missing["点位"] if p["名称"]!="温区8反馈"]
            blocked=base/"missing";a=call("prepare",request=missing,pack_path=str(pack),dest=str(blocked))
            assert not a["ok"] and not blocked.exists()
            assert a["missingBindings"]==[dict(window="温度参数",role="实际点",point="温区8反馈",reason="点位未声明")]
            no_address=copy.deepcopy(q)
            next(p for p in no_address["点位"] if p["名称"]=="温区8反馈").pop("地址")
            a=call("coverage",request=no_address,pack_path=str(pack))
            assert not a["ok"] and a["missingBindings"][0]["reason"]=="未填写：地址"
        # A common actuator page can use either company's type without changing the device semantics.
        drive=next(p for p in q["页面"] if p["页型"]=="执行器")
        only=dict(q,页面=[drive],点位=[p for p in q["点位"] if p["名称"].startswith("驱动")])
        alternate=root/("pumps" if name=="heating" else "heating")/"pack.json"
        swap=call("prepare",request=only,pack_path=str(alternate),dest=str(base/(name+"-swap")))
        assert swap["ok"],swap.get("feasibility")
        new=json.loads((Path(swap["reviewDir"])/"需求.json").read_text("utf8"))
        assert new["点位"]==only["点位"] and new["功能需求"][0]["动作"]==drive["动作"]
        assert new["样式"]["文字色"].lower()!=color
    print("通过：两包、两种设备、可编辑 Excel、单点缺项、跨包换风格不换点位或动作。")
