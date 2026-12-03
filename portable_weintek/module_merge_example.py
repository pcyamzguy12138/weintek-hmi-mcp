# Source: pcyamzguy12138/weintek-hmi-mcp
"""Independent synthetic pair; python -m portable_weintek.module_merge_example --factory PATH --dest NEW_FOLDER."""
import argparse
import json
from pathlib import Path

if __package__:
    from . import engine,native,review,module_merge as merge
else:
    import engine,native,review
    import module_merge as merge


def request(module,address):
    return {"schema":"weintek-project-assembly/1","母版":"clean-lab","项目名":"Synthetic Module "+module,
        "点位":[{"名称":"Value","设备":"Local HMI","地址":address,"类型":"UINT16","权限":"读写","下限":0,"上限":100}],
        "通讯":[],"配方":[],"报警":[],"样式":{"文字色":"#204060" if module=="A" else "#307050"},
        "宏":[{"名称":"Init","动作":[{"动作":"写常数","目标点":"Value","值":11 if module=="A" else 22}]}],
        "页面":[{"窗口":"Main","标题":"Module "+module,"行":[{"点位":"Value","控件":"数值输入","标识":"Set"}],
            "按钮":[{"名称":"Detail","目标窗口":"Detail","标识":"detail"},{"名称":"Init","执行宏":"Init","标识":"init"}]},
            {"窗口":"Detail","标题":"Detail "+module,"行":[{"点位":"Value","控件":"数显","标识":"Read"}]}]}


def module(root,mid,q,factory):
    root=Path(root);root.mkdir(parents=True,exist_ok=False)
    checked=review.export(dict(request=q,dest=root/"review"));built=engine.build(dict(request=q,dest=root/"build",template_path=factory))
    index=Path(built["project"]).with_name("layout-index.json")
    return dict(id=mid,review_dir=checked["reviewDir"],confirmed_sha256=checked["reviewSha256"],project=built["project"],index=str(index),
                source_sha256=built["sourceSha256"],index_sha256=native.digest(index.read_bytes()))


def build(factory,dest):
    root=Path(dest).resolve()
    if root.exists():raise ValueError("example destination must be new")
    root.mkdir(parents=True)
    modules=[module(root/"A","A",request("A","0100"),factory),module(root/"B","B",request("B","0200"),factory)]
    args=dict(modules=modules,template_path=str(factory),project_name="Combined Public Modules",
        links=[dict(**{"from":dict(module="A",window="Main"),"to":dict(module="B",window="Main")},name="Module B",id="crossB")])
    plan=merge.run(dict(args,mode="plan"))
    (root/"plan.json").write_text(json.dumps(plan,ensure_ascii=False,indent=2),"utf8")
    result=merge.run(dict(args,mode="build",expected_plan_sha256=plan["planSha256"],dest=root/"merged"))
    (root/"inputs.json").write_text(json.dumps(args,ensure_ascii=False,indent=2),"utf8")
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--factory",required=True);p.add_argument("--dest",required=True)
    a=p.parse_args();r=build(a.factory,a.dest)
    print(json.dumps(dict(project=r["project"],sourceSha256=r["sourceSha256"],controls=len(r["trace"]["controls"]),macros=len(r["trace"]["macros"]),nativeReadbackMatched=r["nativeReadbackMatched"]),ensure_ascii=False,indent=2))
