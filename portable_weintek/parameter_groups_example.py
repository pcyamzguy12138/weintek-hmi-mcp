# Source: pcyamzguy12138/weintek-hmi-mcp
"""Self-contained synthetic example; python -m portable_weintek.parameter_groups_example --dest NEW_FOLDER [--build --template-path PATH]."""
import argparse
import json

if __package__:
    from . import parameter_groups as groups
else:
    import parameter_groups as groups


def spec():
    return {"schema":"weintek-parameter-groups/1","project":"Public Parameter Zones","template":"clean-lab",
        "points":[
            {"名称":"TemperatureSet","设备":"Local HMI","寄存区":"LW","地址":"0100","类型":"FLOAT32","权限":"读写","下限":0,"上限":300,"小数位":1},
            {"名称":"TemperatureFeedback","设备":"Local HMI","寄存区":"LW","地址":"0102","类型":"FLOAT32","权限":"只读","小数位":1},
            {"名称":"EnableCommand","设备":"Local HMI","寄存区":"LB","地址":"0200","类型":"BOOL","权限":"读写"},
            {"名称":"RunningFeedback","设备":"Local HMI","寄存区":"LB","地址":"0201","类型":"BOOL","权限":"只读"}],
        "groups":[{"id":"zone1","title":"Zone 1","rows":[
            {"id":"temperature","origin":{"id":"synthetic/zone1/temperature","customerData":False},"columns":[
                {"id":"set","point":"TemperatureSet","role":"setpoint","label":"Temperature target","range":[0,300],"type":"FLOAT32","span":2},
                {"id":"feedback","point":"TemperatureFeedback","role":"feedback","label":"Measured temperature"}]},
            {"id":"operation","columns":[
                {"id":"enable","point":"EnableCommand","role":"enable","kind":"切换","label":"Enable command"},
                {"id":"running","point":"RunningFeedback","role":"status","label":"Running feedback"}]}]}],
        "pages":[{"id":"Overview","title":"Overview","groups":["zone1"]},{"id":"Zone1","title":"Zone 1 parameters","groups":["zone1"]}],
        "styles":[{"select":{"role":"feedback"},"style":{"文字色":"#007050","字号":20},"expected_matches":2}]}


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--dest",required=True);p.add_argument("--build",action="store_true");p.add_argument("--template-path")
    a=p.parse_args();r=groups.run(dict(mode="generate",spec=spec(),dest=a.dest,build=a.build,template_path=a.template_path))
    print(json.dumps(dict(dest=r["dest"],requestSha256=r["audit"]["requestSha256"],canBuild=r["audit"]["canBuild"],
                         project=r.get("build",{}).get("project"),controls=r["audit"]["controls"]),ensure_ascii=False,indent=2))
