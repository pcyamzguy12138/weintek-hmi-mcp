# Source: pcyamzguy12138/weintek-hmi-mcp
"""Template selection, semantic references, and atomic local project delivery."""
import json
import os
import re
from pathlib import Path
from tempfile import TemporaryDirectory

if __package__:
    from . import native,modbus,operations,layout,typed_controls,trends,provenance
else:
    import native,modbus,operations,layout,typed_controls,trends,provenance

HOME=Path(__file__).resolve().parent
SECTIONS=("页面","点位","通讯","配方","宏","报警")


def load(path):
    def unique(pairs):
        obj=dict(pairs)
        if len(obj)!=len(pairs):
            raise ValueError("JSON 含有重复键")
        return obj
    return provenance.payload(json.loads(Path(path).read_text("utf-8-sig"),object_pairs_hook=unique))


def profiles():
    root=Path(os.environ.get("WEINTEK_TEMPLATE_DIR") or HOME/"templates")
    out={}
    for path in sorted(root.glob("*.json")):
        p=load(path)
        if p["schema"]!="weintek-template/1" or p["adapter"]!="factory-windows/1" or p["id"] in out:
            raise ValueError("模板标识重复或适配器不支持")
        out[p["id"]]=p
    for p in out.values():
        if "layoutFrom" in p:
            base=out.get(p["layoutFrom"],{})
            if "native" not in base or "layoutFrom" in base or "native" in p:
                raise ValueError("共享布局引用必须指向独立的基础模板")
            p["native"]=base["native"]
    return out


def catalog():
    return [dict(id=p["id"],名称=p["name"],画布=p["canvas"],最多页数=p["maxPages"],本机LW=p["localWords"],
                 原生控件=["文本","换页","数显","数值输入","指示灯","点动","置位","复位","切换","执行宏","事件列表","趋势图"]+(["字符输入","字符显示","直线","矩形"] if p["id"]=="clean-lab" else []),
                 数据类型=["BOOL",*typed_controls.TYPES]+(["STRING"] if p["id"]=="clean-lab" else []),通讯="最多八台标准 MODBUS TCP/IP，EBPro 一基地址",排版=list(layout.MODES),
                 原生配方="UINT16 字段、选择/预览、应用映射，可选 PLC 序号回执",按钮宏="写常数或复制 UINT16 点位，可加点位比较条件",
                 报警="UINT16 阈值事件、分类状态灯、全部确认、全部分类事件列表",
                 采样="最多八个单通道 UINT16 采样组，可选任一组生成一个实时趋势图；保存期限继承厂家配置",
                 官方底板=p["baseFile"],底板版本=p["factoryVersion"],sha256=p["sha256"])
            for p in profiles().values()]


def keys(obj,required,optional=()):
    if not isinstance(obj,dict) or not set(required)<=set(obj)<=set(required)|set(optional):
        raise ValueError(f"字段不符，必填 {list(required)}，可选 {list(optional)}")


def text(value,limit):
    if not isinstance(value,str) or not value.strip() or not value.isprintable() or len(value)>limit:
        raise ValueError(f"名称或文字长度应为 1~{limit}")
    return value


def default_buttons(q,window,profile=None):
    names=[p["窗口"] for p in q["页面"]]
    limit=(profile or profiles()[q["母版"]])["maxButtons"]
    if len(names)-1<=limit:
        return [{"名称":n,"目标窗口":n} for n in names if n!=window]
    i=names.index(window)
    links=[("首页",0),("上一页",i-1),("下一页",i+1)]
    seen={i};buttons=[]
    for label,j in links:
        if 0<=j<len(names) and j not in seen:
            buttons.append({"名称":label,"目标窗口":names[j]});seen.add(j)
    return buttons


def plan(q,p,*,origins=False,review_only=False,diagnostic=False):
    if diagnostic and not review_only:raise ValueError("诊断仅用于核对，不能写入工程")
    q=provenance.payload(q)
    keys(q,("schema","母版","项目名",*SECTIONS),("趋势","样式","机型","原生图库","地址标签","共用配置","功能需求","顶部状态栏","来源窗口"))
    if q["schema"]!="weintek-project-assembly/1" or q["母版"]!=p["id"]:
        raise ValueError("需求版本或模板不符")
    text(q["项目名"],64)
    if "机型" in q and q["机型"]!={"底板文件":p["baseFile"],"像素宽":p["canvas"][0],"像素高":p["canvas"][1]}:
        raise ValueError("机型文件或分辨率与选中的厂家母版不一致")
    layout.style(q.get("样式",{}))
    if any(not isinstance(q[k],list) for k in SECTIONS):
        raise ValueError("分类须为数组")
    pages=q["页面"]
    if not 1<=len(pages)<=p["maxPages"]:
        raise ValueError(f"页面数量超出模板容量：{p['id']} 支持 1～{p['maxPages']} 页，本次 {len(pages)} 页")
    net=modbus.devices(q["通讯"])
    points={};taken=set()
    for row in q["点位"]:
        if not isinstance(row,dict):raise ValueError("点位需要对象")
        name=text(row["名称"],32)
        binding=typed_controls.point(row,net)
        span=binding.get("span",1)
        slots={(binding["device"],binding["area"],binding["address"]+i) for i in range(span)}
        if name in points or slots&taken:raise ValueError("重复点位名或寄存器地址区间重叠："+name)
        points[name]=binding;taken.update(slots)
    tables=recipe_plan(q["配方"])
    ops=operations.Operations(q,points,tables)
    if __package__:from . import tag_native
    else:import tag_native
    ops.tags=tag_native.plan(q.get("地址标签",[]),net,points)
    ops.sampling=trends.plan(q.get("趋势",[]),points)
    windows={}
    for i,page in zip(native.window_ids(p,len(pages)),pages,strict=True):
        keys(page,("窗口","标题","行"),("按钮","排版","控件调整","样式","图元","控件条件","局部调整","操作台布局"))
        name=text(page["窗口"],18)
        if name in windows:
            raise ValueError("窗口名重复："+name)
        windows[name]=i
    model,used=[],{c["point"] for c in ops.sampling}
    for pi,page in enumerate(pages):
        title=page["窗口"]
        if "操作台布局" in page:
            if __package__:from . import console_layout
            else:import console_layout
            pg,names=console_layout.plan(q,p,pi,windows,points,origins)
            model.append(pg);used.update(names);continue
        objs=[dict(kind="文本",key="标题",text=text(page["标题"],30),rect=[75,55,1830,130])];groups=[]
        origin=f"/页面/{pi}"
        if origins:objs[0]["origin"]=origin+"/标题"
        lines=page["行"]
        buttons=page["按钮"] if "按钮" in page else default_buttons(q,title,p)
        # Explicitly positioned labels (e.g. a current-page tab) do not consume a table row.
        extras=lines[p["maxRows"]:] if isinstance(lines,list) else []
        positioned_labels=all(isinstance(r,dict) and set(r)=={"标识","文本"} and isinstance(r["标识"],str) and
            isinstance(page.get("控件调整",{}),dict) and isinstance(page.get("控件调整",{}).get(r["标识"]),dict) and
            "矩形" in page["控件调整"][r["标识"]] for r in extras)
        if not isinstance(lines,list) or len(extras)>8 or not positioned_labels or not isinstance(buttons,list) or len(buttons)>p["maxButtons"]:
            raise ValueError("页面超出模板容量："+title)
        for i,row in enumerate(lines):
            y=171+i*94
            if not isinstance(row,dict):raise ValueError("页面行需要对象")
            base=layout.row_name(row);row={k:v for k,v in row.items() if k!="标识"}
            def extend(group):
                if origins:
                    for o in group:o["origin"]=origin+f"/行/{i}"
                layout.decorate(group,base);groups.append(group);objs.extend(group)
            if row.get("控件") in ("多态开关","字状态指示灯"):
                if __package__:from . import word_states,word_lamp_native
                else:import word_states,word_lamp_native
                group,names=word_states.group(row,points,y)
                if word_lamp_native.eligible(group[-1],p):
                    group[-1].pop("reviewOnly");group[-1]["nativeWordLamp"]=True
                elif not review_only:raise ValueError(word_states.BLOCKER+"："+title+"/"+str(base))
                used.update(names);extend(group);continue
            if "事件列表" in row:
                keys(row,("事件列表",))
                if row["事件列表"]!="全部" or not ops.alarms or any(o.get("kind")=="事件列表" for pg in model for o in pg["objects"]) or any(o["kind"]=="事件列表" for o in objs):
                    raise ValueError("当前支持整机一个全部分类的事件列表，需先声明报警")
                extend([dict(kind="事件列表",text="事件列表",rect=[90,y,1810,y+245])])
                continue
            if "趋势图" in row:
                if __package__:from . import chart_display
                else:import chart_display
                if any(o["kind"]=="趋势图" for pg in model for o in pg["objects"]) or any(o["kind"]=="趋势图" for o in objs):
                    raise ValueError("此母版目前支持整机一个实时绘图区，可选择任一已声明的采样组")
                extend([chart_display.plan(row,ops.sampling,y)])
                continue
            if "采样读数" in row:
                cfg=trends.display_request(row,ops.sampling)
                if cfg["requestKind"]!="采样读数":
                    raise ValueError("该母版未配置原生曲线画笔")
                point=cfg["point"]
                extend([dict(kind="文本",text=cfg["name"],rect=[90,y,1120,y+58]),
                        dict(kind="数显",text="",point=point,**points[point],rect=[1170,y,1560,y+58])])
                continue
            extra=ops.row(row,y)
            if extra is not None:
                extend(extra);continue
            if isinstance(row,dict) and "文本" in row:
                keys(row,("文本",))
                extend([dict(kind="文本",text=text(row["文本"],52),rect=[90,y,1810,y+58])])
                continue
            keys(row,("点位","控件"),("标签","单位"))
            point=row["点位"];kind=row["控件"]
            if point not in points:
                raise ValueError(f"{title}：点位或控件不支持：{point}/{kind}")
            binding=points[point]
            typed_controls.validate_kind(binding,kind)
            if binding["dataType"]=="STRING" and p["id"]!="clean-lab":
                raise ValueError("字符控件目前仅支持 clean-lab 母版")
            caption=text(row.get("标签",point),28)
            if "单位" in row:
                caption+=" ("+text(row["单位"],12)+")"
            used.add(point)
            extend([dict(kind="文本",text=caption,rect=[90,y,1120,y+58]),
                    dict(kind=kind,text="",**binding,point=point,rect=[1170,y,1560,y+58])])
        for j,b in enumerate(buttons):
            x=72+j*296
            if isinstance(b,dict) and "执行宏" in b:
                keys(b,("名称","执行宏"),("标识",));name=b["执行宏"]
                if name not in ops.named:raise ValueError("按钮引用了未声明的宏："+str(name))
                ops.attached.add(("macro",name));objs.append(dict(kind="执行宏",key="按钮."+text(b.get("标识",b["名称"]),32),text=text(b["名称"],9),macro=ops.named[name],rect=[x,947,x+270,1015]))
                continue
            keys(b,("名称","目标窗口"),("标识",))
            if b["目标窗口"] not in windows:
                raise ValueError("按钮引用未声明的窗口")
            objs.append(dict(kind="换页",key="按钮."+text(b.get("标识",b["名称"]),32),text=text(b["名称"],9),target=windows[b["目标窗口"]],rect=[x,947,x+270,1015]))
        layout.arrange(page,objs,groups,p["canvas"],q.get("样式",{}))
        if origins:
            for j,obj in enumerate(o for o in objs if "origin" not in o):
                obj["origin"]=origin+(f"/按钮/{j}" if "按钮" in page else "/窗口")
        if "图元" in page:
            if __package__:from . import drawing
            else:import drawing
            back=drawing.plan(page,p,(o["key"] for o in objs))
            if origins:
                for j,o in enumerate(back):o["origin"]=origin+f"/图元/{j}"
            objs=back+objs
        model.append(dict(title=title,id=windows[title],objects=objs))
    if __package__:from . import function_groups
    else:import function_groups
    used.update(function_groups.append(q,model,p,points,ops,origins,review_only))
    if "顶部状态栏" in q:
        if __package__:from . import station_bar
        else:import station_bar
        station_bar.attach(q,model,p,ops,origins)
    for page,built in zip(q["页面"],model):
        if "局部调整" in page:
            if __package__:from . import change_merge
            else:import change_merge
            change_merge.apply_page(page,built,p,windows)
        if "控件条件" in page:
            if __package__:from . import bit_conditions
            else:import bit_conditions
            used.update(bit_conditions.attach(page,built["objects"],points,p))
    if not diagnostic:ops.finish()
    if review_only and any(o.get("reviewOnly") for pg in model for o in pg["objects"]):
        word_states.check_images(model)
    if not diagnostic and not (review_only and ops.group_errors) and set(points)!=used|ops.used:
        raise ValueError("有未绑定的点位："+",".join(sorted(set(points)-used-ops.used)))
    if "原生图库" in q:
        if __package__:from . import art_order
        else:import art_order
        art_order.validate(q["原生图库"],model,p)
    if "共用配置" in q:
        if __package__:from . import shared_order
        else:import shared_order
        ops.shared=shared_order.plan(q["共用配置"],model,ops,p)
    if "功能需求" in q and not review_only:
        if __package__:from . import order_coverage as oc
        else:import order_coverage as oc
        blocked=[f"{name}：{why}" for name,status,why,_ in oc.business(q,model,ops) if status==oc.NO]
        if blocked:raise ValueError("未覆盖的功能需求："+"；".join(blocked))
    if "来源窗口" in q:
        name=text(q["来源窗口"],18)
        if name not in windows:raise ValueError("来源窗口未在页面定义中声明："+name)
        if q.get("共用配置"):raise ValueError("带有具名底层或开机配置的项目不支持来源窗口")
        next(pg for pg in model if pg["title"]==name)["nativeTitle"]=provenance.window_name(name)
    return model,net,tables,ops


def recipe_plan(specs):
    result=[];seen=set()
    def identifier(v):
        if not isinstance(v,str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,31}",v):
            raise ValueError("配方标识须为 1~32 个字母、数字或下划线，以字母开头")
        return v
    if len(specs)>8:
        raise ValueError("最多八张本机配方")
    for table in specs:
        keys(table,("表名","字段","记录"),("应用映射","PLC回执"))
        name=identifier(table["表名"]);rows=table["记录"];defs=table["字段"];names=[]
        if name.lower() in seen or not isinstance(rows,list) or not 1<=len(rows)<=100 or not isinstance(defs,list) or not 1<=len(defs)<=32:
            raise ValueError("配方表重名或字段、记录数越界")
        seen.add(name.lower())
        for f in defs:
            keys(f,("名称","类型"))
            k=identifier(f["名称"])
            if f["类型"]!="uint16" or k.lower() in {"command","count","result","selection","rowid",*(v.lower() for v in names)}:
                raise ValueError("本模板需要不重名的 uint16 业务字段")
            names.append(k)
        for row in rows:
            keys(row,names)
            if any(type(v)!=int or not 0<=v<=65535 for v in row.values()):
                raise ValueError("配方值须为 0~65535 的整数")
        result.append((name,names,rows))
    return result


def find_factory(p,explicit):
    if explicit:
        return Path(explicit).resolve(strict=True)
    homes=[os.environ.get("EBPRO_HOME"),os.environ.get("ProgramFiles(x86)"),os.environ.get("ProgramFiles")]
    if os.name=="nt":
        import winreg
        key=r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\{EE198B2E-B0DD-4123-8E74-E1BBFEC8C8D8}_is1"
        for view in (winreg.KEY_WOW64_32KEY,winreg.KEY_WOW64_64KEY):
            try:
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,key,0,winreg.KEY_READ|view) as k:
                    homes.append(winreg.QueryValueEx(k,"InstallLocation")[0])
            except OSError:
                continue
    for home in filter(None,homes):
        for base in (Path(home),Path(home)/"EBpro",Path(home)/"EasyBuilder Pro"):
            f=base/"project"/p["baseFile"]
            if f.is_file():
                return f
    raise ValueError("找不到官方底板；请设置 EBPRO_HOME 为 EBPro 安装目录，或传 template_path")


def build(args):
    keys(args,("dest",),("request","request_path","template_path"))
    if ("request" in args)==("request_path" in args):
        raise ValueError("request 与 request_path 二选一")
    q=args["request"] if "request" in args else load(args["request_path"])
    p=profiles().get(q["母版"])
    if not p:
        raise ValueError("模板未安装，请查询 hmi_project_assembly_catalog")
    model,net,tables,ops=plan(q,p,origins=True)
    dest=Path(args["dest"]).resolve()
    base=find_factory(p,args.get("template_path"))
    if dest.exists() or dest.is_relative_to(base.parent):
        raise ValueError("请指定官方底板目录以外、尚不存在的输出目录")
    blob,proof=native.render(base.read_bytes(),p,model,tables,net,ops)
    dest.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=dest.parent) as tmp:
        folder=Path(tmp)/"project";folder.mkdir()
        out=folder/"Demo.cmtp";out.write_bytes(blob)
        readback=native.verify(out.read_bytes(),proof,p["native"]["windowOffset"],tables,net,ops,p["native"].get("extension"))
        if __package__:from . import revision
        else:import revision
        idx=revision.index(blob,proof,p["canvas"])
        (folder/"layout-index.json").write_text(json.dumps(idx,ensure_ascii=False,indent=2),encoding="utf8")
        if "原生图库" in q:
            if __package__:from . import art_order
            else:import art_order
            blob,readback["nativeArtwork"]=art_order.apply_order(q["原生图库"],folder,base)
        if "共用配置" in q:
            if __package__:from . import shared_order
            else:import shared_order
            blob,readback["nativeShared"]=shared_order.apply(folder,base,ops)
        gates={(pg["title"],o["key"]):o["condition"] for pg in model for o in pg["objects"] if "condition" in o}
        if gates:
            if __package__:from . import bit_conditions
            else:import bit_conditions
            blob=bit_conditions.apply(out,gates);readback["nativeBitConditions"]=len(gates)
        result=dict(template=p["id"],baseSha256=p["sha256"],sourceSha256=native.digest(blob),
                    pages=[dict(name=pg["title"],window=pg["id"],controls=len(pg["objects"])) for pg in model],
                    points=len(q["点位"]),recipes=[dict(table=n,fields=f,records=len(r)) for n,f,r in tables],
                    nativeReadback=True,readback=readback,deviceActions=False)
        (folder/"assembly.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
        folder.rename(dest)
    return dict(result,project=str(dest/"Demo.cmtp"))


def rebuild_digest(q,p,model,tables,net,ops,base):
    if "原生图库" in q or "共用配置" in q or any(page.get("控件条件") for page in q["页面"]):
        with TemporaryDirectory() as tmp:
            return build(dict(request=q,dest=Path(tmp)/"rebuild",template_path=base))["sourceSha256"]
    return native.digest(native.render(base.read_bytes(),p,model,tables,net,ops)[0])
