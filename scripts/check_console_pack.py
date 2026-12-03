# Source: pcyamzguy12138/weintek-hmi-mcp
"""Check the four-page workbook, an unrelated one-pair project and rejected writes."""
from pathlib import Path
from copy import deepcopy
from portable_weintek import engine,design_pack,review,xlsx_input

def check():
    d=Path(__file__).resolve().parents[1]/"examples/packs/heating-console"
    q=engine.load(d/"input.json");assert xlsx_input.read(d/"设备需求.xlsx")==q
    pack=design_pack.load(d/"pack.json")
    info=design_pack.describe(pack)["pageTypes"][-1]
    assert info["readOnly"] and info["maxPairs"]==9
    expanded,missing=design_pack.expand(q,pack);assert not missing
    design,_=review.prepare(expanded)
    assert review.html(design)==(d/"preview.html").read_text("utf8")
    rows=q["页面"][-1]["行"][:2];q["项目名"]="输送站"
    q["页面"]=[dict(窗口="现场信号",标题="现场信号",页型="I/O监视",行=rows)]
    q["来源窗口"]="现场信号"
    pins=sorted(q["点位"][-2:],key=lambda r:r["权限"]!="只读")
    assert all(x["类型"]=="BOOL" for x in pins)
    for i,(r,p) in enumerate(zip(rows,pins,strict=True)):
        r["点位"]=p["名称"]=("到位检测","请求放行")[i];p["地址"]=str(201+i)
    q["点位"]=pins;converted,missing=design_pack.expand(q,pack);assert not missing
    model=review.prepare(converted)[0]["pages"]
    actual={o["point"]:(o["kind"],o["address"]) for o in model[0]["objects"] if "point" in o and not o.get("clock")}
    assert actual=={"到位检测":("指示灯",201),"请求放行":("指示灯",202)}
    bad=deepcopy(converted);bad["页面"][0]["行"][1]["控件"]="切换"
    try:review.prepare(bad)
    except ValueError as e:assert "应使用指示灯" in str(e)
    else:raise AssertionError("I/O monitor accepted a write action")
    print("通过：示例 Excel/JSON/HTML 一致，独立设备改名换址复用，监视页拒绝写操作。")

if __name__=="__main__":check()
