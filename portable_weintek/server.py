# Source: pcyamzguy12138/weintek-hmi-mcp
"""Local stdio MCP and CLI for the distributable builder."""
import argparse
import importlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

if __package__:
    from . import assembly,engine,review,revision,history
else:
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    import assembly,engine,review,revision,history

TOOLS=[
    {"name":"hmi_project_assembly_catalog","description":"列出本机安装的模板、可用原生对象和底板版本。",
     "inputSchema":{"type":"object","additionalProperties":False,"properties":{}}},
    {"name":"hmi_assemble_project","description":"由一个需求对象或 JSON 文件生成本机可编辑工程；不会覆盖目录或连接设备。",
     "inputSchema":{"type":"object","additionalProperties":False,"required":["dest"],
                    "properties":{"request":{"type":"object"},"request_path":{"type":"string"},"dest":{"type":"string"},
                                  "template_path":{"type":"string","description":"匹配的官方 CMTP 底板文件，可选"}}}}
]

def tool(name,description,required,properties):
    return dict(name=name,description=description,inputSchema=dict(type="object",additionalProperties=False,required=required,properties=properties))

STR={"type":"string"};INT={"type":"integer"};BOOL={"type":"boolean"}


def form_export(args):
    engine.keys(args,("dest",),("request","request_path","excel","word_state_tables","engineering_tables","feature_tables"))
    if type(args.get("excel",False))!=bool:raise ValueError("excel 必须为布尔值")
    flat=args.get("engineering_tables",False)
    if type(flat)!=bool:raise ValueError("engineering_tables 需要布尔值")
    full=args.get("feature_tables",False)
    if type(full)!=bool:raise ValueError("feature_tables 需要布尔值")
    flat=flat or full
    words=args.get("word_state_tables",False)
    if type(words)!=bool:raise ValueError("word_state_tables 需要布尔值")
    if "request" in args and "request_path" in args:raise ValueError("需求对象和需求路径不能同时指定")
    if __package__:from . import intake
    else:import intake
    q=args["request"] if "request" in args else engine.load(args.get("request_path",engine.HOME/"machine-example.json"))
    if __package__:from . import engineering_tables
    else:import engineering_tables
    if isinstance(q,dict) and q.get("schema") in engineering_tables.FORMATS:
        words=words or q["schema"]==engineering_tables.FULL_WORD
        full=full or q["schema"] in (engineering_tables.FULL,engineering_tables.FULL_WORD)
        if "图库选用" in q:
            if __package__:from . import art_order
            else:import art_order
            q=art_order.resolve_input(q,Path(args["request_path"]).resolve().parent if "request_path" in args else None)
        else:q=engineering_tables.load(q)
        flat=True
    if words and not full and not args.get("excel"):raise ValueError("word_state_tables 需要 feature_tables=true 或 excel=true")
    out=Path(args["dest"]).resolve()
    if out.exists():raise ValueError("请使用新的表单目录")
    payload=json.dumps(q,ensure_ascii=False,allow_nan=False).replace("<","\\u003c").replace(">","\\u003e")
    out.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as tmp:
        folder=Path(tmp)/"form";intake.write_form(q,folder)
        (folder/"工程师填表.html").write_text((engine.HOME/"engineer-form.html").read_text("utf8").replace("/*__FORM__*/",payload),encoding="utf8")
        if flat:
            (folder/"工程师输入.json").write_text(json.dumps(engineering_tables.export(q,feature_tables=full,word_state_tables=full and words),ensure_ascii=False,indent=2),"utf8")
        if args.get("excel"):
            if __package__:from . import xlsx_input
            else:import xlsx_input
            xlsx_input.write(q,folder/"工程师填写.xlsx",word_state_tables=words,engineering_tables=flat,feature_tables=full)
        folder.rename(out)
    return dict(formDir=str(out),formHtml=str(out/"工程师填表.html"),excel=str(out/"工程师填写.xlsx") if args.get("excel") else None,
                **({"engineeringTablePath":str(out/"工程师输入.json")} if flat else {}))


def form_import(args):
    engine.keys(args,(),("directory","workbook","engineering_table_path","dest"))
    if sum(k in args for k in ("directory","workbook","engineering_table_path"))!=1:raise ValueError("分类 CSV、可填 XLSX、工程表 JSON 三选一")
    if __package__:from . import intake
    else:import intake
    if "workbook" in args:
        if __package__:from . import xlsx_input
        else:import xlsx_input
        q=xlsx_input.read(args["workbook"])
    elif "engineering_table_path" in args:
        if __package__:from . import engineering_tables
        else:import engineering_tables
        path=Path(args["engineering_table_path"]).resolve(strict=True);doc=engine.load(path)
        if isinstance(doc,dict) and doc.get("schema") in engineering_tables.FORMATS and "图库选用" in doc:
            if __package__:from . import art_order
            else:import art_order
            q=art_order.resolve_input(doc,path.parent)
        else:q=engineering_tables.load(doc)
    else:q=intake.read_form(args["directory"])
    p=engine.profiles().get(q.get("母版"))
    if not p:raise ValueError("未知母版")
    engine.plan(q,p,review_only=True)
    if "dest" not in args:return q
    path=Path(args["dest"]).resolve();path.parent.mkdir(parents=True,exist_ok=True)
    with path.open("x",encoding="utf8") as f:json.dump(q,f,ensure_ascii=False,indent=2)
    return dict(requestPath=str(path))


TOOLS.extend([
    tool("hmi_export_engineer_form","导出工程分类表。feature_tables=true 生成十三表 JSON；同时给 word_state_tables=true，另列多态控件、状态和图资源。仅 excel=true 写 XLSX。",["dest"],dict(dest=STR,request={"type":"object"},request_path=STR,excel=BOOL,word_state_tables=BOOL,engineering_tables=BOOL,feature_tables=BOOL)),
    tool("hmi_import_engineer_form","从 directory 分类 CSV、workbook 可填 XLSX 或 engineering_table_path 工程表 JSON 重建统一需求，三选一。",[],dict(directory=STR,workbook=STR,engineering_table_path=STR,dest=STR)),
    tool("hmi_prepare_review","生成同像素 HTML 预览和核对指纹；仅 excel=true 时导出核对表。",["dest"],
         dict(dest=STR,request={"type":"object"},request_path=STR,excel=BOOL)),
    tool("hmi_build_reviewed","按已确认的核对版本生成原生工程；需求变化时拒绝使用旧确认。",["review_dir","confirmed_sha256","dest"],
         dict(review_dir=STR,confirmed_sha256=STR,dest=STR,template_path=STR)),
    tool("hmi_move_control","在新副本内按窗口和语义标识局部移动/缩放一个控件。",["project","index","window","control","rect","dest"],
         dict(project=STR,index=STR,window=STR,control=STR,rect={"type":"array","items":INT,"minItems":4,"maxItems":4},dest=STR)),
    tool("hmi_read_alarm_history","分页查询导出的本地 EBPro event.db，不访问设备。",["path"],
         dict(path=STR,limit=INT,offset=INT,text=STR,active_only=BOOL))
])
HANDLERS={"hmi_export_engineer_form":form_export,"hmi_import_engineer_form":form_import,
          "hmi_prepare_review":review.export,"hmi_build_reviewed":review.build,"hmi_move_control":revision.move,"hmi_read_alarm_history":history.read}

def register(tool_id,module,fn,description,required,**properties):
    TOOLS.append(tool(tool_id,description,required,properties))
    def call(args):
        mod=importlib.import_module(("."+module) if __package__ else module,package=__package__)
        return getattr(mod,fn)(args)
    HANDLERS[tool_id]=call

OBJS={"type":"array","items":{"type":"object"},"minItems":1}
FILES={"type":"array","items":STR,"minItems":2,"maxItems":2}
register("hmi_compile_project","vendor","compile_project","在本机官方编辑器内编译独立副本，返回源文件与运行包指纹及警告。",["project","dest"],project=STR,dest=STR,executable_path=STR)
register("hmi_offline_simulation","vendor","offline","启动独立的官方离线仿真，捕获窗口；可比较两张现有图片，不连接设备。",["runtime","dest"],runtime=STR,dest=STR,executable_path=STR,compare_images=FILES)
CONTROL_SELECTOR={"oneOf":[dict(type="object",properties={"control":STR},required=["control"],additionalProperties=False),
    dict(type="object",properties=dict(group=STR,row={"type":"integer","minimum":1},role=STR),required=["group","row","role"],additionalProperties=False)]}
GROUP_STYLE=dict(type="object",properties=dict(window=STR,group=STR,role=STR,rows=dict(type="array",uniqueItems=True,minItems=1,maxItems=128,
    items={"type":"integer","minimum":1}),style={"type":"object"}),required=["window","group","role","rows","style"],additionalProperties=False)
register("hmi_inspect_project","project_ops","inspect","读回 CMTP。单个问题用 intent=binding/detail 加 window 和 selector（控件名或 group/row/role），页面结构用 intent=layout；完整清单仍用 section。",["project"],project=STR,index=STR,section=STR,window=STR,query=STR,limit=INT,offset=INT,intent={"enum":["binding","layout","detail"]},selector=CONTROL_SELECTOR)
register("hmi_inspect_runtime","runtime","inspect","从实际 CXOB 读回控件和配置，可与核对版布局逐项比较。",["runtime"],runtime=STR,layout=STR,query=STR,limit=INT,offset=INT)
register("hmi_audit_layout","project_ops","layout_check","检查实际 CMTP 的控件越界、交叠、跳页目标与核对版坐标。",["project"],project=STR,index=STR,layout=STR)
register("hmi_compare_projects","project_ops","compare","按窗口和功能名比较两份公共工程的成品值及项目配置。",["before","after"],before=STR,after=STR,before_index=STR,after_index=STR,query=STR,limit=INT,offset=INT)
register("hmi_patch_controls","edits","modify","生成局改副本和改前后 HTML。changes 按名称指定属性；或用 group_edit 按窗口、组、角色和明确行号改样式。需匹配源指纹。",["project","expected_sha256","dest"],project=STR,expected_sha256=STR,changes=OBJS,group_edit=GROUP_STYLE,dest=STR,index=STR)
next(t for t in TOOLS if t["name"]=="hmi_patch_controls")["inputSchema"]["oneOf"]=[{"required":["changes"]},{"required":["group_edit"]}]
register("hmi_revise_request","request_changes","apply","按专业合并变更单，包内给 owner、changes，每行给 path、before、value；输出新核对版本。",["request_path","packages","dest"],request_path=STR,packages=OBJS,dest=STR,expected_request_sha256=STR)
register("hmi_export_as_built","handoff","report","从成品生成竣工资料；可附需求行追溯、配对运行包和分类 Excel。",["project","dest"],project=STR,dest=STR,index=STR,request_path=STR,template_path=STR,runtime=STR,compile_receipt=STR,excel=BOOL,layout=STR)
register("hmi_delivery_bundle","handoff","bundle","export 生成含需求/成品/可选同包离线截图与竣工表的交付包；verify 按另行持有的指纹验证。",["mode","archive"],mode={"enum":["export","verify"]},archive=STR,project=STR,index=STR,request_path=STR,template_path=STR,runtime=STR,compile_receipt=STR,report=STR,expected_sha256=STR,excel=BOOL,offline_receipt=STR)
register("hmi_query_graphics","art_library","query","按 FLBX 名称、像素、状态数查询并可导出确切 PNG；不代表绑定到原生工程。",["path"],path=STR,query=STR,width=INT,height=INT,states=INT,entry={"type":["string","integer"]},state=INT,limit=INT,offset=INT,runtime=STR,output_png=STR)
register("hmi_preview_artwork","art_preview","render","按窗口、控件和原始像素把图库各态放入核对版 HTML；不改动正式 CMTP。",["review_dir","assignments","dest"],review_dir=STR,assignments=OBJS,dest=STR)
register("hmi_project_files","project_files","read","只读检查指定工程文件：目录、二进制差异、CMTP 字符串、CXOB 文字、CSV 或导出的 SQLite。",["mode","path"],mode={"enum":["inventory","structure","diff","texts","runtime-text","csv","database"]},path=STR,other=STR,query=STR,table=STR,limit=INT,offset=INT)
register("hmi_inspect_installation","resources_ops","installation","检查本机官方编辑器、仿真器、模板和 Python 依赖，不启动软件。",[],editor=STR,viewer=STR)
register("hmi_compare_screenshots","resources_ops","compare_images","比较两个 PNG 的尺寸、指纹和差异比例；不启动仿真。",["images"],images=FILES)
register("hmi_compile_and_preview","resources_ops","compile_offline","先编译独立副本，成功后才用同一运行包做官方离线仿真截图。",["project","dest"],project=STR,dest=STR,editor=STR,viewer=STR)
register("hmi_export_project_records","resources_ops","export","导出已组装工程的宏正文、控件文字、点位引用和配置为文本与 JSON。",["project","dest"],project=STR,dest=STR,index=STR)
register("hmi_find_address_uses","resources_ops","references","按实际设备、寄存区和地址查找控件、报警、采样与宏直接读写行。",["project","device","area","address"],project=STR,device=STR,area=STR,address=INT,index=STR)
register("hmi_macro_lab","macro_lab","run","逐个比对 CMTP/CXOB 宏源码；可在显式的整数/布尔内存用例中演算多宏顺序读写和配方。",["project","runtime","compile_receipt"],mode={"enum":["sources","model"]},project=STR,runtime=STR,compile_receipt=STR,index=STR,macro=STR,dest=STR,cases=OBJS)
register("hmi_audit_engineering_files","file_audits","run","只读预检：目录、CMTP/EMTP 原始头部或字节差、目录文本、CSV/XLS/XLSX、SQLite 完整性与样例。dest 为新 JSON 文件。",["mode","path"],mode={"enum":["scan","binary","diff","tree","tables","db"]},path=STR,other=STR,dest=STR,limit=INT)
register("hmi_audit_visual_evidence","visual_audits","run","检查本机安装、生成 PNG 像素差分与拼图，或从 CXOB 导出已识别 HA04 文字记录。无需启动 GUI。",["mode"],mode={"enum":["installation","images","runtime-texts"]},executable_path=STR,dest=STR,first=STR,second=STR,montage=BOOL,runtime=STR,terms={"type":"array","items":STR},match=STR,member=STR,encoding=STR)
register("hmi_verify_graphics","art_checks","run","核验指定 SHA 的 FLBX；支持图态网格、跨库查找、运行包逐态覆盖、图态匹配和单图导出。",["mode"],mode={"enum":["grid","find","coverage","match","catalog"]},library_path=STR,expected_sha256=STR,entry={"type":["string","integer"]},rows=INT,columns=INT,order=STR,blank_state=INT,libraries=OBJS,runtime_path=STR,expected_runtime_sha256=STR,expected_library_sha256=STR,states={"type":"array","items":INT},query=STR,state_count=INT,image_width=INT,image_height=INT,embedded_only=BOOL,limit=INT,offset=INT,output_json=STR,state=INT,image_index=INT,output_png=STR)


register("hmi_prepare_native_art","art_order","freeze","从统一需求、四表或十三表封存已有图组或外部 FLBX 两态；自动计算图库指纹，也可提交预期指纹。",["request_path","assignments","dest"],request_path=STR,assignments=OBJS,dest=STR,template_path=STR)
register("hmi_edit_page_objects","page_changes","process","从同源需求克隆、删除文字、增加导航/宏按钮或改布局样式。发布前比较其他对象；不指定 dest 仅给出核对方案。",["project","request_path","expected_sha256","actions"],project=STR,index=STR,request_path=STR,expected_sha256=STR,actions=OBJS,dest=STR,template_path=STR)
register("hmi_source_transaction","source_transaction","run","一次按源指纹和旧值修改具名宏正文、特定标题及多个受管对象，返回实际语义差；省略 dest 只试算。",["project","expected_sha256","operations"],project=STR,index=STR,expected_sha256=STR,operations=OBJS,dest=STR)
register("hmi_project_survey","project_survey","run","结构与语料逐字节重建、载荷差、CXOB 解包，或目录联合盘点、文字与表分析。",["mode","path"],mode={"enum":["structure","corpus","payload_diff","unpack","analyze"]},path=STR,other=STR,limit=INT,dest=STR)
register("hmi_native_record_profile","record_profile","run","检查已识别的文字、跳页、12 色调色板记录；按命中数/源 SHA/旧记录指纹改独立副本；也可提取内嵌图片。",["mode","project"],mode={"enum":["inspect","patch","assets"]},project=STR,index=STR,kind={"enum":["text","navigation","palette"]},term=STR,offset=INT,limit=INT,guard={"type":"object"},value={},dest=STR,expected_sha256=STR)
register("hmi_engineering_review","engineering_review","run","按源对象演算只读数显或核对停机参数的 HMI 引用、PLC 静态源码和许可契约；按真实工作表行号查询核对表。",["mode"],mode={"enum":["display","stopped_parameter","workbook"]},project=STR,index=STR,window=STR,control=STR,samples=OBJS,scale={},bias={},contract={"type":"object"},plc_project=STR,path=STR,sheet=STR,contains=STR,equals={"type":"object"},limit=INT,offset=INT,expected_sha256=STR)
register("hmi_design_audit","design_audit","run","导出带记录偏移的对象位置、字体及不改图的修复建议；或检查宏语法子集、直接/未解析读写及绑定。",["mode","project"],mode={"enum":["layout","lint"]},project=STR,index=STR,layout=STR,dest=STR)
register("hmi_requirement_plan","requirement_plan","plan","列公开工程词汇、按每个真实输入点位给可选控件及需求阻断原因；不构建。",[],request={"type":"object"},request_path=STR,point=STR)
register("hmi_merge_reviewed_modules","requirement_plan","merge","按语义合并同母版已核对模块，检查定义冲突和地址重叠，返回新的整机核对版。",["modules","project_name","dest"],modules=OBJS,project_name=STR,dest=STR,links=OBJS)

register("hmi_native_art_objects","native_art","run","在位开关或只读灯绑定已有图组或 FLBX；可显式选两态，多层素材可合成为每态一张 PNG。",["mode","project","factory_path"],mode={"enum":["inventory","verify","bind_existing","import_flbx"]},project=STR,index=STR,factory_path=STR,dest=STR,source_sha256=STR,targets=OBJS,group=STR,library=STR,library_sha256=STR,entry={},name=STR,runtime=STR,runtime_sha256=STR,state_indices={"type":"array","minItems":2,"maxItems":2,"items":INT},layer_mode={"enum":["reject","composite"]})
register("hmi_verify_runtime_art","native_art_runtime","run","从编译后窗口控件的图组索引读取有序图态，并对比指定点位和两张图的 SHA256。",["runtime","runtime_sha256","targets"],runtime=STR,runtime_sha256=STR,targets=OBJS)
register("hmi_verify_art_sources","native_art_sources","run","核对清单、FLBX 标签、全部图态和原始 PNG 的内容与顺序。",["manifest","manifest_sha256"],manifest=STR,manifest_sha256=STR,output_json=STR)

def declared(name,module,description):
    mod=importlib.import_module(("."+module) if __package__ else module,package=__package__)
    TOOLS.append(dict(name=name,description=description,inputSchema={"type":"object",**mod.SCHEMA}))
    HANDLERS[name]=mod.run

declared("hmi_offline_interaction","interaction","在独立官方离线运行包测试切换、换页、数值或采样；按本次回执判定。")
declared("hmi_offline_art_pair","interaction_art","在同一离线进程中比对两个开关的关、开、关实际像素及邻区。")
declared("hmi_editor_operations","editor_ops","在独立工程副本检查窗口、属性、历史配置，或修改属性、颜色和文字对象。")
declared("hmi_engineering_data","data_ops","读取原生地址标签、生成六列导入 CSV、核对 PLC 符号、更新配方 SQLite 副本或比较两份导出。")
declared("hmi_field_exports","field_exports","逐格对照需求、原生配方和 SQLite 文件；在新数据库保存后重读，比较独立配置导出并区分来源。")
declared("hmi_parameter_groups","parameter_groups","由参数组或分区行列生成可组装需求；区分命令与反馈，核对跨页共点、格式、触摸框，按功能修改限值与样式。")
declared("hmi_feature_revisions","feature_revisions","从同源需求给受管工程新增报警、手动宏、配方应用或修改采样周期，并生成独立导入表。")
declared("hmi_record_transaction","record_transaction","建原生记录模型，按源 SHA 与候选护栏修改已识别独立地址、结构化字符串、文字、调色板和跳页记录。")
declared("hmi_reviewed_jobs","reviewed_jobs","预检或查找唯一编译对，核对原生属性回执，选择同源改版及定向离线验收。")
declared("hmi_cold_acceptance","cold_acceptance","仅本机离线工程的冷启动、重启与配方或历史文件取证；声明采证项，不推断设备行为。")
declared("hmi_native_shared","native_shared","在合格公共工程副本绑定窗口底层或开机一次宏；需官方底板和匹配示例，未支持模板可导出手工配置步骤。")
register("hmi_append_native_tags","tag_native","append","在可重建的工程副本追加本机 LB/LW 或已声明标准 Modbus TCP 的 0x/1x/3x/4x 别名；可直接引用需求点位，原生记录逐行回读。",["project","request_path","expected_sha256","tags","dest"],project=STR,request_path=STR,expected_sha256=STR,tags=OBJS,dest=STR,template_path=STR)

register("hmi_machine_checks","machine_checks","run","在同一 CMTP/CXOB 上按页名和功能名验收；word-lamp 指定 control 和 driver_control 验证 0/1/2/0 原生字灯显示。也支持换页、开关和数值，既有同包回执可续跑。",["mode","request_path","project","runtime","compile_receipt"],mode={"enum":["plan","run"]},request_path=STR,project=STR,runtime=STR,compile_receipt=STR,template_path=STR,jobs=OBJS,dest=STR,viewer=STR,prior=STR,prior_sha256=STR)

register("hmi_pair_evidence","pair_evidence","run","从同一编译对定位控件、发布基线、回放已执行的真实换页证据，或汇总同源编辑器窗口布局报告。",["mode","project"],mode={"enum":["publish","locate","transitions","window-layout"]},project=STR,runtime=STR,compile_receipt=STR,dest=STR,index=STR,window=STR,control=STR,receipts={"type":"array","items":STR},audits={"type":"array","items":STR},business_windows={"type":"array","items":INT},edge_margin_px=INT,overlap_ratio={"type":"number"})

declared("hmi_engineering_pipeline","engineering_flow","统一入口：assess 按母版、设备和输入行解释能力；prepare 按工段生成目录和核对稿；merge-changes 选取局改生成可重建需求；deliver 交付确认版。支持 guide 与 inspect-pack。")
declared("hmi_merge_source_modules","module_merge","认证多个受管源工程，按页、点位、宏的来源生成合并方案，构建新 CMTP 并读回映射。")
declared("hmi_container_audit","container_audit","检查普通、未受保护的已识别工程容器、差异及语料；按明确字段和旧值保护修改新副本。")
declared("hmi_export_lineage","export_lineage","比较原生配置与独立导出，区分文件内容、动作记录和厂商来源；也可按旧周期更新采样副本。")

if __package__:from . import engineering_routes
else:import engineering_routes
engineering_routes.annotate(TOOLS)

def message(req):
    key=req.get("id")
    if "id" not in req:
        return None
    out={"jsonrpc":"2.0","id":key}
    method=req.get("method")
    if method=="initialize":
        out["result"]={"protocolVersion":"2024-11-05","capabilities":{"tools":{}},
                       "instructions":"新建、修改或检查工程先用 hmi_engineering_pipeline(mode=guide, route=new/change/check)。工程包仅从显式路径加载，确认后生成副本。",
                       "serverInfo":{"name":"portable-weintek","version":"1.12.2"}}
    elif method=="ping":
        out["result"]={}
    elif method=="tools/list":
        out["result"]={"tools":engineering_routes.visible(TOOLS)}
    elif method=="tools/call":
        try:
            name=req["params"]["name"];args=engine.provenance.payload(req["params"].get("arguments",{}))
            if "request" in args:args={**args,"request":engine.provenance.payload(args["request"])}
            if name not in {t["name"] for t in engineering_routes.visible(TOOLS)}:raise ValueError("工具未注册到本会话："+str(name))
            if name=="hmi_assemble_project":
                result=assembly.Assembler().build(args)
            elif name in HANDLERS:
                result=HANDLERS[name](args)
            elif name=="hmi_project_assembly_catalog":
                engine.keys(args,())
                result=engine.catalog()
            else:
                raise ValueError("未知工具："+str(name))
            out["result"]={"content":[{"type":"text","text":json.dumps(result,ensure_ascii=False)}]}
        except Exception as exc:
            out["result"]={"isError":True,"content":[{"type":"text","text":str(exc)}]}
    else:
        out["error"]={"code":-32601,"message":"Method not found"}
    return out


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("mode",choices=("stdio","catalog","build","review","build-reviewed","form","import-form","call","tools"),default="stdio",nargs="?")
    parser.add_argument("--tool")
    parser.add_argument("--args-json",type=Path,help="JSON file containing named tool arguments")
    parser.add_argument("--request",type=Path)
    parser.add_argument("--form-dir",type=Path)
    parser.add_argument("--workbook",type=Path)
    parser.add_argument("--dest",type=Path)
    parser.add_argument("--factory",type=Path)
    parser.add_argument("--excel",action="store_true")
    parser.add_argument("--engineering-tables",action="store_true",help="form: add flat engineering JSON; with --excel also use named engineering sheets")
    parser.add_argument("--feature-tables",action="store_true",help="form: include engineering and equipment/recipe/macro/alarm/sampling tables")
    parser.add_argument("--word-state-tables",action="store_true",help="form: add word-control and state sheets to full engineering JSON or to requested XLSX")
    parser.add_argument("--review-dir",type=Path)
    parser.add_argument("--confirmed")
    args=parser.parse_args()
    for stream in (sys.stdin,sys.stdout):
        stream.reconfigure(encoding="utf-8")
    if args.mode=="stdio":
        for line in sys.stdin:
            if not line.strip():
                continue
            try:
                req=json.loads(line)
                if not isinstance(req,dict):
                    raise ValueError("expected JSON-RPC object")
                res=message(req)
            except (ValueError,TypeError,KeyError) as exc:
                res={"jsonrpc":"2.0","id":None,"error":{"code":-32700,"message":str(exc)}}
            if res is not None:
                print(json.dumps(res,ensure_ascii=False),flush=True)
    elif args.mode=="tools":
        print(json.dumps(engineering_routes.visible(TOOLS),ensure_ascii=False,indent=2))
    elif args.mode=="call":
        if not args.tool:parser.error("call requires --tool")
        r=message(dict(id=1,method="tools/call",params=dict(name=args.tool,arguments=engine.load(args.args_json) if args.args_json else {})))["result"]
        print(r["content"][0]["text"])
        if r.get("isError"):sys.exit(1)
    elif args.mode in ("form","import-form"):
        if args.mode=="form":
            if not args.dest:parser.error("form requires --dest")
            result=form_export(dict(dest=args.dest,request_path=args.request or engine.HOME/"machine-example.json",excel=args.excel,
                                    engineering_tables=args.engineering_tables,feature_tables=args.feature_tables,word_state_tables=args.word_state_tables))
        else:
            source={k:v for k,v in (("directory",args.form_dir),("workbook",args.workbook),("engineering_table_path",args.request)) if v}
            if len(source)!=1:parser.error("import-form requires exactly one of --form-dir, --workbook or --request (engineering tables)")
            result=form_import(dict(**source,**({"dest":args.dest} if args.dest else {})))
        print(json.dumps(result,ensure_ascii=False,indent=2))
    elif args.mode=="catalog":
        print(json.dumps(engine.catalog(),ensure_ascii=False,indent=2))
    elif args.mode in ("review","build-reviewed"):
        if not args.dest:parser.error("--dest is required")
        if args.mode=="review":result=review.export(dict(dest=args.dest,request_path=args.request or engine.HOME/"machine-example.json",excel=args.excel))
        else:
            if not args.review_dir or not args.confirmed:parser.error("--review-dir and --confirmed are required")
            result=review.build(dict(dest=args.dest,review_dir=args.review_dir,confirmed_sha256=args.confirmed,template_path=args.factory))
        print(json.dumps(result,ensure_ascii=False,indent=2))
    else:
        if not args.dest:
            parser.error("build requires --dest")
        print(json.dumps(assembly.Assembler().build(dict(request_path=args.request or engine.HOME/"example.json",dest=args.dest,template_path=args.factory)),
                         ensure_ascii=False,indent=2))


if __name__=="__main__":
    main()
