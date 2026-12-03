# Source: pcyamzguy12138/weintek-hmi-mcp
"""Named, paired, offline-only Value-mode lamp checks for the public assembler."""
import hashlib
from pathlib import Path
import time
if __package__:from . import engine,interaction,interaction_io as io,interaction_evidence as ev,vendor
else:import engine,interaction,interaction_io as io,interaction_evidence as ev,vendor


def verify_targets(lamp,driver,states):
    if (lamp.get("recordTag")!="WL" or lamp.get("writable") is not False or lamp.get("stateCount")!=3
        or driver.get("kind")!="数值输入" or not driver.get("writable") or driver.get("dataType")!="UINT16"
        or driver.get("decimals")!=0 or "engineering" in driver or not driver.get("limits") or
        not driver["limits"][0]<=0<=2<=driver["limits"][1] or
        (lamp.get("area"),lamp.get("device"))!=("LW","Local HMI") or
        any(lamp.get(k)!=driver.get(k) for k in ("device","area","address")) or
        [s["text"] for s in lamp.get("textStates",[])]!=states or len(states)!=3 or len(set(states))!=3):
        raise ValueError("需要同址本机 LW 数值输入、0~2 允许范围和三个可区分的原生字灯文案")


def run(a):
    from PIL import Image
    engine.keys(a,("mode","runtime","expected_runtime_sha256","dest","route","target","driver","states"),("executable_path",))
    rt=Path(a["runtime"]).resolve(strict=True);pin=a["expected_runtime_sha256"];ww,_=interaction.decoded(rt,pin)
    if a["target"]["window"]!=a["driver"]["window"]:raise ValueError("驱动输入与字灯必须同页")
    lamp=interaction.control(ww,a["target"],{"字状态指示灯"});driver=interaction.control(ww,a["driver"],{"数值输入"})
    states=a["states"];verify_targets(lamp,driver,states)
    out=Path(a["dest"]).resolve();out.mkdir(parents=True,exist_ok=False);images=[];events=[];hashes=[]
    session=interaction.Session(rt,pin,out,a.get("executable_path"),foreground=True)
    result=dict(ok=False,runtimeSha256=pin,recordTag="WL",area="LW",address=lamp["address"],rect=lamp["rect"],
                expectedCaptions=[states[i] for i in (0,1,2,0)],observations=events,fieldVerified=False,deviceActions=False)
    try:
        with session:
            result["navigation"]=interaction.navigate(session,ww,a["route"])
            for i,value in enumerate((0,1,2,0)):
                session.tap(driver["rect"]);time.sleep(.45)
                io.numeric_keys(session.owned,session.main,str(value));time.sleep(.85)
                frame=session.snap(f"state-{i}")
                with Image.open(frame["path"]) as im:crop=im.crop(ev.box(lamp["rect"],im.size)).convert("RGB")
                digest=hashlib.sha256(crop.tobytes()).hexdigest();images.append(crop);hashes.append(digest)
                events.append(dict(input=value,expected=states[value],frame=Path(frame["path"]).name,cropSha256=digest))
        sheet=Image.new("RGB",(images[0].width,sum(v.height+12 for v in images)),"white");y=0
        for img in images:sheet.paste(img,(0,y));y+=img.height+12
        path=out/"四次字灯显示.png";sheet.save(path)
        obs=io.read_image_text(path);texts=["".join(s.split()) for s in obs["texts"]]
        result.update(actualCaptions=obs["texts"],ocr=obs,sameFirstAndLast=hashes[0]==hashes[-1],distinctFrames=len(set(hashes)))
        if (texts!=["".join(s.split()) for s in result["expectedCaptions"]] or not result["sameFirstAndLast"]
            or result["distinctFrames"]!=3 or not session.report["runtimeUnchanged"]):
            raise ValueError("实际四次显示、复归像素或运行文件与期望不符")
        result["ok"]=True
    except Exception as exc:result["error"]=str(exc)
    return vendor.receipt(out,"word-lamp-check",result)
