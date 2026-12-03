# Source: pcyamzguy12138/weintek-hmi-mcp
"""Exercise ordinary orders independently of the dedicated six-zone example."""
import copy
import json
from portable_weintek import engine, engineering_flow, native, xlsx_input


def capacity_request(starter,profile,count,shortcuts=False):
    q=copy.deepcopy(starter);q["母版"]=profile["id"]
    q["页面"]=q["页面"][:count]+[{"窗口":f"页面{i}","标题":f"Screen {i:03d}","行":[{"点位":"目标值","控件":"数显"}]}
                                for i in range(3,count+1)]
    if shortcuts:
        q["页面"][0]["标题"]="Screen 001"
        for i,color in ((0,"#a81e46"),(39,"#196c53"),(40,"#344fbe"),(99,"#883388")):
            q["页面"][i].setdefault("控件调整",{})["标题"]={"样式":{"文字色":color,"字号":28}}
        for i,target in ((0,39),(40,99)):
            pg=q["页面"][i];pg["按钮"]=engine.default_buttons(q,pg["窗口"],profile)+[
                {"名称":f"Go {target+1}","目标窗口":q["页面"][target]["窗口"]}]
    return q


def build_case(q,profile,case,factory=None):
    model=engine.plan(q,profile)[0]
    case.mkdir(parents=True)
    book = case / "engineer.xlsx"
    xlsx_input.write(q,book,engineering_tables=True,feature_tables=True)
    prep = engineering_flow.run(dict(mode="prepare",workbook=str(book),dest=str(case/"review")))
    assert prep["ok"], prep.get("feasibility")
    assert "sixPageLocalDemo" not in engine.load(case/"review/布局.json")
    result = engineering_flow.run(dict(mode="deliver",review_dir=prep["reviewDir"],confirmed_sha256=prep["reviewSha256"],
        target="source",dest=str(case/"delivered"),**({"template_path":str(factory)} if factory else {})))
    assert result["ok"], result.get("error")
    report = json.loads((case/"delivered/竣工/as-built.json").read_text("utf8"))
    actual = report["source"]["pages"]
    assert report["layoutAudit"]["ok"] and [(p["id"],p["title"]) for p in actual]==[(p["id"],p["title"]) for p in model]
    if len(model)==100:
        assert [p["id"] for p in actual]==[*range(10,50),*range(100,160)]
        links=lambda pages:[(p["id"],o["key"],o["target"]) for p in pages for o in p["objects"] if "target" in o]
        assert links(actual)==links(model)==links(engine.load(case/"review/布局.json")["pages"])
        data=native.decode((case/"delivered/工程/Demo.cmtp").read_bytes())[1]
        assert data.count(native.P(1)+native.string("Keypad 1 - Integer"))==1
    return case/"delivered/工程/Demo.cmtp"


def check(root, folder, cli, build_native, factory):
    starter = engine.load(root / "examples/starter/request.json")
    assert xlsx_input.read(root / "examples/starter/工程师起步表.xlsx") == starter
    workbook = folder / "starter.xlsx"
    start = cli("init", "--workbook", workbook)
    assert start.returncode == 0 and xlsx_input.read(workbook) == starter, start.stderr
    for profile in engine.profiles().values():
        for count in (1, 7, 8, 40, 41, 100, 101):
            q=capacity_request(starter,profile,count)
            if count == 101:
                try: engine.plan(q,profile)
                except ValueError as exc:
                    assert "页面数量" in str(exc), str(exc)
                else: raise AssertionError("101 页应被拒绝")
                continue
            model = engine.plan(q,profile)[0]
            assert len(model) == count
            links = {p["id"]:{o["target"] for o in p["objects"] if o["kind"]=="换页"} for p in model}
            assert all(i not in v and len(v)<=profile["maxButtons"] and v<=links.keys() for i,v in links.items())
            for begin in links:
                reached = {begin}
                while True:
                    more = set().union(*(links[i] for i in reached))-reached
                    if not more: break
                    reached.update(more)
                assert len(reached)==count
            if not build_native or (count!=100 and not (count==7 and profile["id"]=="clean-lab")): continue
            if factory and profile["id"]!="clean-lab": continue
            case = folder / (profile["id"]+"-"+str(count))
            build_case(q,profile,case,factory)
    print("通过：起步 Excel、双母版 1/7/8/40/41/100 页导航与 101 页拒绝。" +
          ("已从 Excel 生成并读回 7 页和母版边界 CMTP。" if build_native else ""))
