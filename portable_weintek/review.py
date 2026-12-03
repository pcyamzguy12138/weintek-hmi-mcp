# Source: pcyamzguy12138/weintek-hmi-mcp
"""Produce a review bundle from the same planned objects passed to the native writer."""
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

if __package__:
    from . import engine
else:
    import engine


def html(design):
    if all(p.get("consolePreview") for p in design["pages"]):
        from html import escape
        scene=dict(project=design["project"],canvas=design["canvas"],pages=[p["consolePreview"] for p in design["pages"]])
        data=json.dumps(scene,ensure_ascii=False).replace("<","\\u003c")
        return (engine.HOME/"console_preview.html").read_text("utf8").replace("__TITLE__",escape(design["project"],quote=True)).replace("__SCENE_DATA__",data)

    if "sixPageLocalDemo" in design:
        spec=dict(order=design["sixPageLocalDemo"],design={k:design[k] for k in ("canvas","pages","macros")})
        encoded=json.dumps(spec,ensure_ascii=False).replace("<","\\u003c").replace(">","\\u003e")
        result=(engine.HOME/"six_demo_preview.html").read_text("utf8").replace("/*__DEMO__*/",encoded)
        if any(o.get("style",{}).get("文字对齐")=="右对齐" for pg in design["pages"] for o in pg["objects"]):
            result=result.replace("if(st.文字对齐==='居中')","if(st.文字对齐==='右对齐'){el.style.justifyContent='flex-end';el.style.textAlign='right';el.style.paddingRight='10px'}if(st.文字对齐==='居中')")
        return result
    encoded=json.dumps(design,ensure_ascii=False).replace("<","\\u003c").replace(">","\\u003e")
    result=(engine.HOME/"preview.html").read_text("utf8").replace("/*__DESIGN__*/",encoded)
    if any(set(o.get("style",{})) & {"文字对齐","按钮底图"} for p in design["pages"] for o in p["objects"]):
        result=result.replace("const val=()=>","if(st.文字对齐==='居中'){v.style.justifyContent='center';v.style.padding='0'}if(st.按钮底图==='无'){v.style.background='transparent';v.style.border='0'}const val=()=>")
    if "sharedBottom" in design:
        result=result.replace("for(const o of p.objects){","for(const o of [...(design.pages.find(b=>b.title===design.sharedBottom[p.title])?.objects||[]),...p.objects]){")
    if any(o.get("style",{}).get("文字对齐")=="右对齐" for pg in design["pages"] for o in pg["objects"]):
        result=result.replace("const val=()=>","if(st.文字对齐==='右对齐'){v.style.justifyContent='flex-end';v.style.textAlign='right';v.style.paddingRight='10px'}const val=()=>")
    if "nativeArtwork" in design:
        if __package__:from . import art_order
        else:import art_order
        targets={(t["窗口"],t["控件"]) for g in design["nativeArtwork"] for t in g["目标"] if t.get("图态反馈")=="跟随位值"}
        extended=any((p["title"],o["key"]) in targets and (o["kind"]!="切换" or o.get("device")!="Local HMI")
                     for p in design["pages"] for o in p["objects"])
        result=result.replace("</html>",art_order.overlay(extended)+"</html>")
    native_lamps=any(o.get("nativeWordLamp") for p in design["pages"] for o in p["objects"])
    if design.get("reviewOnlyWordStates") or native_lamps:
        if design.get("reviewOnlyWordStates"):result=result.replace("布局核对 · 未连接设备","多态控件布局核对 · 未生成原生控件 · 未连接设备")
        result=result.replace("const k=o.kind,cmd=[","const k=o.kind,cmd=k==='多态开关'||[")
        script=(engine.HOME/"word_states_preview.js").read_text("utf8")
        if native_lamps:script=script.replace("if(o.reviewOnly && o.states)","if((o.reviewOnly || o.nativeWordLamp) && o.states)")
        result=result.replace("if(k==='数值输入'){",script+"\n else if(k==='数值输入'){")
        result=result.replace("if(f.checkValidity())values.set(o.point,Number(f.value));","if(f.checkValidity()){values.set(o.point,Number(f.value));show(p.id)}")
    if any(o["kind"] in ("字符显示","字符输入") for p in design["pages"] for o in p["objects"]):
        branch="""if(k==='字符显示'){v.classList.add('value');v.textContent=values.get(o.point)||''}
 else if(k==='字符输入'){v.classList.add('value');const f=document.createElement('input');f.value=values.get(o.point)||'';
 const check=()=>f.setCustomValidity(new TextEncoder().encode(f.value).length>2*o.span-1?'超过 UTF-8 字节容量':'');
 f.oninput=check;f.onkeydown=e=>{if(e.key==='Escape'){f.value=values.get(o.point)||'';check();f.blur()}else if(e.key==='Enter'&&!e.isComposing)f.blur()};
 f.onchange=()=>{check();if(f.reportValidity()){values.set(o.point,f.value);show(p.id)}};v.append(f)}
 else if(k==='数值输入'){"""
        result=result.replace("if(k==='数值输入'){",branch)
    if any("drawing" in o for p in design["pages"] for o in p["objects"]):
        paint="""if(o.drawing){const d=o.drawing;v.style.pointerEvents='none';v.setAttribute('aria-hidden','true');
 const canvas=document.createElement('canvas'),pad=k==='直线'?Math.ceil(d.width/2):0;
 canvas.width=r-l+2*pad;canvas.height=b-t+2*pad;Object.assign(v.style,{left:(l-pad)+'px',top:(t-pad)+'px',width:canvas.width+'px',height:canvas.height+'px'});
 v.append(canvas);const ctx=canvas.getContext('2d');
 if(k==='矩形'){if(d.fill){ctx.fillStyle=d.fill;ctx.fillRect(0,0,canvas.width,canvas.height)}
 if(d.width){ctx.lineWidth=d.width;ctx.strokeStyle=d.stroke;ctx.strokeRect(d.width/2,d.width/2,canvas.width-d.width,canvas.height-d.width)}}
 else{ctx.translate(pad,pad);ctx.strokeStyle=d.stroke;ctx.lineWidth=d.width;ctx.lineCap='square';ctx.beginPath();ctx.moveTo(.5,d.up ? b-t-.5 : .5);ctx.lineTo(r-l-.5,d.up ? .5 : b-t-.5);ctx.stroke()}
 C.append(v);continue}
 """
        result=result.replace("const val=()=>",paint+"const val=()=>")
    if any("condition" in o for p in design["pages"] for o in p["objects"]):
        result=result.replace("const val=()=>","""const gate=o.condition;
 if(gate && Boolean(values.get(gate.point))!==gate.enableOn){
   if(gate.hide)continue;
   v.disabled=true;v.setAttribute('aria-disabled','true');v.style.cursor='default';
 }
 const val=()=>""")
    return result


def prepare(q):
    p=engine.profiles().get(q.get("母版"))
    if not p:raise ValueError("未知母版")
    model,_,_,ops=engine.plan(q,p,review_only=True)
    design=dict(schema="weintek-review/1.3",project=q["项目名"],template=q["母版"],canvas=p["canvas"],
                baseHash=p["sha256"],pages=model,macros=ops.macros,alarms=list(ops.alarms.values()),sampling=ops.sampling)
    if "原生图库" in q:design["nativeArtwork"]=q["原生图库"]
    if any(o.get("reviewOnly") for pg in model for o in pg["objects"]):design["reviewOnlyWordStates"]=True
    if "共用配置" in q:design["sharedBottom"]={r["window"]:r["after"] for r in ops.shared["underlays"]}
    if q.get("项目名")=="六区工艺操作台":
        if __package__:from . import six_demo_example
        else:import six_demo_example
        demo=six_demo_example.preview_order(q)
        if demo is not None:design["sixPageLocalDemo"]=demo
    data=json.dumps([q,design,hashlib.sha256(html(design).encode()).hexdigest()],sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False)
    return design,hashlib.sha256(data.encode()).hexdigest()


def export(args):
    engine.keys(args,("dest",),("request","request_path","excel"))
    if ("request" in args)==("request_path" in args):raise ValueError("需求对象与需求路径二选一")
    if type(args.get("excel",False))!=bool:raise ValueError("excel 需要布尔值")
    q=args["request"] if "request" in args else engine.load(args["request_path"])
    if __package__:from . import engineering_tables
    else:import engineering_tables
    fmt=q.get("schema") if isinstance(q,dict) else None;flat=fmt in engineering_tables.FORMATS
    if flat:
        q=engineering_tables.load(q)
    design,pin=prepare(q);out=Path(args["dest"]).resolve()
    if out.exists():raise ValueError("请使用新核对目录")
    out.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as tmp:
        d=Path(tmp)/"review";d.mkdir()
        for name,obj in (("需求.json",q),("布局.json",design),("核对版本.json",{"sha256":pin})):
            (d/name).write_text(json.dumps(engine.provenance.marked(obj),ensure_ascii=False,indent=2),encoding="utf8")
        (d/"预览.html").write_text(html(design),encoding="utf8")
        if args.get("excel"):
            if __package__:from . import intake
            else:import intake
            if flat or design.get("reviewOnlyWordStates"):
                if __package__:from . import xlsx_input
                else:import xlsx_input
                xlsx_input.write(q,d/"需求核对.xlsx",engineering_tables=flat,feature_tables=fmt in (engineering_tables.FULL,engineering_tables.FULL_WORD),
                                 word_state_tables=fmt==engineering_tables.FULL_WORD)
            else:intake.write_review_xlsx(q,d/"需求核对.xlsx")
        d.rename(out)
    return dict(reviewDir=str(out),reviewSha256=pin,preview=str(out/"预览.html"),excel=str(out/"需求核对.xlsx") if args.get("excel") else None)


def build(args):
    engine.keys(args,("review_dir","confirmed_sha256","dest"),("template_path",))
    r=Path(args["review_dir"]);q=engine.load(r/"需求.json");design,pin=prepare(q)
    if (pin!=args["confirmed_sha256"] or engine.load(r/"核对版本.json")!={"sha256":pin}
            or engine.load(r/"布局.json")!=design or (r/"预览.html").read_text("utf8")!=html(design)):
        raise ValueError("核对版本不符或需求/布局发生变化，请重新预览确认")
    return engine.build(dict(request=q,dest=args["dest"],template_path=args.get("template_path")))
