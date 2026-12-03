# MCP 工具参考
<!-- Source: pcyamzguy12138/weintek-hmi-mcp -->

公共版 1.12.1，共 60 个可发现工具。由实际 stdio 服务生成。

日常优先使用 `hmi_engineering_pipeline`，以下为完整列表。

| 工具 | 用途 |
|---|---|
| `hmi_append_native_tags` | 在可重建的工程副本追加本机 LB/LW 或已声明标准 Modbus TCP 的 0x/1x/3x/4x 别名；可直接引用需求点位，原生记录逐行回读。 |
| `hmi_assemble_project` | 由一个需求对象或 JSON 文件生成本机可编辑工程；不会覆盖目录或连接设备。 |
| `hmi_audit_engineering_files` | 只读预检：目录、CMTP/EMTP 原始头部或字节差、目录文本、CSV/XLS/XLSX、SQLite 完整性与样例。dest 为新 JSON 文件。 |
| `hmi_audit_layout` | 检查实际 CMTP 的控件越界、交叠、跳页目标与核对版坐标。 |
| `hmi_audit_visual_evidence` | 检查本机安装、生成 PNG 像素差分与拼图，或从 CXOB 导出已识别 HA04 文字记录。无需启动 GUI。 |
| `hmi_build_reviewed` | 按已确认的核对版本生成原生工程；需求变化时拒绝使用旧确认。 |
| `hmi_cold_acceptance` | 仅本机离线工程的冷启动、重启与配方或历史文件取证；声明采证项，不推断设备行为。 |
| `hmi_compare_projects` | 按窗口和功能名比较两份公共工程的成品值及项目配置。 |
| `hmi_compare_screenshots` | 比较两个 PNG 的尺寸、指纹和差异比例；不启动仿真。 |
| `hmi_compile_and_preview` | 先编译独立副本，成功后才用同一运行包做官方离线仿真截图。 |
| `hmi_compile_project` | 在本机官方编辑器内编译独立副本，返回源文件与运行包指纹及警告。 |
| `hmi_container_audit` | 检查普通、未受保护的已识别工程容器、差异及语料；按明确字段和旧值保护修改新副本。 |
| `hmi_delivery_bundle` | export 生成含需求/成品/可选同包离线截图与竣工表的交付包；verify 按另行持有的指纹验证。 |
| `hmi_design_audit` | 导出带记录偏移的对象位置、字体及不改图的修复建议；或检查宏语法子集、直接/未解析读写及绑定。 |
| `hmi_edit_page_objects` | 从同源需求克隆、删除文字、增加导航/宏按钮或改布局样式。发布前比较其他对象；不指定 dest 仅给出核对方案。 |
| `hmi_editor_operations` | 在独立工程副本检查窗口、属性、历史配置，或修改属性、颜色和文字对象。 |
| `hmi_engineering_data` | 读取原生地址标签、生成六列导入 CSV、核对 PLC 符号、更新配方 SQLite 副本或比较两份导出。 |
| `hmi_engineering_pipeline` | 统一入口：assess 按母版、设备和输入行解释能力；prepare 按工段生成目录和核对稿；merge-changes 选取局改生成可重建需求；deliver 交付确认版。支持 guide 与 inspect-pack。 |
| `hmi_engineering_review` | 按源对象演算只读数显或核对停机参数的 HMI 引用、PLC 静态源码和许可契约；按真实工作表行号查询核对表。 |
| `hmi_export_as_built` | 从成品生成竣工资料；可附需求行追溯、配对运行包和分类 Excel。 |
| `hmi_export_engineer_form` | 导出工程分类表。feature_tables=true 生成十三表 JSON；同时给 word_state_tables=true，另列多态控件、状态和图资源。仅 excel=true 写 XLSX。 |
| `hmi_export_lineage` | 比较原生配置与独立导出，区分文件内容、动作记录和厂商来源；也可按旧周期更新采样副本。 |
| `hmi_export_project_records` | 导出已组装工程的宏正文、控件文字、点位引用和配置为文本与 JSON。 |
| `hmi_feature_revisions` | 从同源需求给受管工程新增报警、手动宏、配方应用或修改采样周期，并生成独立导入表。 |
| `hmi_field_exports` | 逐格对照需求、原生配方和 SQLite 文件；在新数据库保存后重读，比较独立配置导出并区分来源。 |
| `hmi_find_address_uses` | 按实际设备、寄存区和地址查找控件、报警、采样与宏直接读写行。 |
| `hmi_import_engineer_form` | 从 directory 分类 CSV、workbook 可填 XLSX 或 engineering_table_path 工程表 JSON 重建统一需求，三选一。 |
| `hmi_inspect_installation` | 检查本机官方编辑器、仿真器、模板和 Python 依赖，不启动软件。 |
| `hmi_inspect_project` | 读回 CMTP。单个问题用 intent=binding/detail 加 window 和 selector（控件名或 group/row/role），页面结构用 intent=layout；完整清单仍用 section。 |
| `hmi_inspect_runtime` | 从实际 CXOB 读回控件和配置，可与核对版布局逐项比较。 |
| `hmi_machine_checks` | 在同一 CMTP/CXOB 上按页名和功能名验收；word-lamp 指定 control 和 driver_control 验证 0/1/2/0 原生字灯显示。也支持换页、开关和数值，既有同包回执可续跑。 |
| `hmi_macro_lab` | 逐个比对 CMTP/CXOB 宏源码；可在显式的整数/布尔内存用例中演算多宏顺序读写和配方。 |
| `hmi_merge_reviewed_modules` | 按语义合并同母版已核对模块，检查定义冲突和地址重叠，返回新的整机核对版。 |
| `hmi_merge_source_modules` | 认证多个受管源工程，按页、点位、宏的来源生成合并方案，构建新 CMTP 并读回映射。 |
| `hmi_move_control` | 在新副本内按窗口和语义标识局部移动/缩放一个控件。 |
| `hmi_native_art_objects` | 在位开关或只读灯绑定已有图组或 FLBX；可显式选两态，多层素材可合成为每态一张 PNG。 |
| `hmi_native_record_profile` | 检查已识别的文字、跳页、12 色调色板记录；按命中数/源 SHA/旧记录指纹改独立副本；也可提取内嵌图片。 |
| `hmi_native_shared` | 在合格公共工程副本绑定窗口底层或开机一次宏；需官方底板和匹配示例，未支持模板可导出手工配置步骤。 |
| `hmi_offline_art_pair` | 在同一离线进程中比对两个开关的关、开、关实际像素及邻区。 |
| `hmi_offline_interaction` | 在独立官方离线运行包测试切换、换页、数值或采样；按本次回执判定。 |
| `hmi_offline_simulation` | 启动独立的官方离线仿真，捕获窗口；可比较两张现有图片，不连接设备。 |
| `hmi_pair_evidence` | 从同一编译对定位控件、发布基线、回放已执行的真实换页证据，或汇总同源编辑器窗口布局报告。 |
| `hmi_parameter_groups` | 由参数组或分区行列生成可组装需求；区分命令与反馈，核对跨页共点、格式、触摸框，按功能修改限值与样式。 |
| `hmi_patch_controls` | 生成局改副本和改前后 HTML。changes 按名称指定属性；或用 group_edit 按窗口、组、角色和明确行号改样式。需匹配源指纹。 |
| `hmi_prepare_native_art` | 从统一需求、四表或十三表封存已有图组或外部 FLBX 两态；自动计算图库指纹，也可提交预期指纹。 |
| `hmi_prepare_review` | 生成同像素 HTML 预览和核对指纹；仅 excel=true 时导出核对表。 |
| `hmi_preview_artwork` | 按窗口、控件和原始像素把图库各态放入核对版 HTML；不改动正式 CMTP。 |
| `hmi_project_assembly_catalog` | 列出本机安装的模板、可用原生对象和底板版本。 |
| `hmi_project_files` | 只读检查指定工程文件：目录、二进制差异、CMTP 字符串、CXOB 文字、CSV 或导出的 SQLite。 |
| `hmi_project_survey` | 结构与语料逐字节重建、载荷差、CXOB 解包，或目录联合盘点、文字与表分析。 |
| `hmi_query_graphics` | 按 FLBX 名称、像素、状态数查询并可导出确切 PNG；不代表绑定到原生工程。 |
| `hmi_read_alarm_history` | 分页查询导出的本地 EBPro event.db，不访问设备。 |
| `hmi_record_transaction` | 建原生记录模型，按源 SHA 与候选护栏修改已识别独立地址、结构化字符串、文字、调色板和跳页记录。 |
| `hmi_requirement_plan` | 列公开工程词汇、按每个真实输入点位给可选控件及需求阻断原因；不构建。 |
| `hmi_reviewed_jobs` | 预检或查找唯一编译对，核对原生属性回执，选择同源改版及定向离线验收。 |
| `hmi_revise_request` | 按专业合并变更单，包内给 owner、changes，每行给 path、before、value；输出新核对版本。 |
| `hmi_source_transaction` | 一次按源指纹和旧值修改具名宏正文、特定标题及多个受管对象，返回实际语义差；省略 dest 只试算。 |
| `hmi_verify_art_sources` | 核对清单、FLBX 标签、全部图态和原始 PNG 的内容与顺序。 |
| `hmi_verify_graphics` | 核验指定 SHA 的 FLBX；支持图态网格、跨库查找、运行包逐态覆盖、图态匹配和单图导出。 |
| `hmi_verify_runtime_art` | 从编译后窗口控件的图组索引读取有序图态，并对比指定点位和两张图的 SHA256。 |
