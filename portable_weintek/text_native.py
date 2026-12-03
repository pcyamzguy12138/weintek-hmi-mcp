# Source: pcyamzguy12138/weintek-hmi-mcp
"""Bounded direct-LW character objects from the clean landscape factory template."""
import struct
if __package__:from . import native as n
else:import native as n

DONORS={"字符显示":(3457902,802,"694d2713b2830829616b9f11fde90efa5cd4a47aff5ff318efcd7127ec4f7e99",32),
        "字符输入":(3531651,731,"00ba07a9ad9fe8482ee32971c3c0fd0aec968558efbc757619a13afa4575222c",31)}


def render(body,spec,ident):
    at,size,pin,typ=DONORS[spec["kind"]];r=body[at:at+size]
    if n.digest(r)!=pin:raise ValueError("字符原型与已登记底板不符")
    span=spec["span"];address=spec["address"]
    if (spec["device"],spec["area"],spec["dataType"])!=("Local HMI","LW","STRING") or not 1<=span<=32 or not 100<=address<=8000-span:
        raise ValueError("不支持的字符绑定")
    f=n.fields(r);a=f[15][0];z=f[16][1];rect=spec["rect"]
    if r[a-94]!=typ:raise ValueError("字符对象布局与原型不符")
    # The stock AE belongs to a system page and has a conditional LB gate.
    # A newly created ordinary input uses the editor-saved unconditional profile.
    gate=f[10][1]+32
    if r[gate]!=(3 if typ==31 else 0):raise ValueError("字符原型启用条件有变化")
    return n.splice(r,[(gate,gate+1,bytes([r[gate]&~1])),(a-93,a-89,n.P(ident)),(a-63,a-47,n.P(*rect)),
        (f[3][1],f[4][0],bytes(20)+bytes([8,0,0])),(*f[4][:2],n.string(str(address))),
        (*f[5][:2],n.string("0")),(*f[6][:2],n.string("0")),(f[6][1]+3,f[6][1]+4,bytes([span])),
        (f[7][1],f[7][1]+1,b"\0"),(*f[8][:2],n.string("")),
        (f[14][1]+3,f[14][1]+4,b"\x08"),(*f[15][:2],n.string("A"*(2*span))),(*f[16][:2],n.string("黑体")),
        (z,z+13,b"\x14"+n.P(rect[0]+6,rect[1]+6)+bytes.fromhex("17394700"))])


def read(r):
    f=n.fields(r);typ=r[2];a=f[15][0];z=f[16][1];span=r[f[6][1]+3]
    if (typ not in (31,32) or len(f)!=17 or r[a-94]!=typ or f[1][2]!=f[2][2] or f[2][2]!="Local HMI"
        or r[f[3][1]:f[4][0]]!=bytes(20)+bytes([8,0,0]) or r[f[7][1]] or f[8][2] or
        not 1<=span<=32 or f[15][2]!="A"*(2*span) or r[f[14][1]+3]!=8 or r[f[10][1]+32]&1):
        raise ValueError("不是已登记的直接 LW 字符对象")
    return dict(kind="字符输入" if typ==31 else "字符显示",device=f[2][2],area="LW",address=int(f[4][2]),span=span,
                dataType="STRING",writable=typ==31,rect=list(struct.unpack_from("<4i",r,a-63)),
                fonts=[dict(family=f[16][2],size=r[z],position=list(struct.unpack_from("<2i",r,z+1)),color="#"+r[z+9:z+12].hex())])
