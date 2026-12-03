# Source: pcyamzguy12138/weintek-hmi-mcp
"""Freeze two ordered pictures once, then reuse them for review and native assembly."""
import base64
import copy
import io
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
if __package__:from . import art_library,engine,native,native_art_core as core,native_art_images
else:import art_library,engine,native,native_art_core as core,native_art_images

SECTION="原生图库"
MIME={"PNG":"image/png","BMP":"image/bmp","JPEG":"image/jpeg"}
MAX=2*1024**2

def feedback_bit(o):
    if o.get("kind") not in engine.typed_controls.BIT_ACTIONS:return False
    return o.get("area")==("LB" if o.get("device")=="Local HMI" else "0x") and bool(o.get("device"))

def state(raw):
    if not 0<len(raw)<=MAX:raise ValueError("单态图片超过 2 MiB")
    if raw.startswith(art_library.PNG):
        info=art_library._png(raw);fmt="PNG";size=[info["width"],info["height"]]
    else:
        from PIL import Image
        with Image.open(io.BytesIO(raw)) as im:
            fmt=im.format;size=list(im.size)
            if fmt not in MIME or size[0]*size[1]>16_000_000:raise ValueError("不支持的已有图态")
            im.verify()
    b=base64.b64encode(raw).decode()
    return {"格式":fmt,"尺寸":size,"SHA256":native.digest(raw),"数据块":[b[i:i+4096] for i in range(0,len(b),4096)]}

def raw_state(s):
    engine.keys(s,("格式","尺寸","SHA256","数据块"))
    parts=s["数据块"]
    if not isinstance(parts,list) or not 1<=len(parts)<=685 or any(not isinstance(x,str) or not 1<=len(x)<=4096 for x in parts):raise ValueError("封存图片数据块错误")
    raw=base64.b64decode("".join(parts),validate=True)
    if state(raw)!=s:raise ValueError("封存图片格式、像素、内容或指纹不匹配")
    return raw


def check_target(t,lookup,used,imgs):
    key=(t["窗口"],t["控件"])
    if key not in lookup:raise ValueError("图项目标不存在："+str(key))
    if key in used:raise ValueError("图项目标重复："+str(key))
    o=lookup[key];used.add(key)
    if "图态反馈" in t and (t["图态反馈"]!="跟随位值" or not feedback_bit(o)):
        raise ValueError("跟随位值图态仅支持本机 LB 或标准 Modbus 0x 的可写位按钮")
    if o["kind"] not in ("切换","复位","置位","点动","指示灯"):raise ValueError("尚不支持该对象的原生图态："+o["kind"])
    l,y,r,b=o["rect"];fit=t.get("尺寸策略","原尺寸")
    if fit not in ("原尺寸","按控件矩形"):raise ValueError("尺寸策略: 原尺寸/按控件矩形")
    if fit=="原尺寸" and any(s["尺寸"]!=[r-l,b-y] for s in imgs):raise ValueError(f"{key} 原图 {imgs[0]['尺寸']}，控件 {[r-l,b-y]}。请改矩形或明确选择按控件矩形")

def validate(rows,model,profile):
    if profile["sha256"]!=core.FACTORY_SHA:raise ValueError("原生图库仅开放已识别的横屏底板")
    if not isinstance(rows,list) or not 1<=len(rows)<=32:raise ValueError("原生图库需要 1~32 个图组")
    lookup={(p["title"],o["key"]):o for p in model for o in p["objects"]}
    used=set();names=set();amount=0
    for row in rows:
        engine.keys(row,("名称","两态","目标"),("已有组","来源","状态选择"))
        name=row["名称"]
        if ("已有组" in row)==("来源" in row) or name in names:raise ValueError("已有组与新图来源二选一，名称须唯一")
        engine.text(name,48);names.add(name)
        if "已有组" in row and not re.fullmatch(r"[0-9a-f]{32}",row["已有组"]):raise ValueError("已有图组 GUID 无效")
        if "来源" in row:
            engine.keys(row["来源"],("图库SHA256","图项"),("制备",))
            if not re.fullmatch("[a-f0-9]{64}",row["来源"]["图库SHA256"]) or not name.isascii():raise ValueError("新图组需要原图库指纹和唯一的 ASCII 名称")
        imgs=row["两态"]
        if not isinstance(imgs,list) or len(imgs)!=2:raise ValueError("请按关、开顺序给两态")
        for s in imgs:
            amount+=len(raw_state(s))
            if amount>8*1024**2:raise ValueError("本需求封存的图态总量超过 8 MiB")
        if "来源" in row and (any(s["格式"]!="PNG" for s in imgs) or imgs[0]["尺寸"]!=imgs[1]["尺寸"]):raise ValueError("新库目前仅支持等尺寸双态 PNG")
        if "状态选择" in row:
            indices=row["状态选择"]
            if ("已有组" not in row or not name.isascii() or not isinstance(indices,list) or len(indices)!=2
                    or any(type(i) is not int or i<0 for i in indices)):
                raise ValueError("已有组状态选择需要 ASCII 名称和两个非负索引")
        if "来源" in row and "制备" in row["来源"]:
            prep=row["来源"]["制备"]
            engine.keys(prep,("原状态数","选择","图层策略","原图层","原生多层","原生多态"))
            if prep["原生多层"] is not False or prep["原生多态"] is not False:raise ValueError("不得把合成/选态声明为原生多层或多态控件")
            native_art_images.selection(prep["原状态数"],prep["选择"])
            layers=prep["原图层"]
            if not isinstance(layers,list) or len(layers)!=2:raise ValueError("图态制备需要两组原图层")
            source=[]
            for group in layers:
                if not isinstance(group,list) or not group:raise ValueError("原图层不能为空")
                source.append([raw_state(s) for s in group])
                amount+=sum(len(raw) for raw in source[-1])
                if amount>8*1024**2:raise ValueError("本需求封存的图态总量超过 8 MiB")
            rendered,_=native_art_images.prepare(source,layer_mode=prep["图层策略"])
            if [native.digest(p) for p in rendered]!=[s["SHA256"] for s in imgs]:raise ValueError("原图层合成内容不等于封存两态")
        if not isinstance(row["目标"],list) or not row["目标"]:raise ValueError("图组必须指定目标")
        for t in row["目标"]:
            engine.keys(t,("窗口","控件"),("尺寸策略","图态反馈"))
            check_target(t,lookup,used,imgs)

def freeze(a):
    """Merge externally selected images into a movable, path-free review request."""
    engine.keys(a,("request_path","assignments","dest"),("template_path",))
    if __package__:from . import engineering_tables,review
    else:import engineering_tables,review
    q=engine.load(a["request_path"])
    if q.get("schema") in engineering_tables.FORMATS:q=engineering_tables.load(q)
    return review.export(dict(request=seal(q,a["assignments"],a.get("template_path")),dest=a["dest"]))


def table_assignments(rows,root=None,*,locations=None):
    """Resolve only the FLBX files named by the engineer; group rows sharing the same ordered states."""
    if not isinstance(rows,list) or not 1<=len(rows)<=256:raise ValueError("图库选用需要 1~256 个目标")
    grouped={};seen={}
    for i,r in enumerate(rows,1):
        where=f"图库选用第 {i} 行："
        engine.keys(r,("窗口","控件"),("图库","图项","已有组","组名","关态","开态","尺寸策略","图层策略"))
        if not all(isinstance(r[k],str) and r[k].strip() for k in ("窗口","控件")):raise ValueError(where+"窗口和控件须为非空名称")
        target=r["窗口"],r["控件"]
        if target in seen:raise ValueError(f"{where}{target} 与第 {seen[target]} 行的目标重复")
        seen[target]=i
        if ("关态" in r)!=("开态" in r):raise ValueError(where+"关态和开态须成对填写")
        a={}
        if "组名" in r:a["name"]=engine.text(r["组名"],48)
        if "关态" in r:
            if any(type(r[k])!=int or r[k]<0 for k in ("关态","开态")):raise ValueError(where+"状态序号须为非负整数")
            a["state_indices"]=[r["关态"],r["开态"]]
        if "已有组" in r:
            if {"图库","图项","图层策略"}&r.keys():raise ValueError(where+"已有组不能混用外部图库字段")
            a["group"]=r["已有组"]
        else:
            if root is None:raise ValueError(where+"内联需求须指定 art_root 指向图库目录")
            if not isinstance(r.get("图库"),str) or type(r.get("图项")) not in (int,str):raise ValueError(where+"须填写 FLBX 相对路径和图项名或索引")
            rel=Path(r["图库"]);base=Path(root).resolve(strict=True)
            if rel.anchor or ".." in rel.parts or rel.suffix.lower()!=".flbx":raise ValueError(where+"图库必须为根目录内的相对 FLBX 路径")
            path=(base/rel).resolve(strict=True)
            if not path.is_relative_to(base) or not path.is_file():raise ValueError(where+"图库超出根目录或不是文件")
            a.update(library=str(path),entry=r["图项"])
            mode=r.get("图层策略","单层")
            if mode not in ("单层","合成"):raise ValueError(where+"图层策略须为单层或合成")
            if mode=="合成":a["layer_mode"]="composite"
        fit=r.get("尺寸策略","原尺寸")
        if fit not in ("原尺寸","按控件矩形"):raise ValueError(where+"未知尺寸策略")
        key=json.dumps(a,sort_keys=True,ensure_ascii=False)
        grouped.setdefault(key,dict(a,targets=[]))["targets"].append(dict(window=r["窗口"],control=r["控件"],fit="original" if fit=="原尺寸" else "stretch"))
    if locations is not None:locations.update(seen)
    return list(grouped.values())


def resolve_input(doc,root=None,template_path=None):
    """Consume engineer rows and seal external selections before review or form conversion."""
    if __package__:from . import engineering_tables as nt
    else:import engineering_tables as nt
    q=dict(doc);rows=q.pop("图库选用")
    if q.get("schema") in nt.FORMATS:q=nt.load(q)
    locations={};assignments=table_assignments(rows,root,locations=locations)
    return seal(q,assignments,template_path,locations=locations)


def seal(request,assignments,template_path=None,*,locations=None):
    if __package__:from . import native_art
    else:import native_art
    q=copy.deepcopy(request);profile=engine.profiles().get(q.get("母版"))
    if not profile:raise ValueError("未知母版")
    if not isinstance(assignments,list) or not 1<=len(assignments)<=32:raise ValueError("请提供 1~32 组稿")
    pages=engine.plan(q,profile,review_only=True)[0]
    lookup={(p["title"],o["key"]):o for p in pages for o in p["objects"]}
    used={(t["窗口"],t["控件"]) for g in q.get(SECTION,[]) for t in g["目标"]}
    rows=q.setdefault(SECTION,[]);factory=None;seen_files={}
    for item in assignments:
        engine.keys(item,("targets",),("group","library","library_sha256","entry","name","state_indices","layer_mode"))
        targets=[]
        for t in item["targets"]:
            engine.keys(t,("window","control"),("fit",))
            targets.append({"窗口":t["window"],"控件":t["control"],"尺寸策略":{"original":"原尺寸","stretch":"按控件矩形"}[t.get("fit","original")]})
            if feedback_bit(lookup.get((t["window"],t["control"]),{})):targets[-1]["图态反馈"]="跟随位值"
        if "group" in item:
            if set(item)-{"group","targets","state_indices","name"}:raise ValueError("已有图组支持 group/targets/state_indices/name")
            if factory is None:
                f=engine.find_factory(profile,template_path).read_bytes();core.qualify(f);_,factory=native.decode(f)
            group=native_art._group(core.banks(factory),item["group"])
            chosen=native_art_images.selection(len(group["states"]),item.get("state_indices"))
            pics=[factory[group["states"][i]["offset"]:group["states"][i]["offset"]+group["states"][i]["length"]] for i in chosen]
            projected=len(group["states"])!=2 or chosen!=[0,1]
            fallback=("Projected_"+group["guid"][:12]+"_"+"_".join(map(str,chosen)) if projected else group["name"] or "Existing_"+group["guid"][:12])
            row={"名称":item.get("name",fallback),"已有组":group["guid"],"两态":[state(p) for p in pics],"目标":targets}
            if projected:row["状态选择"]=chosen
            rows.append(row)
        else:
            engine.keys(item,("library","entry","targets"),("library_sha256","name","state_indices","layer_mode"))
            path=Path(item["library"]).resolve(strict=True);raw=art_library._read_file(path,art_library.LIB_LIMIT)
            pin=native.digest(raw)
            if pin!=item.get("library_sha256",pin) or seen_files.setdefault(path,pin)!=pin:raise ValueError("FLBX SHA256 mismatch")
            entries=art_library._parse(raw);pngs,origin=native_art._selected_pngs(raw,entries,item)
            provenance={"图库SHA256":pin,"图项":item["entry"]}
            if "state_indices" in item or item.get("layer_mode","reject")!="reject":
                selected=[e for e in entries if e["entryIndex"]==origin["entryIndex"]][0]
                prep=origin["preparation"]
                provenance["制备"]={"原状态数":prep["sourceStateCount"],"选择":prep["stateIndices"],"图层策略":prep["layerMode"],
                    "原图层":[[state(raw[im["offset"]:im["offset"]+im["length"]]) for im in selected["states"][i]] for i in prep["stateIndices"]],
                    "原生多层":False,"原生多态":False}
            identity=[pin,origin["entryIndex"],origin["preparation"]["stateIndices"],origin["preparation"]["layerMode"]]
            name=item.get("name","Art_"+native.digest(json.dumps(identity).encode())[:20])
            rows.append({"名称":name,"来源":provenance,"两态":[state(p) for p in pngs],"目标":targets})
        for t in targets:
            try:check_target(t,lookup,used,rows[-1]["两态"])
            except ValueError as exc:
                if locations is None:raise
                line=locations[t["窗口"],t["控件"]]
                raise ValueError(f"图库选用第 {line} 行：{exc}") from exc
    return q

def flbx(row):
    def text(v):raw=v.encode();return core.U16(len(raw))+raw
    b=core.U16(3)+text("flbx")+core.U16(1)+core.U32(1)+core.U16(1)+text(row["名称"])+core.U32(2)
    for s in row["两态"]:
        raw=raw_state(s);b+=core.U16(1)+text("PNG")+core.U16(2)+core.FLBX_META+core.U32(len(raw))+raw
    return b

def apply_feedback(project,base,keys):
    """Only called for newly generated records, never to replace an opaque project's controls."""
    if __package__:from . import source_view
    else:import source_view
    import struct
    _,spans,raw,idx=source_view.records(project);head,body=native.decode(raw)
    factory=base.read_bytes();profile=engine.profiles()["clean-lab"];qual=core.qualify(factory)
    start,count=profile["native"]["donors"]["指示灯"];donor=native.decode(factory)[1][start:start+count]
    edits=[];expected={}
    for key in keys:
        at,size=spans[key];old=body[at:at+size];o=source_view.control(old);shape=core.drawing(old)
        if old[2]!=25 or not feedback_bit(o) or shape["selector"]!=0:
            raise ValueError("反馈型图态需要已挂图、已绑定的新建位按钮")
        f=native.fields(old);ident=struct.unpack_from("<I",old,f[12][0]-93)[0]
        lamp=native.control(donor,ident,o["rect"],"",device=o["device"],area=o["area"],address=o["address"])
        lamp=core.bind_record(lamp,shape["group"],qual)
        fields=native.fields(lamp)
        changes=[(*fields[i][:2],native.string("")) for i in (13,15)]
        for src,dst in ((13,14),(15,16)):
            changes.append((fields[dst][0],fields[dst][1]+13,old[f[src][0]:f[src][1]+13]))
        new=core.visible_toggle(native.splice(lamp,changes),o["kind"])
        expect=dict(o,text="");expected[key]=(expect,shape["group"])
        if source_view.control(new)!=expect:raise ValueError("反馈原型改变了绑定、尺寸、字体或动作")
        edits.append((at,at+size,new));idx["pages"][key[0]][key[1]].update(type=27,length=len(new),sha=native.digest(new))
    output=native.encode(head,native.splice(body,edits));idx["sourceSha256"]=native.digest(output)
    project.write_bytes(output);project.with_name("layout-index.json").write_text(json.dumps(idx,ensure_ascii=False,indent=2),"utf8")
    _,after,reread,_=source_view.records(project);outbody=native.decode(reread)[1]
    for key,(a,n) in after.items():
        rec=outbody[a:a+n]
        if key in expected:
            if (source_view.control(rec),core.drawing(rec)["group"])!=expected[key]:raise ValueError("图态反馈成品不符")
        else:
            pos,sz=spans[key]
            if rec!=body[pos:pos+sz]:raise ValueError("非目标控件发生变化")
    return output


def apply_order(rows,folder,base):
    if __package__:from . import native_art
    else:import native_art
    src=folder/"Demo.cmtp";logs=[]
    with TemporaryDirectory(dir=folder.parent) as tmp:
        for n,row in enumerate(rows):
            d=Path(tmp)/str(n);target=[dict(window=t["窗口"],control=t["控件"]) for t in row["目标"]]
            params=dict(project=src,factory_path=base,source_sha256=native.digest(src.read_bytes()),dest=d,targets=target)
            if "已有组" in row:
                params.update(mode="bind_existing",group=row["已有组"])
                if "状态选择" in row:params.update(state_indices=row["状态选择"],name=row["名称"])
            else:
                path=Path(tmp)/f"{n}.flbx";buf=flbx(row);path.write_bytes(buf)
                params.update(mode="import_flbx",library=path,library_sha256=native.digest(buf),entry=0,name=row["名称"])
            res=native_art.run(params);hashes=[s["SHA256"] for s in row["两态"]]
            if any([s["sha256"] for s in b["states"]]!=hashes for b in res["bindings"]):raise ValueError("CMTP 实际图态顺序或内容不同于需求")
            logs.append(dict(group=res["bindings"][0]["group"],route=params["mode"],hashes=hashes,targets=target,
                             source=row.get("来源"),stateIndices=row.get("状态选择"),nativeMultilayerControl=False,nativeMultistateControl=False))
            src=d/"Demo.cmtp"
        keys=[(t["窗口"],t["控件"]) for row in rows for t in row["目标"] if t.get("图态反馈")=="跟随位值"]
        raw=apply_feedback(src,base,keys) if keys else src.read_bytes()
        (folder/"Demo.cmtp").write_bytes(raw)
        (folder/"layout-index.json").write_bytes(src.with_name("layout-index.json").read_bytes())
    return raw,logs

def overlay(extended=False):
    script="""<script>
const skins=new Map(); for(const grp of design.nativeArtwork||[])for(const target of grp['目标']){
 const page=design.pages.find(p=>p.title===target['窗口']);skins.set(page.id+':'+target['控件'],grp['两态'].map(s=>'url("data:image/'+({'PNG':'png','BMP':'bmp','JPEG':'jpeg'}[s['格式']])+';base64,'+s['数据块'].join('')+'")'));}
function showSkins(){const page=design.pages.find(p=>p.id===Number(menu.value));for(const v of C.children){
 const o=page.objects.find(x=>x.key===v.dataset.key),s=skins.get(page.id+':'+v.dataset.key);if(!s||!o)continue;
 Object.assign(v.style,{backgroundImage:s[values.get(o.point)?1:0],backgroundSize:'100% 100%',backgroundRepeat:'no-repeat',border:'0',backgroundColor:'transparent'});}}
new MutationObserver(showSkins).observe(C,{childList:true});showSkins();
</script>"""
    if not extended:return script
    script=script.replace("function showSkins()", """const feedback=new Set();
for(const g of design.nativeArtwork)for(const t of g['目标'])if(t['图态反馈']==='跟随位值')
 feedback.add(design.pages.find(p=>p.title===t['窗口']).id+':'+t['控件']);
function showSkins()""")
    script=script.replace("if(!s||!o)continue;", """if(!o)continue;
 if(o.kind==='指示灯'){const on=!!values.get(o.point);v.classList.toggle('on',on);v.textContent=on?(o.alarm?'报警':'ON'):(o.alarm?'正常':'OFF')}
 if(!s)continue;""")
    script=script.replace("Object.assign(v.style", """if(feedback.has(page.id+':'+o.key)){v.style.color='transparent';v.style.borderRadius='0';v.setAttribute('aria-label',o.key)}
 Object.assign(v.style""")
    return script.replace("new MutationObserver", """// Refresh on press without replacing the captured button before release.
C.addEventListener('pointerdown',()=>queueMicrotask(showSkins));
new MutationObserver""")
