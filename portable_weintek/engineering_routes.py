# Source: pcyamzguy12138/weintek-hmi-mcp
"""Small task routes and conservative discovery hints; not an execution policy."""
import os
ROUTES={
    "new":("新建工程",["hmi_engineering_pipeline","hmi_project_assembly_catalog","hmi_export_engineer_form"],
        ["按页的用途收集点位角色，读取显式选定的公司工程包。","用 coverage 或 prepare 检查缺项；不要用设定或命令代替实际反馈。","prepare 输出预览和核对表，确认该版本后 deliver。"]),
    "change":("修改工程",["hmi_inspect_project","hmi_patch_controls","hmi_find_address_uses","hmi_revise_request","hmi_engineering_pipeline","hmi_compare_projects"],
        ["先按 intent 单查绑定或页面结构。","用 patch_controls 局改，打开 compare.html；用 merge-changes 选取需要保留的控件写回新需求。","需求变更后重新 prepare、确认，再交付副本。"]),
    "check":("核对交付",["hmi_audit_layout","hmi_inspect_runtime","hmi_export_as_built","hmi_machine_checks"],
        ["先核对布局、绑定和同源编译凭证。","仅在需要行为证据时运行针对性的官方离线用例。","分开报告源工程读回、官方编译、离线行为和未做的现场验收。"])}


def guide(route=None):
    if route is not None and route not in ROUTES:raise ValueError("route: new / change / check")
    return dict(routes={k:dict(name=v[0],tools=v[1],steps=v[2]) for k,v in ROUTES.items() if route is None or route==k},
                guide="llm.md",hardwareActions=False)


def visible(tools):
    profile=os.environ.get("WEINTEK_HMI_ROUTE","full")
    if profile=="full":return tools
    if profile not in ROUTES:raise ValueError("WEINTEK_HMI_ROUTE: full / new / change / check")
    names={"hmi_engineering_pipeline",*ROUTES[profile][1]}
    return [t for t in tools if t["name"] in names]


READ=set("project_assembly_catalog read_alarm_history inspect_project inspect_runtime compare_projects find_address_uses inspect_installation requirement_plan verify_runtime_art".split())
PROJECT=set("assemble_project build_reviewed move_control patch_controls edit_page_objects source_transaction native_record_profile native_art_objects feature_revisions record_transaction reviewed_jobs native_shared append_native_tags engineering_pipeline merge_source_modules container_audit export_lineage compile_project compile_and_preview editor_operations".split())
GUI=set("compile_project compile_and_preview offline_simulation offline_interaction offline_art_pair cold_acceptance editor_operations reviewed_jobs machine_checks engineering_pipeline".split())
FACTORY=set("assemble_project build_reviewed".split())
MODE_EFFECTS={
    "guide":"只读路线","inspect-pack":"只读工程包","capabilities":"只读能力","assess":"按实际母版和输入位置判定，指定 dest 才写报告",
    "merge-changes":"按选择重建并写新需求，需要匹配底板；不改源文件、不启动 EBPro",
    "coverage":"只读需求；指定 dest 才导出报告","prepare":"写核对副本和预览，不启动 EBPro",
    "deliver":"写工程副本，需要匹配底板；compile 启动 EBPro，执行离线用例另开仿真器",
    "read-state-table":"读取已编译状态表","read-word-settings":"通过官方编辑器读取源副本属性，可写凭证",
    "resolve-state-table":"读取源及编译对；无缓存时可能启动 EBPro","resolve-state-tables":"批量读取源及编译对；无缓存时可能启动 EBPro"}


def annotate(tools):
    for t in tools:
        name=t["name"].removeprefix("hmi_")
        t["annotations"]={"readOnlyHint":name in READ}
        meta=dict(output="只读" if name in READ else "可能生成工程副本或其他文件" if name in PROJECT else "按参数可能写派生文件",
                  vendorUI="按操作可能启动" if name in GUI else "不启动",
                  factory="需要匹配底板" if name in FACTORY else "视输入和模式而定",
                  routes=[r for r,v in ROUTES.items() if t["name"] in v[1]])
        if name=="engineering_pipeline":meta["modes"]=MODE_EFFECTS
        t["_meta"]={"weintek-hmi/effects":meta}
