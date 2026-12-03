# Source: pcyamzguy12138/weintek-hmi-mcp
"""An all-category native ED list. Acknowledgement writes only Local HMI LW0."""
import struct

if __package__:from . import native,local_controls
else:import native,local_controls


def control(spec,ident):
    orig=local_controls.read("event")
    if (native.digest(orig)!="5665f3be68349625327c840f53f920106d1d92bf67afc8266ff70269cfe1997f"
            or orig[740:756]!=native.P(708,475,1007,674)):
        raise ValueError("事件显示原型指纹不符")
    return native.splice(orig,[(710,714,native.P(ident)),(740,756,native.P(*spec["rect"]))])


def verify(rec,spec):
    fs=native.fields(rec)
    if (rec[:3]!=b"\x01\x80\x32" or any(fs[i][2]!="Local HMI" for i in (1,2,3))
            or fs[4][2]!="0" or list(struct.unpack_from("<4i",rec,740))!=spec["rect"]):
        raise ValueError("事件显示回读与需求不符")
