# Source: pcyamzguy12138/weintek-hmi-mcp
"""Standard driver 58 in the fingerprinted factory template; never opens a network socket."""
import ipaddress
import re
import struct

U16=struct.Struct("<H")
U32=struct.Struct("<I")
DRIVER=58
AREAS={"1x":1,"0x":2,"3x":9,"4x":11}
IP_BYTES=(15,19,23,27)


def devices(rows):
    if len(rows)>8:
        raise ValueError("公共模板最多支持 8 台 Modbus TCP 设备")
    result={}
    for r in rows:
        if not isinstance(r,dict) or set(r)!={"动作","设备名","驱动","传输","IP","端口","站号"}:
            raise ValueError("通讯须填写动作、设备名、驱动、传输、IP、端口和站号")
        name=r["设备名"]
        if ((r["动作"],r["驱动"],r["传输"])!=("新增设备","MODBUS TCP/IP","tcp") or
                not isinstance(name,str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,31}",name)):
            raise ValueError("需要标准 MODBUS TCP/IP 和独立的英文设备名")
        if not isinstance(r["IP"],str):
            raise ValueError("需要 IPv4 字符串")
        ip=ipaddress.IPv4Address(r["IP"])
        if ip.is_unspecified or ip.is_multicast or ip==ipaddress.IPv4Address("255.255.255.255"):
            raise ValueError("设备 IP 必须是单播地址")
        if type(r["端口"])!=int or not 1<=r["端口"]<=65535 or type(r["站号"])!=int or not 1<=r["站号"]<=247:
            raise ValueError("TCP 端口为 1~65535，站号为 1~247")
        if (name.lower() in {k.lower() for k in result} or
            any((v["ip"],v["port"],v["station"])==(str(ip),r["端口"],r["站号"]) for v in result.values())):
            raise ValueError("设备名称或 IP、端口、站号组合重复："+name)
        result[name]=dict(name=name,driver=DRIVER,ip=str(ip),port=r["端口"],station=r["站号"])
    return result


def point(row,net):
    required={"名称","设备","寄存区","地址","类型","权限"}
    writable=row.get("权限")=="读写"
    limits={"下限","上限"} if writable else set()
    if set(row)!=required|limits or row["设备"] not in net:
        raise ValueError("外部点位须引用本单设备并声明寄存区、地址、类型和权限；可写字还须上下限")
    area=row["寄存区"]
    formats={"1x":"BOOL","0x":"BOOL","3x":"UINT16","4x":"UINT16"}
    if not isinstance(area,str) or area not in formats or formats[area]!=row["类型"] or row["权限"] not in ("只读","读写") or writable and area!="4x":
        raise ValueError("位区用于只读 BOOL；字区用于 UINT16，只有 4x 可作数值输入")
    addr=row["地址"]
    if not isinstance(addr,str) or not re.fullmatch(r"[1-9][0-9]{0,4}",addr) or int(addr)>65535:
        raise ValueError("使用 EBPro 一基地址字符串 1~65535，寄存区须单独填写")
    if writable and (type(row["下限"])!=int or type(row["上限"])!=int or not 0<=row["下限"]<row["上限"]<=65535):
        raise ValueError("UINT16 输入限值须满足 0 ≤ 下限 < 上限 ≤ 65535")
    return dict(device=row["设备"],area=area,address=int(addr),dataType=row["类型"],access=row["权限"],
                **({"limits":[row["下限"],row["上限"]]} if writable else {}))


def device_record(local,dev):
    # Reuse the factory record layout; set the official TCP client's protocol defaults.
    r=bytearray(local[:186])
    struct.pack_into("<HHII",r,0,DRIVER,8000,dev["station"],0)
    r[12:15]=bytes((3,0,0))
    for i,v in zip(IP_BYTES,ipaddress.IPv4Address(dev["ip"]).packed,strict=True):
        r[i]=v
    U16.pack_into(r,29,dev["port"])
    r[33:39]=bytes.fromhex("017fff01010a")
    r[53]=128
    U32.pack_into(r,66,120);U32.pack_into(r,70,120)
    r[151]=16
    return bytes(r)


def tag(name,root):
    b=name.encode("ascii")
    return U16.pack(len(b))+b+root


def unique(data,key):
    if data.count(key)!=1:
        raise ValueError("设备表或标签目录不唯一")
    return data.index(key)


def edits(data,net,string):
    if not net:return []
    local=string("Local HMI")
    start=unique(data,U16.pack(1)+local+U16.pack(255))
    at=start+2+len(local);end=at+192
    if not data.startswith(b"\0"+string("(UTC+08:00)"),end):
        raise ValueError("工厂底板设备表边界不符")
    extra=b"".join(string(k)+device_record(data[at:end],v) for k,v in net.items())
    marker=b"\xff\xff\x01\x00\x0a\x00CTagObject"
    edge=unique(data,marker)-2
    root=bytes.fromhex("0101010000000400546167730100000000000000000000000000")
    old=U32.pack(1)+tag("Local HMI",root)
    if data[edge-len(old):edge]!=old:
        raise ValueError("工厂底板标签目录不符")
    folders=U32.pack(1+len(net))+b"".join(tag(k,root) for k in sorted(["Local HMI",*net]))
    return [(start,start+2,U16.pack(1+len(net))),(end,end,extra),(edge-len(old),edge,folders)]


def read_devices(data,net,string):
    if not net:return []
    local=string("Local HMI")
    at=unique(data,U16.pack(1+len(net))+local+U16.pack(255))+2+len(local)+192
    result=[]
    for name,expected in net.items():
        if not data.startswith(string(name),at):
            raise ValueError("外部设备名或槽号回读不符")
        at+=len(string(name));r=data[at:at+186];at+=len(r)
        actual=dict(name=name,driver=U16.unpack_from(r)[0],station=U32.unpack_from(r,4)[0],
                    ip=str(ipaddress.IPv4Address(bytes(r[k] for k in IP_BYTES))),port=U16.unpack_from(r,29)[0])
        if actual!=expected:
            raise ValueError("通讯驱动、站号或端点回读不符")
        result.append(actual)
    if not data.startswith(b"\0"+string("(UTC+08:00)"),at):
        raise ValueError("成品设备表边界不符")
    return result
