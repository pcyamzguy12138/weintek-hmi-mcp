# 分发范围与资源来源
<!-- Source: pcyamzguy12138/weintek-hmi-mcp -->

## GitHub 仓库简介

**Description:** Local MCP server for Weintek EasyBuilder Pro. Turn Excel or JSON specs into editable HMI projects, preview screens, and trace controls back to PLC or HMI addresses.

**中文简介：** 面向威纶通 EasyBuilder Pro 的本地 MCP 服务。把 Excel 或 JSON 需求变成可编辑的触摸屏工程，预览页面，并从控件反查 PLC 或 HMI 地址。

**Topics:** `weintek` · `easybuilder-pro` · `hmi` · `mcp-server` · `model-context-protocol` · `industrial-automation` · `plc`

## 分发说明

- 公共服务版本：1.12.2。源码仍不含 CMTP、CXOB、原型 .bin 或厂商安装程序。[本次 Release](https://github.com/pcyamzguy12138/weintek-hmi-mcp/releases/tag/v1.12.2) 另附两份带来源标记的可编辑 CMTP；CXOB 仅本机编译验收。源码及两个样例 ZIP 共用一份散列清单。
- 六页示例为六区本机操作台，44 个 Local HMI 点位、六个页面，不含现场 PLC 配置。浏览器演示可独立打开；仓库中的编译回执描述的是原始样例，不证明用户后来修改的工程已编译。示例原编译为 0 错误、1 条字体警告。
- 四页加热台是独立的 [1.12.0 示例](../examples/packs/heating-console)：18 个本机点位，监视页两列只读。本版示例经官方编译为 0 错误、0 警告；在同一 CXOB 上验证命令开、关，以及监视页点击不写值。六页示例的字体警告不属于这一次编译。
- 报警列表、趋势图由用户[从本机示例准备](local-controls.md)。MCP 只读取并校验本机缓存的 `event-display.bin` 和 `trend-display.bin`；源码、安装包和 Git 历史均不随附这两项。
- [工程项目使用许可](../LICENSE.md)允许个人和企业做收费项目，也允许向客户交付生成的 HMI 工程并随设备销售。出售 MCP 本身（无论是否改名），或把它集成到收费软件，需要权利人事先书面同意。此许可也适用于 v1.12.2 中权利人有权授权的公开示例。
- 第三方依赖由 pip 安装，仓库不包含 EBPro 安装包或完整厂家底板。成品 CXOB 可能内含厂商运行组件和字体；相关权利仍按第三方条款处理。
- 来源说明：Python、JS、文档使用注释；HTML 使用 generator 元数据；Excel 使用 Generator 自定义文档属性；公开 JSON 的顶层 `_generator` 由导入器识别，不占用业务点表字段。两个公开示例的需求指定 `来源窗口`，只给该页的 EBPro 内部名称加后缀，画面文案和按窗口号换页不变。没有指定时不改变自定义项目的窗口名称。不要选对外按名称引用的窗口或显示窗口标题的弹窗。
- 这些是可删除、可复制的来源线索，不是私钥签名。对两个公开样例，可用 `python scripts/check_demo_origin.py read six-zone Demo.cmtp`（或 `heating-console`）读回；本机编译后也可对同一示例的 CXOB 运行同一命令。CI 不代替官方编译、离线仿真或真实设备验收。
