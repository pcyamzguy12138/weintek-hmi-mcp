# 快速开始：生成自己的 HMI 工程
<!-- Source: pcyamzguy12138/weintek-hmi-mcp -->

所有命令在**仓库根目录**的 PowerShell 中执行。准备环境：Python 3.10 或更新。使用已有 HTML 不需 Python；导入 Excel 和生成预览不需打开 EasyBuilder Pro。生成 CMTP 需要匹配的厂家工程底板。

只想打开成品：到[示例下载](https://github.com/pcyamzguy12138/weintek-hmi-mcp/releases/tag/v1.12.2)选择六页或四页的 `*-cmtp-1.12.2.zip`，解压后用 EBPro 打开 `Demo.cmtp`。不必先安装 MCP 或准备原型。要看浏览器预览，双击同包 `preview.html`。

## 从自己的设备开始

有现成的公司页型或风格时，见[工程包示例](design-packs.md)：同一套 MCP 可选择外部包，输入设备点表展开，地址缺失时给出缺项。没有工程包时继续使用下面的普通流程。

可以复制[工程师起步表](../examples/starter/工程师起步表.xlsx)直接填写，也可以在仓库根目录安装工具后，从两页的精简模板创建新表，不必删改六页演示：

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
.\.venv\Scripts\python.exe quickstart.py init --workbook .\work\设备需求.xlsx
```

在 Excel 的 **页面定义** 中按顺序增删窗口，在 **工程点表 / 页面控件** 中写点位和绑定。如果使用“自动”导航，小型工程互相直达；页面多到放不下全部直达按钮时，自动使用首页、上一页、下一页。选“指定”则在 **导航按钮** 表定义自己的入口和返回路径。删除或改名时同步调整引用。当前横屏和竖屏各支持最多 100 个业务窗口：前 40 页使用编号 10～49，第 41～100 页使用 100～159。编号 50～99 留给系统，Excel 中仍按页面名引用。例如给第 41 页建入口，填它的页面名，不要把目标写成窗口 50。

```powershell
.\.venv\Scripts\python.exe quickstart.py review --workbook .\work\设备需求.xlsx --out .\work\设备核对
```

用脚本维护需求时也可以从 [两页 JSON](../examples/starter/request.json) 开始，把上面的 `--workbook ...` 换成 `--request .\examples\starter\request.json`。确认以后使用下文的 `build`，将核对目录换成自己的目录。自定义工程默认生成布局与导航预览；六页示例里的配方和采样交互演示不是通用 PLC 仿真器。

从六页成品继续扩时，它的底部导航属于“指定”模式：给新页加一个可到达的入口和返回路径，必要时把次级功能放到分组菜单，不要把所有页面都挤到底栏。若保留顶部状态栏，新增页面也要为其预留顶部 72 像素。

## 示例：免安装看 I/O 监视

下载仓库后，双击 [四页操作台预览](../examples/packs/heating-console/preview.html)。在「传动巡检」打开驱动命令，切到「I/O 监视」：右栏命令应为 ON，左栏独立反馈仍为 OFF。监视页不能改值。要换点位，编辑[四页工程师 Excel](../examples/packs/heating-console/设备需求.xlsx)，按[示例说明](../examples/packs/heating-console/README.md)同时传入工作簿和页型包。

## 示例：免安装看六页操作台

双击 [examples/six-zone/preview.html](../examples/six-zone/preview.html)。在“配方管理”选记录 2，点“预览记录”，一区显示 157；点“应用配方”，到“温区操作”看一区设定值。顶部编号只在成功应用后更新。

## 2. 安装并改一格

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
New-Item -ItemType Directory -Force work | Out-Null
Copy-Item .\examples\six-zone\工程师需求.xlsx .\work\我的工程.xlsx
```

用 Excel 打开 `work/我的工程.xlsx`，在 **配方初值 → D8**（ZoneProfiles，记录 2，字段 Z1）把 **157** 改成 **161**，保存。这是数值，不是公式。原示例无需改动。

## 3. 从 Excel 生成预览

```powershell
.\.venv\Scripts\python.exe quickstart.py review --workbook .\work\我的工程.xlsx --out .\work\review-01
Start-Process .\work\review-01\预览.html
```

点“配方管理”，选记录 2，预览一区应是 **161**。在同目录查看 `需求覆盖.md` 和 `核对版本.json`。后续修改再核对时请用新目录，如 `review-02`。

## 4. 生成 CMTP

安装有匹配底板的 EasyBuilder Pro；本例配置见 [clean-lab.json](../portable_weintek/templates/clean-lab.json)。自动发现失败时，将 `$env:EBPRO_HOME` 设为本机安装目录，或给 `build` 追加 `--factory "实际完整底板路径"`。不要改 SHA 来跳过底板核对。

本六页示例同时使用事件列表和实时趋势图。第一次生成前，请先[从本机样例导入 event 和 trend](local-controls.md)，并用 `status` 确认两项都是 `ready`。只看预览不用导入。

确认布局无误后才执行：

```powershell
$pin = (Get-Content -Raw -Encoding utf8 .\work\review-01\核对版本.json | ConvertFrom-Json).sha256
.\.venv\Scripts\python.exe quickstart.py build --review .\work\review-01 --confirm $pin --out .\work\delivery-01
```

用 EasyBuilder Pro 打开 `work/delivery-01/工程/Demo.cmtp`。同目录保留 `layout-index.json`；`work/delivery-01/竣工/as-built.json` 是从成品重新读回的结果，找到配方 ZoneProfiles 的第 2 条记录可见 Z1 为 161。此步不启动编译、不连接 PLC，也不生成新的 CXOB。

## 改用 MCP 客户端

在支持 MCP 的客户端添加 stdio 服务，命令指向上面虚拟环境的**绝对路径**。例如下面的目录只是示意，换成你的仓库位置：

```json
{"mcpServers":{"weintek-hmi":{"command":"C:\\projects\\weintek-hmi-mcp\\.venv\\Scripts\\weintek-hmi-mcp.exe","args":["stdio"]}}}
```

让客户端调用 `hmi_engineering_pipeline`：第一次给 `mode=prepare`、`workbook`、`dest` 三项（路径用绝对路径）；第二次给 `mode=deliver`、`target=source`、`review_dir`、`confirmed_sha256` 和新的 `dest`。不要用旧版指纹确认新需求。

仅在使用官方编译、仿真、截图等附加工具时，还需 Windows、本机 EBPro 对应组件及 `.\.venv\Scripts\python.exe -m pip install -r portable_weintek/requirements-vendor.txt`。要检查已安装的 MCP 和本示例，执行 `.\.venv\Scripts\python.exe scripts/check_public.py`；加 `--native` 会生成并读回实际 CMTP。
