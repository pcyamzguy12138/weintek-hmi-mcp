# Source: pcyamzguy12138/weintek-hmi-mcp
"""Engineering outcomes, not compatibility with another vendor's project format."""
from collections import Counter

COMMIT="4408257301ad8711d55ac16a63ad7a190fbb7a44"
BASE="https://github.com/SuperWater925/mcgs-engineering-skill/blob/"+COMMIT+"/"
REFS={"entry":"run.ps1","factory":"references/offline-factories.md","resource":"references/state-resource-edits.md",
      "animation":"scripts/native/animation_edits.py","verification":"references/unified-validation.md","overview":"README.md"}
VENDOR="https://dl.weintek.com/public/EBPro/UserManual/eng/UserManual_separate_chapter/Chapter-13-Objects-UserManual-eng.pdf"
# Status refers to the stated public builder scope; it is not a field acceptance grade.
ROWS=[
("create","从需求生成工程","已有","engineering_pipeline","factory","EBPro 已适配母版；不能把 MCGS 文件转换成 CMTP。"),
("points","新增变量、地址别名","限定","append_native_tags,engineering_data","factory","可从需求点位写入本机 LB/LW、已声明标准 Modbus TCP 的 0x/1x/3x/4x 原生别名，或按设备地址直接定义；不等于任意驱动的 PLC 符号导入。"),
("pages","模板新页、克隆及跨页引用","限定","parameter_groups,merge_reviewed_modules","factory","能生成多页和导航；不保证克隆任意厂商窗口、未知对象和事件。"),
("controls","批量生成数显、数值输入、位开关、文字","已有","engineering_pipeline,export_engineer_form,assemble_project,parameter_groups","factory","可直接按工程点表、页面控件表、导航表建立可编辑原生控件；从同一工程和编译包核对点位、读写属性与目标页。"),
("primitives","原生线段和矩形自由绘制","已有","engineering_pipeline,export_engineer_form,patch_controls,inspect_runtime","factory","clean-lab 可从页面图元表创建任意方向的静态实线、矩形、实心底板或空心框，可按名称局改。底层允许与操作控件重叠；不涵盖前景图元、箭头、虚线或动态绘图。"),
("strings","字符输入和字符显示","限定","engineering_pipeline,export_engineer_form,inspect_runtime","factory","从 STRING 点位新建 clean-lab 的本机 LW 字符输入和只读显示，1~32 字、UTF-8、首个空字符终止；六页工程离线实测 12 字中文批号。未开放外部 PLC 字符区及其他编码。"),
("shared","布局、模块与共用底层","限定","native_shared,prepare_review","factory","已核实底板的 Bottom 引用；不能推断所有图层或厂商插件对象。"),
("style","已有控件样式和精确像素排版","限定","patch_controls,native_record_profile","factory","按语义或记录改已识别属性；不承诺改任意嵌套对象的全部属性。"),
("numeric","数值精度、限值、读写分离","已有","parameter_groups,engineering_review","factory","提供真实数显/输入配置；数值模型核对与仿真写值分别记录。"),
("macros","策略或宏的源码维护","限定","source_transaction,macro_lab","entry","可按具名宏修改、检查可支持的表达式；不互译两家脚本语言。"),
("recipe","配方结构及逐格修改","限定","engineering_pipeline,export_engineer_form,feature_revisions,field_exports","entry","支持按分类行定义 UINT16 字段、记录初值、应用映射和 PLC 序号回执，生成同一 CMTP；提供导出逐格比对，不等于现场下发。"),
("history","历史采样、报警及浏览","限定","feature_revisions,inspect_runtime,cold_acceptance","overview","有采样、趋势及事件列表；非所有历史浏览组件、通道或查询模式。"),
("bit-art","两态控件图片和绑定","已有","prepare_native_art,verify_runtime_art","resource","可绑定两态位灯、本机 LB 或标准 Modbus 0x 置位/复位/切换/点动；从运行包核对同址读写、设备、站号和图序。离线点击仅验本机 LB。"),
("word-states","字值驱动的三态以上按钮/指示器","限定","engineering_pipeline,inspect_runtime,machine_checks,export_engineer_form,import_engineer_form","resource","可从需求新建 clean-lab 本机 LW 的三态只读字灯（UINT16、0/1/2、各态文案），按控件名离线核对同址输入和实际画面。任意值映射、附图或分态填色、PLC 字灯、原生多态写按钮尚未开放。可核对已有工程的已识别原厂属性及多语言文案。"),
("library","已有图库对象的原位维护","限定","verify_art_sources,native_art_objects","resource","可选图、生成新组、显式映射图态；不等于任意已有矢量子元件可改。"),
("animations","原生可见、闪烁、移动动画编排","限定","engineering_pipeline,inspect_runtime","animation","可声明本机 LB 条件，使 clean-lab 切换按钮在条件不满足时隐藏或保持可见但不动作。不是任意对象或动画列表；闪烁、位移、排序尚未开放。"),
("events","窗口开关、周期及按钮按下/松开事件","限定","native_shared,feature_revisions","factory","可定义开机一次和具名按钮动作；未提供完整窗口事件和双阶段脚本。"),
("compare","工程清单、前后差异与未改项","已有","project_survey,compare_projects,delivery_bundle","entry","支持的源对象、文件及编译对分别比较；未知结构不作语义断言。"),
("batch","多项变更一次提交和读回","限定","record_transaction,reviewed_jobs","entry","有带指纹的原子事务和改版计划；不能把所有类型任意混合为一次原厂提交。"),
("preview","核对稿、像素预览与文字检查","已有","prepare_review,design_audit","factory","同坐标预览和排版审查；预览不是触摸屏截图。"),
("editor-copy","编辑器保存、检查、重开","限定","editor_operations,reviewed_jobs","verification","支持独立进程内受管工程的明确操作，不等于所有控件都已原厂复测。"),
("editor-live","直接操作任意已经打开的工程","缺口","","overview","已有新副本内的 TX/FK 插入；不具备对任意现有 EB 会话的通用实时编辑。"),
("acceptance","把文件、官方检查和模拟结果分开","已有","engineering_pipeline,pair_evidence,machine_checks","verification","每次运行都记录层级；未跑或未通过的行为不会被编译成功覆盖。"),
("deployment","跨机安装、依赖检查和版本兼容","限定","inspect_installation,project_assembly_catalog","overview","有干净包及依赖清单；仍需匹配的 EBPro 底板，不附带厂家安装程序。"),
("vendor-repair","MCGS 特定旧输入框的归档修复","不适用","","entry","非 EB 格式缺陷；不能把不是同一问题的平台修复列为待照搬功能。")]


def compare(needed=None):
    ids={r[0] for r in ROWS}
    if needed is not None and (not isinstance(needed,list) or not needed or
        any(type(k)!=str or k not in ids for k in needed) or len(needed)!=len(set(needed))):
        raise ValueError("features 须为不重复的已登记能力 ID；省略时列出全部")
    items=[dict(id=i,capability=label,status=s,tools=["hmi_"+t for t in tools.split(",") if t],
                scope=note,source=BASE+REFS[ref]) for i,label,s,tools,ref,note in ROWS if needed is None or i in needed]
    return dict(schema="weintek-business-parity/1",upstreamCommit=COMMIT,items=items,
                summary=dict(Counter(r["status"] for r in items)),nativeObjectsManual=VENDOR,
                upstreamExecuted=False,fieldTested=False)
