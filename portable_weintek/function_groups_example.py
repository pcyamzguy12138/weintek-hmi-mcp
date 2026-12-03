# Source: pcyamzguy12138/weintek-hmi-mcp
"""Anonymous, local-only six-window demonstration; no machine addresses."""
def order():
    pages=["工艺总览","温区操作","传动巡检","参数核验","配方管理","报警记录"]
    points=[]
    def point(name,area,address,writable=False):
        p=dict(名称=name,设备="Local HMI",寄存区=area,地址=str(address),类型="BOOL" if area=="LB" else "UINT16",权限="读写" if writable else "只读")
        if writable and area=="LW":p.update(下限=0,上限=250)
        points.append(p)
    for n in range(1,7):
        point(f"温区{n}设定","LW",399+n,True);point(f"温区{n}实际","LW",419+n)
    for n in [1,3,5,8]:
        point(f"传动{n}命令","LB",120+n,True);point(f"传动{n}反馈","LB",140+n)
    for n in range(1,25):point(f"通道{n}状态","LB",200+n)
    groups=[dict(名称="六区温度",窗口=pages[1],编号=list(range(1,7)),模板=dict(名称="温区 {n}",设定点="温区{n}设定",实际点="温区{n}实际",单位="°C")),
            dict(名称="传动命令与反馈",窗口=pages[2],编号=[1,3,5,8],顺序="反序",动作="切换",模板=dict(名称="传动 {n}",命令点="传动{n}命令",反馈点="传动{n}反馈")),
            dict(名称="输入状态",窗口=pages[3],列数=6,编号=list(range(1,25)),顺序=[*range(1,13),*range(24,12,-1)],模板=dict(名称="通道 {n}",状态点="通道{n}状态"))]
    # This public sample does not pretend to contain the private machine's overview or recipes.
    other={pages[0]:"控件组演示：温区操作、传动巡检、参数核验",pages[4]:"本示例未配置配方",pages[5]:"本示例未配置报警"}
    return dict(schema="weintek-project-assembly/1",母版="clean-lab",项目名="通用控件组",点位=points,
        页面=[dict(窗口=p,标题=p,行=[{"文本":other[p]}] if p in other else []) for p in pages],功能需求=groups,配方=[],通讯=[],宏=[],报警=[])
