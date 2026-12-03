# Source: pcyamzguy12138/weintek-hmi-mcp
"""Register compatible native display records from an engineer's local EBPro project."""
import argparse
import os
from pathlib import Path
import struct
from tempfile import NamedTemporaryFile
if __package__:from . import native
else:import native

# File name, fingerprint, canonical byte count, object type, name, ID and geometry offsets.
SPECS={
    "event":("event-display.bin","5665f3be68349625327c840f53f920106d1d92bf67afc8266ff70269cfe1997f",1148,0x32,"",710,740,(708,475,1007,674)),
    "trend":("trend-display.bin","e4aefcff0df060d4e769f18698c35cbbf56741f7c6954c4d42597513ab0a977e",4668,0x29,"Plot0",2592,2622,(435,330,734,529))}
LABELS={"event":"报警事件列表","trend":"实时趋势图"}

def directory():
    override=os.environ.get("WEINTEK_NATIVE_ASSET_DIR")
    if override:return Path(override).expanduser().resolve()
    home=Path(os.environ.get("LOCALAPPDATA") or Path.home()/".local"/"share")
    return home/"weintek-hmi-mcp"/"controls"

def read(kind):
    name,pin,size,*_=SPECS[kind];path=directory()/name
    if path.is_file() and path.stat().st_size==size:
        data=path.read_bytes()
        if native.digest(data)==pin:return data
    raise ValueError(f"{LABELS[kind]}本机资源缺失或指纹不符：{path}。"
                     f"请运行 python -m portable_weintek.local_controls import {kind} <本机兼容样例.cmtp>")

def canonical(data,at,kind):
    _,pin,size,_,name,ident,geometry,rect=SPECS[kind]
    # Only instance properties may differ. A full-record hash validates everything else.
    n=data[at+6];ref=native.string(name);name_len=4+2*n
    if n>64:return None
    length=size+name_len-len(ref)
    raw=data[at:at+length]
    if len(raw)!=length:return None
    raw=bytearray(raw[:3]+ref+raw[3+name_len:])
    raw[ident:ident+4]=native.P(0)
    raw[geometry:geometry+16]=native.P(*rect)
    if kind=="trend":
        raw[2542]=0;struct.pack_into("<2d",raw,321,0,250)
    try:fonts=[end for start,end,font in native.fields(raw) if font=="仿宋" and start>geometry]
    except (ValueError,IndexError,struct.error):return None
    for i,end in enumerate(fonts):
        if end+9>size:return None
        xy=rect[:2] if i else ((rect[0]+rect[2])//2,(rect[1]+rect[3])//2)
        raw[end+1:end+9]=native.P(*xy)
    return bytes(raw) if native.digest(raw)==pin else None

def extract(path,kind):
    name,pin,size,code,*_=SPECS[kind]
    if path.suffix.lower()==".bin":
        if path.stat().st_size==size:
            data=path.read_bytes()
            if native.digest(data)==pin:return data
    elif path.suffix.lower()==".cmtp":
        if path.stat().st_size>256*1024*1024:raise ValueError("本机示例须小于 256 MiB")
        _,data=native.decode(path.read_bytes());marker=bytes((1,128,code))+native.MARK
        at=data.find(marker)
        while 0<=at<len(data)-6:
            record=canonical(data,at,kind)
            if record is not None:return record
            at=data.find(marker,at+len(marker))
    raise ValueError(f"在 {path.name} 未找到兼容的{LABELS[kind]}。见 docs/local-controls.md；未安装任何文件。")

def install(path,kind):
    record=extract(path,kind);target=directory()/SPECS[kind][0]
    target.parent.mkdir(parents=True,exist_ok=True)
    with NamedTemporaryFile(dir=target.parent,delete=False) as out:
        tmp=Path(out.name);out.write(record)
    try:tmp.replace(target)
    finally:tmp.unlink(missing_ok=True)
    return target

def main():
    cli=argparse.ArgumentParser(description=__doc__)
    sub=cli.add_subparsers(dest="action",required=True);sub.add_parser("status")
    reg=sub.add_parser("import");reg.add_argument("kind",choices=SPECS);reg.add_argument("file",type=Path)
    args=cli.parse_args()
    try:
        if args.action=="import":print(install(args.file,args.kind));return
        print(directory())
        for k in SPECS:
            try:read(k);state="ready"
            except ValueError:state="missing or incompatible"
            print(f"{k}: {state}")
    except (ValueError,OSError,struct.error) as exc:cli.exit(1,str(exc)+"\n")

if __name__=="__main__":main()
