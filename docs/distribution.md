# 分发范围与资源来源
<!-- Source: pcyamzguy12138/weintek-hmi-mcp -->

## GitHub 仓库简介

**Description:** Local MCP server for Weintek EasyBuilder Pro. Turn Excel or JSON specs into editable HMI projects, preview screens, and trace controls back to PLC or HMI addresses.

**中文简介：** 面向威纶通 EasyBuilder Pro 的本地 MCP 服务。把 Excel 或 JSON 需求变成可编辑的触摸屏工程，预览页面，并从控件反查 PLC 或 HMI 地址。

**Topics:** `weintek` · `easybuilder-pro` · `hmi` · `mcp-server` · `model-context-protocol` · `industrial-automation` · `plc`

## 分发说明

- 公共服务版本：1.12.1。仓库与发布附件只分发项目代码、配置、说明、Excel、JSON 和 HTML 预览。不包含厂商控件原型、完整底板、CMTP 或 CXOB。源码指纹与签名的区别见[源码发布身份与验签](source-release.md)。
- 六页示例为六区本机操作台，44 个 Local HMI 点位、六个页面，不含现场 PLC 配置。浏览器演示可独立打开；仓库中的编译回执描述的是原始样例，不证明用户后来修改的工程已编译。示例原编译为 0 错误、1 条字体警告。
- 四页加热台是独立的 [1.12.0 示例](../examples/packs/heating-console)：18 个本机点位，监视页两列只读。本版示例经官方编译为 0 错误、0 警告；在同一 CXOB 上验证命令开、关，以及监视页点击不写值。六页示例的字体警告不属于这一次编译。
- 报警列表、趋势图由用户[从本机示例准备](local-controls.md)。MCP 只读取并校验本机缓存的 `event-display.bin` 和 `trend-display.bin`；源码、安装包和 Git 历史均不随附这两项。
- 本仓库未指定开源许可证，不宣称以 MIT 或 Apache-2.0 授权。第三方依赖由 pip 安装，仓库不包含 EBPro 安装包或完整厂家底板。成品 CXOB 可能内含厂商运行组件和字体；公开分发时需与独立源码区别处理。
- 源码 ZIP 的 SHA-256 随发布提供。官方编译成品仅由用户在本机生成。GitHub Actions 验证无需厂家软件的部分，不能替代官方编译、离线仿真或现场验收。
