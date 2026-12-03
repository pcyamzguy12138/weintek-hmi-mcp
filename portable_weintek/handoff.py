# Source: pcyamzguy12138/weintek-hmi-mcp
"""Trace engineering rows to reconstructed native records, then export or transfer the result."""
import hashlib
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import zipfile

if __package__:
    from . import engine,native,source_view,project_ops,typed_controls,request_changes,review,intake
else:
    import engine,native,source_view,project_ops,typed_controls,request_changes,review,intake


def sha(path):
    h=hashlib.sha256()
    with Path(path).open("rb") as f:
        while chunk:=f.read(1024*1024):h.update(chunk)
    return h.hexdigest()


def compile_pair(src,rt,receipt):
    r=engine.load(receipt)
    if (r.get("ok") is not True or r.get("errors")!=0 or r.get("sourceSha256")!=sha(src) or r.get("runtimeSha256")!=sha(rt)):
        raise ValueError("编译凭证不是这对 CMTP/CXOB 的成功结果")
    return {k:r[k] for k in ("sourceSha256","runtimeSha256","ok","errors","warnings") if k in r}


def trace(project,qpath,view,template_path=None):
    q=engine.load(qpath);prof=engine.profiles()[view["template"]]
    model,net,tables,ops=engine.plan(q,prof,origins=True)
    base=engine.find_factory(prof,template_path)
    if engine.rebuild_digest(q,prof,model,tables,net,ops,base)!=view["sourceSha256"]:
        raise ValueError("所给需求不能逐字节重建此 CMTP；改版后请交付对应需求，或不指定需求只导出实际成品")
    by_origin={};uses={};rows=[]
    for p in model:
        for o in p["objects"]:
            obj={"窗口":p["id"],"控件":o["key"],"类型":o["kind"]}
            by_origin.setdefault(o["origin"],[]).append(obj)
            if "point" in o:uses.setdefault(o["point"],[]).append(obj)
            if o.get("condition"):uses.setdefault(o["condition"]["point"],[]).append(dict(obj,role="启用条件"))
    def add(ptr,label,items):
        rows.append(dict(path=ptr,name=label,evidence=items))
    for i,p in enumerate(q["页面"]):
        pre=f"/页面/{i}";add(pre,p["窗口"],[dict(window=model[i]["id"],title=p["标题"])])
        for j,row in enumerate(p["行"]):
            ptr=pre+f"/行/{j}";add(ptr,str(row.get("标识") or next(iter(row.values()))),by_origin[ptr])
        for j,b in enumerate(p.get("按钮",[])):
            ptr=pre+f"/按钮/{j}";add(ptr,b["名称"],by_origin[ptr])
        for j,shape in enumerate(p.get("图元",[])):
            ptr=pre+f"/图元/{j}";add(ptr,shape["名称"],by_origin[ptr])
        for j,g in enumerate(p.get("控件条件",[])):
            actual=next(o for o in view["pages"][i]["objects"] if o["key"]==g["控件"])
            add(pre+f"/控件条件/{j}",g["控件"],[dict(window=model[i]["id"],control=actual["key"],condition=actual["condition"])])
    for i,p in enumerate(q["点位"]):
        name=p["名称"];v=typed_controls.point(p,net);obj={k:v[k] for k in ("device","area","address","dataType")}
        operand=f'"{v["device"]}", {v["area"]}, {v["address"]}, 1'
        refs=[{"macro":m["name"]} for m in view["macros"] if operand in m["body"]]
        refs += [{"sampling":s["name"]} for s in view["sampling"] if all(v[k]==s[k] for k in ("device","area","address"))]
        refs += [{"event":r["number"]} for r in view["alarms"] if all(v[k]==r[k] for k in ("device","area","address"))]
        add(f"/点位/{i}",name,[obj,*uses.get(name,[]),*refs])
    for i,r in enumerate(view["devices"]):add(f"/通讯/{i}",r["name"],[r])
    for i,r in enumerate(view["recipes"]):
        pre=f"/配方/{i}";add(pre,r["name"],[dict(fields=r["fields"],rows=len(r["records"]))])
        for j,f in enumerate(r["fields"]):add(pre+f"/字段/{j}",f,[{"table":r["name"],"field":f}])
        for j,v in enumerate(r["records"]):add(pre+f"/记录/{j}",str(j+1),[v])
        for j,a in enumerate(q["配方"][i].get("应用映射",[])):
            add(pre+f"/应用映射/{j}",a["目标点"],[a,{"macro":f"RecipeUI{i+1}Apply"}])
        if "PLC回执" in q["配方"][i]:add(pre+"/PLC回执","PLC回执",[{"macro":f"RecipeUI{i+1}Receipt","fieldTest":False}])
    for i,m in enumerate(q["宏"]):
        actual=next(x for x in view["macros"] if x["name"]==m["名称"])
        binding=dict(id=actual["id"],name=actual["name"],bodySha256=native.digest(actual["body"].encode()))
        pre=f"/宏/{i}";add(pre,m["名称"],[binding])
        for j,a in enumerate(m["动作"]):add(pre+f"/动作/{j}",a["目标点"],[binding,a])
    for i,a in enumerate(view["alarms"]):add(f"/报警/{i}",q["报警"][i]["名称"],[a])
    for i,s in enumerate(view["sampling"]):add(f"/趋势/{i}",s["name"],[s])
    if q.get("地址标签"):
        if __package__:from . import data_ops
        else:import data_ops
        tags={r["name"]:r for r in data_ops.tags(project)["rows"]}
        for i,row in enumerate(q["地址标签"]):add(f"/地址标签/{i}",row["名称"],[tags[row["名称"]]])
    if q.get("共用配置"):
        if __package__:from . import native_shared_core
        else:import native_shared_core
        actual=native_shared_core.inspect(project)
        windows={w["name"]:w for w in actual["windows"]};macros={m["name"]:m for m in actual["macros"]}
        for i,r in enumerate(q["共用配置"].get("底层引用",[])):
            add(f"/共用配置/底层引用/{i}",r["页面"],[windows[r["页面"]]])
        for i,name in enumerate(q["共用配置"].get("开机宏",[])):
            add(f"/共用配置/开机宏/{i}",name,[macros[name]])
    if "原生图库" in q:
        if __package__:from . import native_art
        else:import native_art
        info=native_art.run(dict(mode="verify",project=project,factory_path=base))
        bindings={(b["window"],b["control"]):b for b in info["bindings"]}
        for i,row in enumerate(q["原生图库"]):
            hits=[bindings[(t["窗口"],t["控件"])] for t in row["目标"]]
            add(f"/原生图库/{i}",row["名称"],hits)
    prov=Path(qpath).with_name("变更来源.json")
    if prov.exists():
        info=engine.load(prov)
        if info["requestSha256"]!=request_changes.digest(q) or info["reviewSha256"]!=review.prepare(q)[1]:raise ValueError("专业来源单与需求版本不同")
        for r in rows:
            r["sources"]=[dict(owner=c["owner"],row=c["row"],path=c["path"]) for c in info["changes"] if c["path"]==r["path"] or c["path"].startswith(r["path"]+"/") or r["path"].startswith(c["path"]+"/")]
    return rows


def report(args):
    engine.keys(args,("project","dest"),("index","request_path","template_path","runtime","compile_receipt","excel","layout"))
    v=source_view.inspect(args["project"],args.get("index"))
    if type(args.get("excel",False))!=bool:raise ValueError("excel 必须为布尔值")
    data=dict(schema="weintek-as-built/1",source=v,deviceActions=False,fieldAccepted=False)
    checked=project_ops.layout_check({k:args[k] for k in ("project","index","layout") if k in args})
    data["layoutAudit"]=checked
    if "request_path" in args:data["trace"]=trace(args["project"],args["request_path"],v,args.get("template_path"))
    if ("runtime" in args)!=("compile_receipt" in args):raise ValueError("运行包和匹配的官方编译凭证必须一起提供")
    if "runtime" in args:
        data["compile"]=compile_pair(args["project"],args["runtime"],args["compile_receipt"])
        if __package__:from . import runtime
        else:import runtime
        opts={k:args[k] for k in ("runtime","layout") if k in args}
        result=runtime.inspect(dict(opts,limit=200))
        while result["nextOffset"] is not None:
            more=runtime.inspect(dict(opts,limit=200,offset=result["nextOffset"]))
            if more["runtimeSha256"]!=result["runtimeSha256"]:raise ValueError("导出期间运行包发生变化")
            result["items"].extend(more["items"]);result["nextOffset"]=more["nextOffset"]
        data["runtime"]=result
    dst=Path(args["dest"]).resolve()
    if dst.exists():raise ValueError("竣工资料必须写到新的目录")
    dst.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=dst.parent) as tmp:
        folder=Path(tmp)/"out";folder.mkdir()
        (folder/"as-built.json").write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf8")
        if args.get("excel"):workbook(data,folder/"竣工表.xlsx")
        folder.rename(dst)
    return dict(report=str(dst/"as-built.json"),excel=str(dst/"竣工表.xlsx") if args.get("excel") else None,
                sourceSha256=v["sourceSha256"],tracedRows=len(data.get("trace",[])),compilePaired="compile" in data,
                layoutOk=checked["ok"],fieldAccepted=False)


def workbook(d,path):
    v=d["source"];j=lambda x:json.dumps(x,ensure_ascii=False,separators=(",",":"))
    tbl={}
    def tab(k,head,width,rows):tbl[k]=(head,list(rows),width)
    tab("竣工摘要",["项目","来自本次成品的结果"],[26,88],[["源工程 SHA-256",v["sourceSha256"]],["公共底板",v["template"]],
        ["画布像素",j(v["canvas"])],["编译运行包 SHA-256",d.get("compile",{}).get("runtimeSha256","未提供同包编译凭证")],
        ["布局静态核查","通过" if d["layoutAudit"]["ok"] else "有差异"],["现场验收","未执行"]])
    tab("窗口及控件",["窗口","页名","功能标识","类型","像素矩形","实际文字","地址或动作","限值及工程范围","来源行"],[10,20,36,16,24,35,44,34,36],
        ([p["id"],p["title"],o["key"],o["kind"],j(o["rect"]),o.get("text",""),
          j({k:o[k] for k in ("device","area","address","dataType","target","macroId","sampleIndex") if k in o}),
          j({k:o[k] for k in ("limits","engineering","decimals") if k in o}),o.get("origin","")] for p in v["pages"] for o in p["objects"]))
    for name,group,keys in (("通讯","devices",["slot","name","driver","ip","port","station"]),
                            ("报警","alarms",["number","message","device","area","address","condition","threshold","level","category"]),
                            ("采样","sampling",["name","channel","device","area","address","periodMs","historyFile","retention"]),
                            ("宏","macros",["id","name","body"])):
        tab(name,keys,[72 if k in ("message","body") else 24 for k in keys],([x[k] for k in keys] for x in v[group]))
    tab("配方记录",["表","记录号","字段","编译前源初值"],[24,12,30,26],
        ([r["name"],i,f,row[f]] for r in v["recipes"] for i,row in enumerate(r["records"],1) for f in r["fields"]))
    if "compile" in d:
        tab("运行包核对",["类型","窗口","序号","CXOB 读回结果"],[22,12,12,110],
            ([r["category"],r.get("window",""),r.get("ordinal",""),j(r["actual"])] for r in d["runtime"]["items"]))
    if "trace" in d:
        tab("需求行追溯",["需求位置","名称","成品证据","改版分工行"],[36,26,95,50],
            ([r["path"],r["name"],j(r["evidence"]),j(r.get("sources",[]))] for r in d["trace"]))
    intake.write_review_xlsx(d,path,tables=tbl,attachment="as-built.json")


def bundle(args):
    mode=args.get("mode")
    if mode=="verify":
        engine.keys(args,("mode","archive","expected_sha256"))
        path=Path(args["archive"])
        if sha(path)!=args["expected_sha256"]:raise ValueError("交付 ZIP 与另行提供的 SHA-256 不同")
        with zipfile.ZipFile(path) as z:
            items=z.infolist();names=[i.filename for i in items]
            if len(names)!=len(set(names)) or len(names)>16 or sum(i.file_size for i in items)>192*1024**2 or set(names)-set(ALLOWED):raise ValueError("交付文件清单或大小不符")
            m=json.loads(z.read("manifest.json"))
            if m.get("schema") not in ("weintek-handoff/1","weintek-handoff/2") or set(names)!={"manifest.json",*m["files"]} or not {"Demo.cmtp","layout-index.json"}<=set(names):raise ValueError("交付清单不完整")
            for n,h in m["files"].items():
                if native.digest(z.read(n))!=h:raise ValueError("交付文件指纹不同："+n)
            if json.loads(z.read("layout-index.json"))["sourceSha256"]!=m["files"]["Demo.cmtp"]:raise ValueError("控件索引不对应源工程")
            if ("Demo.cxob" in names)!=("compile.json" in names):raise ValueError("运行包与编译凭证不齐")
            if "compile.json" in names:
                log=json.loads(z.read("compile.json"))
                if log["ok"] is not True or log["errors"]!=0 or log["runtimeSha256"]!=m["files"]["Demo.cxob"] or log["sourceSha256"]!=m["files"]["Demo.cmtp"]:raise ValueError("运行包配对失败")
            if m["schema"]=="weintek-handoff/2":
                if m.get("fieldAccepted") is not False:raise ValueError("此包不包含现场验收")
                if "request.json" in names:
                    q=json.loads(z.read("request.json"));design,pin=review.prepare(q)
                    if pin!=m.get("reviewSha256") or json.loads(z.read("layout.json"))!=design or z.read("preview.html")!=review.html(design).encode():raise ValueError("交付需求、核对指纹或预览不匹配")
                    if "sources.json" in names and json.loads(z.read("sources.json"))["requestSha256"]!=request_changes.digest(q):raise ValueError("需求来源文件不符")
                if ("offline.json" in names)!=("screen.png" in names):raise ValueError("离线回执和截图不齐")
                if "offline.json" in names:
                    o=json.loads(z.read("offline.json"))
                    if o.get("ok") is not True or o.get("runtimeSha256")!=m["files"].get("Demo.cxob") or o.get("screenshotSha256")!=m["files"]["screen.png"]:raise ValueError("离线截图与交付版本不匹配")
                if "as-built.json" in names:
                    a=json.loads(z.read("as-built.json"))
                    if a.get("source",{}).get("sourceSha256")!=m["files"]["Demo.cmtp"] or a.get("compile",{}).get("runtimeSha256")!=m["files"].get("Demo.cxob") or a.get("fieldAccepted") is not False:raise ValueError("交付竣工数据不匹配")
                if "as-built.xlsx" in names:
                    with zipfile.ZipFile(io.BytesIO(z.read("as-built.xlsx"))) as excel:
                        if excel.getinfo("as-built.json").file_size>64*1024**2 or json.loads(excel.read("as-built.json"))!=json.loads(z.read("as-built.json")):raise ValueError("竣工表不对应本包报告")
        return dict(ok=True,archiveSha256=args["expected_sha256"],files=m["files"],deviceActions=False)
    if mode!="export":raise ValueError("mode 须为 export 或 verify")
    engine.keys(args,("mode","project","archive"),("index","request_path","template_path","runtime","compile_receipt","report","offline_receipt","excel"))
    src=Path(args["project"]);idx=Path(args.get("index") or src.with_name("layout-index.json"))
    v=source_view.inspect(src,idx);files={"Demo.cmtp":src.read_bytes(),"layout-index.json":idx.read_bytes()}
    if ("runtime" in args)!=("compile_receipt" in args):raise ValueError("运行包需要匹配的编译凭证")
    if "runtime" in args:
        log=compile_pair(src,args["runtime"],args["compile_receipt"]);files["compile.json"]=json.dumps(log).encode()
        files["Demo.cxob"]=Path(args["runtime"]).read_bytes()
    review_pin=None;rows=None
    if "offline_receipt" in args:
        if "Demo.cxob" not in files:raise ValueError("附离线证据需要同时交付匹配的运行包")
        file=Path(args["offline_receipt"]);o=engine.load(file);shot=file.parent/"screen.png"
        if o.get("ok") is not True or o.get("mode")!="offline" or o.get("flag")!="-fs" or o.get("runtimeSha256")!=native.digest(files["Demo.cxob"]) or o.get("screenshotSha256")!=sha(shot):raise ValueError("离线回执、同目录 screen.png 与运行包不匹配")
        files["screen.png"]=shot.read_bytes()
        files["offline.json"]=json.dumps({k:o[k] for k in ("ok","mode","flag","runtimeSha256","screenshotSha256","image","fieldVerified") if k in o}).encode()
    if "request_path" in args:
        rows=trace(src,args["request_path"],v,args.get("template_path"))
        q=engine.load(args["request_path"]);design,pin=review.prepare(q)
        review_pin=pin
        files.update({"request.json":json.dumps(q,ensure_ascii=False).encode(),"preview.html":review.html(design).encode(),"layout.json":json.dumps(design,ensure_ascii=False).encode()})
        provenance=Path(args["request_path"]).with_name("变更来源.json")
        if provenance.exists():files["sources.json"]=provenance.read_bytes()
    if type(args.get("excel",False))!=bool or args.get("excel") and "report" not in args:raise ValueError("excel=true 需要本工程的竣工报告")
    if "report" in args:
        a=engine.load(args["report"])
        if a.get("schema")!="weintek-as-built/1" or a.get("source")!=v or a.get("fieldAccepted") is not False or a.get("deviceActions") is not False or ("trace" in a and a["trace"]!=rows) or a.get("compile",{}).get("runtimeSha256")!=(native.digest(files["Demo.cxob"]) if "Demo.cxob" in files else None):
            raise ValueError("竣工报告与待交付的源/运行包不符")
        files["as-built.json"]=json.dumps(a,ensure_ascii=False,indent=2).encode()
        if args.get("excel"):
            with TemporaryDirectory() as tmp:
                xp=Path(tmp)/"as-built.xlsx";workbook(a,xp);files["as-built.xlsx"]=xp.read_bytes()
    files["README.txt"]=("Demo.cmtp: 可编辑的源工程。layout-index.json: 配套控件索引。"
        "\nDemo.cxob / compile.json: 如提供，为同一工程的官方编译产物。"
        "\npreview.html: 如提供，为可直接打开的离线布局预览。as-built.xlsx: 如提供，为分类竣工表。"
        "\nscreen.png: 如提供，为同一运行包官方离线仿真截图，不代表现场验收。\n").encode("utf-8-sig")
    hashes={k:native.digest(data) for k,data in files.items()}
    files["manifest.json"]=json.dumps(dict(schema="weintek-handoff/2",files=hashes,reviewSha256=review_pin,fieldAccepted=False),indent=2).encode()
    out=Path(args["archive"]).resolve()
    if out.suffix.lower()!=".zip" or out.exists():raise ValueError("请指定新的 ZIP 文件")
    out.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as temp:
        t=Path(temp)/"out.zip"
        with zipfile.ZipFile(t,"x",zipfile.ZIP_DEFLATED) as z:
            for k,data in files.items():z.writestr(k,data)
        result=bundle(dict(mode="verify",archive=t,expected_sha256=sha(t)));t.rename(out)
    return dict(result,archive=str(out))


ALLOWED=("manifest.json","Demo.cmtp","layout-index.json","Demo.cxob","compile.json","request.json","preview.html","as-built.json","layout.json","sources.json","README.txt","as-built.xlsx","offline.json","screen.png")
