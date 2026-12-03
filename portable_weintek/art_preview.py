# Source: pcyamzguy12138/weintek-hmi-mcp
"""Place pinned original artwork in the same pixel rectangles as a reviewed layout."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
if __package__:from . import art_library,engine,review
else:import art_library,engine,review


def render(args):
    engine.keys(args,("review_dir","assignments","dest"))
    folder=Path(args["review_dir"]);out=Path(args["dest"]).resolve()
    design,pin=review.prepare(engine.load(folder/"需求.json"))
    if engine.load(folder/"布局.json")!=design or engine.load(folder/"核对版本.json")!={"sha256":pin}:raise ValueError("布局与核对版本不一致")
    if out.exists():raise ValueError("图库预览须使用新目录")
    assignments=args["assignments"]
    if not isinstance(assignments,list) or not 1<=len(assignments)<=64:raise ValueError("请提供 1~64 项图片位置")
    refs={(p["title"],o["key"]):(p["id"],o) for p in design["pages"] for o in p["objects"]}
    seen=set();data=[];receipt=[];budget=0
    for a in assignments:
        engine.keys(a,("window","control","path","entry"),("states","fit"))
        key=(a["window"],a["control"])
        if key in seen or key not in refs:raise ValueError("控件不存在或指定了两次："+str(key))
        seen.add(key);wid,obj=refs[key]
        pic=art_library.resolve(dict(path=a["path"],entry=a["entry"]))
        states=a.get("states",[0]);fit=a.get("fit","original")
        if fit not in ("original","contain") or not isinstance(states,list) or not 1<=len(states)<=2:raise ValueError("图项需指定 1 或 2 个状态；缩放须显式选择 contain")
        l,t,r,b=obj["rect"];images=[];sizes=[];hashes=[]
        for n in states:
            if type(n)!=int or n<0 or n>=len(pic["states"]):raise ValueError("图态索引不存在")
            parts=pic["states"][n]["images"]
            if len(parts)!=1:raise ValueError("复合图态不能充作单张底图")
            im=parts[0];w,h=im["width"],im["height"]
            if fit=="original" and (w>r-l or h>b-t):raise ValueError(f"原图 {w}x{h} 超过控件 {r-l}x{b-t}，请重新布局或显式选 contain")
            images.append(im["dataUri"]);sizes.append([w,h]);hashes.append(im["sha256"]);budget+=len(images[-1])
            if budget>16*1024**2:raise ValueError("预览内联图过大，请减少图项")
        data.append(dict(id=wid,key=key[1],point=obj.get("point"),fit=fit,images=images))
        receipt.append(dict(window=key[0],control=key[1],rect=obj["rect"],fit=fit,entry=pic["entry"],states=states,sizes=sizes,imageHashes=hashes))
    overlay="""<script>
const artwork=__ART__;
function paintArt(){for(const a of artwork){if(Number(menu.value)!==a.id)continue;
  const v=Array.from(C.children).find(el=>el.dataset.key===a.key);if(!v)continue;
  const idx=a.images.length===2&&values.get(a.point)?1:0;
  v.style.backgroundImage='url("'+a.images[idx]+'")';v.style.backgroundPosition='center';v.style.backgroundRepeat='no-repeat';
  v.style.backgroundSize=a.fit==='original'?'auto':'contain';v.style.backgroundColor='transparent';
}}
new MutationObserver(paintArt).observe(C,{childList:true});paintArt();
</script>"""
    payload=json.dumps(data,ensure_ascii=False).replace("<","\\u003c")
    html=review.html(design).replace("</html>",overlay.replace("__ART__",payload)+"</html>")
    out.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as td:
        d=Path(td)/"art";d.mkdir()
        (d/"图库预览.html").write_text(html,encoding="utf8")
        (d/"选图位置.json").write_text(json.dumps(dict(reviewSha256=pin,assignments=receipt,nativeBound=False),ensure_ascii=False,indent=2),encoding="utf8")
        d.rename(out)
    return dict(preview=str(out/"图库预览.html"),placements=str(out/"选图位置.json"),count=len(data),nativeBound=False)
