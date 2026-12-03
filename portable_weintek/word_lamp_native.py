# Source: pcyamzguy12138/weintek-hmi-mcp
"""Three consecutive, text-only Value states on the qualified local LW word lamp."""
import struct
if __package__:from . import native
else:import native

STOCK=(3451471,6431,"0083dcd4989aefe094c35fbf2b5fed2270e4e645a482a7f0df50b66268a95c5d")
VALUE_ATTRIBUTES=bytes.fromhex("0202020101010100000000000500010003000000")+bytes.fromhex("0100000100000000")*3+bytes(4)

def eligible(o,profile):
    return (profile["sha256"]=="4a6f1a02562144916216e4f88c594eff9619bce0f8b6ab021b096a86741896d7"
            and o["kind"]=="字状态指示灯" and (o["device"],o["area"],o["dataType"])==("Local HMI","LW","UINT16")
            and [s["value"] for s in o["states"]]==[0,1,2] and all(set(s)=={"value","caption"} for s in o["states"]))

def render(body,o,ident):
    at,size,pin=STOCK;r=body[at:at+size]
    if native.digest(r)!=pin:raise ValueError("未识别的原生字灯底板记录")
    f=native.fields(r);a=f[13][0];cfg=f[6][1]+16;rect=o["rect"];font="黑体" if any(not s["caption"].isascii() for s in o["states"]) else "Arial"
    # Value mode stores both a per-state attribute vector and a display-state count.
    edits=[(cfg,cfg+4,native.P(3)),(cfg+4+3*8,cfg+4+5*8,b""),(a-89,a-85,native.P(3)),
           (a-93,a-89,native.P(ident)),(a-63,a-47,native.P(*rect)),(*f[4][:2],native.string(str(o["address"]))),
           (f[7][1],f[7][1]+1,b"\0"),(*f[8][:2],native.string("")),(f[19][0],f[22][1]+16,b"")]
    for i,s in enumerate(o["states"]):
        k=13+i*2;z=f[k+1][1]
        edits.extend([(*f[k][:2],native.string(s["caption"])),(*f[k+1][:2],native.string(font)),
                      (z,z+13,bytes([24])+native.P(rect[0]+8,rect[1]+5)+bytes.fromhex("17394700"))])
    return native.splice(r,edits)

def read(r):
    f=native.fields(r)
    if len(f)!=19:raise ValueError("三态字灯字段数量不符")
    a=f[13][0]
    if (r[2]!=24 or r[f[6][1]:f[7][0]]!=VALUE_ATTRIBUTES or
        r[a-94]!=24 or struct.unpack_from("<I",r,a-89)[0]!=3 or f[2][2]!="Local HMI" or
        r[f[4][0]-3]!=8 or not f[4][2].isascii() or not f[4][2].isdigit() or r[f[7][1]] or f[8][2]):
        raise ValueError("不支持的原生字灯记录")
    fonts=[]
    for i in (14,16,18):
        z=f[i][1];fonts.append(dict(family=f[i][2],size=r[z],position=list(struct.unpack_from("<2i",r,z+1)),color="#"+r[z+9:z+12].hex()))
    return dict(kind="字状态指示灯",rect=list(struct.unpack_from("<4i",r,a-63)),device=f[2][2],area="LW",address=int(f[4][2]),
                writable=False,dataType="UINT16",states=[dict(value=i,caption=f[13+i*2][2]) for i in range(3)],fonts=fonts,text="")
