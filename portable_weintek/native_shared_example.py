# Source: pcyamzguy12138/weintek-hmi-mcp
"""Independent local-only shared-underlay + startup macro sample; never GUI.

python -m portable_weintek.native_shared_example --factory PATH --sample PATH --dest NEW_FOLDER
"""
import argparse
import json
from pathlib import Path

if __package__:
    from . import engine, native_shared as shared
else:
    import engine
    import native_shared as shared


def request():
    return {"schema":"weintek-project-assembly/1","母版":"clean-lab","项目名":"Native Shared Example",
        "点位":[{"名称":"BootValue","设备":"Local HMI","地址":"100","寄存区":"LW","类型":"UINT16","权限":"读写","下限":0,"上限":1000},
                  {"名称":"LocalProbe","设备":"Local HMI","地址":"200","寄存区":"LB","类型":"BOOL","权限":"读写"}],
        "通讯":[],"配方":[],"报警":[],
        "宏":[{"名称":"BootInit","动作":[{"动作":"写常数","目标点":"BootValue","值":42}]}],
        "页面":[
            {"窗口":"Main","标题":"Main","行":[{"点位":"BootValue","控件":"数显","标识":"BootRead"}],
             "按钮":[{"名称":"Settings","目标窗口":"Settings"},{"名称":"Run Init","执行宏":"BootInit"}]},
            {"窗口":"Settings","标题":"Settings","行":[{"点位":"BootValue","控件":"数值输入","标识":"BootEdit"}],
             "按钮":[{"名称":"Main","目标窗口":"Main"}]},
            {"窗口":"Shared","标题":"Shared native underlay","行":[{"文本":"Single shared native object","标识":"SharedCaption"},
             {"点位":"LocalProbe","控件":"指示灯","标识":"SharedProbe"}],"按钮":[],"控件调整":{
                "标题":{"矩形":[75,840,1300,900]},"SharedCaption":{"矩形":[90,770,1300,810]},
                "SharedProbe.标签":{"矩形":[1400,850,1730,908]},"SharedProbe":{"矩形":[1750,850,1810,910]}}}]}


def build(factory,sample,dest):
    root=Path(dest).resolve()
    if root.exists():raise ValueError("example needs a new output directory")
    shared.run(dict(mode="qualify",factory_path=factory,sample_path=sample))
    root.mkdir(parents=True)
    q=request();(root/"request.json").write_text(json.dumps(q,ensure_ascii=False,indent=2),"utf8")
    base=engine.build(dict(request=q,dest=root/"base",template_path=factory))
    common=dict(project=base["project"],factory_path=factory,sample_path=sample)
    inventory=shared.run(dict(common,mode="inspect"));macro=inventory["macros"][0]
    operations=dict(
        underlays=[dict(window=n,before=0,after="Shared") for n in ("Main","Settings")],
        startup=[dict(macro="BootInit",body_sha256=macro["bodySha256"],before="manual",after="startup_once")])
    result=shared.run(dict(common,mode="apply",source_sha256=inventory["sourceSha256"],dest=root/"bound",**operations))
    return handoff(root,result,operations)


def handoff(root,result,operations):
    root=Path(root)
    report=dict(project=result["project"],sourceSha256=result["sourceSha256"],index=str(Path(result["project"]).with_name("layout-index.json")),
        request=str(root/"request.json"),postBuildRequest=operations,appliedChanges=result["changes"],
        windows=result["windows"],macros=result["macros"],
        acceptance=["Compile this exact bound source, not the pre-postprocessed base.",
            "Check Main W10 and Settings W11 reference Shared W12; verify the same shared objects render on both pages without copying.",
            "On a clean simulator boot read Local HMI LW100 and check the BootInit effect 42; separately prove no periodic re-execution.",
            "The manual Run Init button remains. Do not confuse it with a startup trigger or claim global once-only execution.",
            "Base background fill/objects may obscure underlay objects: visually verify; no unqualified fill/transparency flags were patched."],
        expectedLocalMacroEffect=dict(device="Local HMI",area="LW",address=100,value=42,executed=False),
        compileVerified=False,coldStartupVerified=False,visibleSharedBackgroundVerified=False,guiStarted=False)
    (root/"shared-handoff.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),"utf8")
    return report


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--factory",required=True);p.add_argument("--sample",required=True);p.add_argument("--dest",required=True)
    a=p.parse_args();r=build(a.factory,a.sample,a.dest)
    print(json.dumps(r,ensure_ascii=False,indent=2))
