# AI 工程设计指南
<!-- Source: pcyamzguy12138/weintek-hmi-mcp -->

这份指南给操作本地 Weintek HMI MCP 的助手。先判断工程师是在**新建、改已有工程、还是核对交付**；不要每次枚举全部工具。用 `hmi_engineering_pipeline` 的 `mode=guide` 配合 `route=new|change|check` 获取对应路线。

## 新建：先理解用途，再绑定点位

高密度 I/O 监视使用 `examples/packs/heating-console`。按页面控件行号先反馈、后输出；两列只用指示灯或数显。用 `inspect-pack` 读取页型、角色顺序和容量，`prepare` 同时传工作簿和工程包。

1. 确认机型/分辨率、页面用途、导航和点表来源。用户选了工程包才读取它：`mode=inspect-pack, pack_path=...`。这一操作只解释本地 JSON，不导入代码、不打开 EBPro。普通工程沿用原入口，无需工程包。
2. 读取工程包列出的角色，把每个角色映射到需求的真实点名。温区的设定和独立反馈是两个值；传动的命令和反馈是两种信号；状态矩阵不可写。点名约定可以展开编号，设备、寄存区、地址、数据类型、权限、可写数字限值和命令动作不能由助手猜测。
3. 例如“八区温控加传动巡检”：为参数页选择温度页型、编号 1～8，为巡检页选择执行器和工程师指定的动作；运行 `prepare`。若返回 `missing-bindings`，只按 `window / role / point / reason` 询问缺项，不要把命令或设定值当反馈，不要用演示 LW/LB 顶替现场数据。配方字段及应用对象、报警条件或宏触发也须由需求确定，不因模板名称自动增加。
4. 需要人工核对时用 `excel=true`；普通自测无需写 Excel。工程师确认该版本后，用返回的 `reviewDir` 和 `reviewSha256` 调用 `deliver`。核对目录封存的是展开后的完整需求；交付时不要重读或重传公司工程包。

## 改版与检查

先用 `assess` 判断所选母版、驱动和控件；区分“需补输入”和“需手工配置”，报告 Excel 原行或 JSON 路径。按工段导航只需填页面的 `工段`。局改后用 `merge-changes` 读取 `change-set.json`，可用 `select` 仅合并部分控件；默认不导出 Excel。参数和重建约定见[工程师流程](docs/engineer-workflow.md)。

- 改包的样式或共享页型会影响每个使用它的页面。若只改一个工程，优先改设备需求；若只改一个控件，按窗口和语义名称定位。保留改前输入，用新目录生成提案并比较，不覆盖原件。
- 整项方案已确认时，连续执行范围内的预览、生成、读回。变更工程范围或命令含义才重新确认。按需复用编译凭证，不为样式微调默认重新跑整场离线测试。
- 会话工具声明的 `_meta["weintek-hmi/effects"]` 描述可能输出、底板和官方 GUI 使用；多模式工具结合当前模式看。标注用于选择工具，不是授权。HTML 布局核对、原生 CMTP 读回、官方编译、官方离线行为、现场运行是不同证据。不要执行现场操作。

## 少发工具说明

### 按问题读，按角色改

对公共组装器生成的 CMTP 和匹配索引，已知页面和角色就不必先取全部控件。以下是实际工具参数；路径按调用者环境填写。

```json
{"project":"heating/Demo.cmtp","window":"温度参数","intent":"binding","selector":{"group":"温度参数","row":8,"role":"feedback"}}
```

传给 `hmi_inspect_project`，加热台样例返回只读 `Local HMI / LW408 / UINT16`，以及源文件指纹。仅需页面结构时用 `intent=layout`，不传 selector。需要矩形、字体等完整属性时用 `intent=detail`；单控件也可用 `selector={"control":"标题"}`。未命中、不唯一和无绑定是不同结果。

```json
{"project":"heating/Demo.cmtp","expected_sha256":"上次查询的 sourceSha256","dest":"heating-right-01","group_edit":{"window":"温度参数","group":"温度参数","role":"feedback","rows":[1,2,3,4,5,6,7,8],"style":{"文字对齐":"右对齐"}}}
```

传给 `hmi_patch_controls`。同次调用只选 `group_edit` 或逐项的 `changes`；缺行或角色不唯一时不生成半份工程。输出副本、可独立打开的 `compare.html` 和逐控件 `change.json`。HTML 用示意值呈现源工程属性，不是官方截图。该原生右对齐已标定的范围是 Arial 18、五位 UINT16、无小数的只读数显；其他格式明确拒绝。局改不会回写 Excel 或工程包。

默认 `WEINTEK_HMI_ROUTE=full`，保留全部 60 个工具。在向模型反复发送全量 schema 的客户端，可在对应 stdio 服务的环境变量中选择 `new`、`change` 或 `check` 并重启该服务；每种仅列出该路线的常用入口。需要专家工具时回到 full。此选项缩短工具列表，不是权限隔离，也不保证任何客户端的 token 或调用次数按相同比例下降。
