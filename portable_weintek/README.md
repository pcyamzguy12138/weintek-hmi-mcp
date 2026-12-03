# 威纶通通用组装器
<!-- Source: pcyamzguy12138/weintek-hmi-mcp -->

本地 MCP，输入分类表单或统一 JSON，输出可在 EasyBuilder Pro 编辑的 CMTP。公共示例无现场工程依赖。生成、核对、局部改坐标均不使用 GUI，不连接设备。

新用户先看 [1.6 工程师入口](1.6使用指南.md)。[1.5 专业功能](1.5使用指南.md) 和 [1.4 基础流程](1.4使用指南.md) 仍适用。

## 工程师流程

推荐从完整交付包的 `六页示例/工程师输入.json` 开始：可直接按行填页面、点位、通讯、配方、宏、报警和趋势。建立自己的表单用 `py -3 server.py form --feature-tables --dest .\业务填表`。只需人工核对时再加 `--excel`。见 [工程师指南](1.6使用指南.md)。

要直接增删行，推荐用四张表：`页面定义`、`工程点表`、`页面控件`、`导航按钮`。运行 `py -3 server.py form --engineering-tables --dest .\填表`；日常编辑生成的 `工程师输入.json`，把它作为下方 `review --request` 的输入。要交给工程师填写 Excel 才加 `--excel`。完整交付包的同名 JSON 可以重建随附的六页示例。

完整六页示例为 `machine-example.json`。依次运行以下命令；所有输出目录均须为新目录。

```powershell
py -3 server.py form --dest .\工程师表单
py -3 server.py import-form --form-dir .\工程师表单 --dest .\我的需求.json
py -3 server.py review --request .\我的需求.json --dest .\核对
```

也可以直接打开表单目录的 **工程师填表.html**，选页面、点位或配方等分类修改，点击“导出需求 JSON”，将导出的文件交给 review。此方式不需要编辑 CSV，不会联网。分类 CSV 与 HTML 是两种独立输入方式，修改不会在两者之间自动同步；可在 HTML 中打开最新需求 JSON。

打开 `核对/预览.html` 确认页面布局与换页。需要交给工程师核表时，执行 review 时另加 `--excel`；日常改 JSON 或表单即可。预览的每个矩形与 CMTP 共用同一组像素，但字体渲染、事件及设备行为以 EBPro 为准。确认后取 `核对/核对版本.json` 中的 sha256，执行：

```powershell
$pin = (Get-Content -Raw -Encoding utf8 .\核对\核对版本.json | ConvertFrom-Json).sha256
py -3 server.py build-reviewed --review-dir .\核对 --confirmed $pin --dest .\交付
```

更改需求、已审布局或预览后须重新核对。按控件功能名局部调整可用 `hmi_move_control`，输入上次生成的 CMTP、配套 `layout-index.json`、窗口、控件键及新矩形；新工程和新索引写在另一个目录。未重新保存过的标准文本、导航、数值和位控件支持这种调整。

## 先生成一个示例

在 Windows 安装 Python 3.10 或以上版本和 EasyBuilder Pro。以下命令在解压后的文件夹执行：

```powershell
py -3 -m pip install -r requirements.txt
$env:EBPRO_HOME = 'C:\Program Files (x86)\EBpro'
py -3 server.py build --dest "$HOME\Documents\HMI-Demo"
```

把 `EBPRO_HOME` 换成本机安装目录；能从 Windows 安装记录自动定位时可省略该设置。打开新目录里的 **Demo.cmtp**。输出目录必须不存在。以后用 `--request 自己的需求.json` 指定输入。也可用 `--factory` 指定安装目录内 `project/template_1920x1080.cmtp` 的完整路径。

厂家底板不随包分发；需要匹配 `templates/clean-lab.json` 的 SHA-256（底板版本 6.09.01.617，与编辑器程序版本不是一回事）。不同版本需要单独的模板定义，不要修改指纹来跳过检查。

## 作为 MCP 使用

在客户端添加 **stdio** 服务。命令填安装了依赖的 Python 解释器，参数填解压后的 `server.py` **绝对路径**和 `stdio`，环境变量填 `EBPRO_HOME`。与其他 MCP 并用时，可将本服务命名为 `weintek-public`。不需要原工作目录。

| 工具 | 参数 |
|---|---|
| `hmi_project_assembly_catalog` | `{}`，读取已安装模板的能力和底板版本。 |
| `hmi_assemble_project` | `request_path` 或 `request` 二选一，加 `dest`；可选 `template_path`。路径是使用者本机路径。 |
| `hmi_export_engineer_form` / `hmi_import_engineer_form` | 导出分类表单，或从编辑后的表单恢复统一需求。 |
| `hmi_prepare_review` / `hmi_build_reviewed` | 生成核对资料、按确认码生成工程。 |
| `hmi_move_control` / `hmi_read_alarm_history` | 局部移动控件；分页读取已导出的 event.db。 |

## 怎样填写

本机示例是 `example.json`，通讯示例是 `modbus-example.json`。页面、点位、通讯、配方、宏、报警分开列出。当前模板允许 1~6 个自定义窗口（从 W10 开始），每页至多 8 行、6 个换页按钮。行可填静态文字、指示灯、数显或数值输入。填写 `按钮` 数组可指定标题及目标窗口；省略则自动生成到其他页面的按钮。

本机点位仍使用 Local HMI 的 LW100~LW7999。外部点位的设备名必须与本单通讯行一致。寄存区和地址分开，地址是 **EBPro 一基编号**（字符串 `"1"`~`"65535"`），不是零基报文偏移。只支持标准 `MODBUS TCP/IP`（驱动 58），不混用 Zero-based 或可调整驱动。

| 寄存区 | 类型与权限 | 原生控件 |
|---|---|---|
| `1x`、`0x` 或本机 `LB` | BOOL；1x 只读 | 指示灯；可写的 0x/LB 支持点动、置位、复位、切换 |
| `3x` 输入寄存器 | UINT16/INT16/UINT32/INT32/FLOAT32，只读 | 数显 |
| `4x`、本机 `LW` | 同上，只读或读写 | 数显；可写点可生成为有上下限的数值输入。32 位占两个连续字 |

通讯示例的虚构端点为 `192.0.2.40:502`，站号 7。`1x / 17` 显示仪表就绪，`4x / 101` 同时用于总览数显和参数页输入（10~250）。生成命令：

```powershell
py -3 server.py build --request modbus-example.json --dest "$HOME\Documents\Modbus-Demo"
```

可在同一份需求声明最多八台标准 Modbus TCP 设备；设备名和端点不可重复。随包横屏 `clean-lab` 和竖屏 `clean-portrait` 均为 cMT-HDMI 底板，不代表所有硬件机型。按排版用途布局后，可以用页面的 `控件调整` 显式指定功能键的像素矩形。点位读写权限不同于操作员登录权限。

INT16 可写输入支持原生线性换算：`"下限":-50,"上限":50,"小数位":1,"工程范围":[-5,5]` 表示屏上每 0.1 对应一个 PLC 原始计数。每一步都必须能精确反算为整数，非整字步长将报错。这个字段不适用于独立数显、配方字段或其他数值类型。

## 报警、按钮宏和配方操作

完整输入在 `operations-example.json`。运行以下命令生成包含通讯、报警和配方操作的同一个工程：

```powershell
py -3 server.py build --request operations-example.json --dest "$HOME\Documents\HMI-Operations"
```

| 需求 | 填写方法 | 屏上结果 |
|---|---|---|
| 阈值报警 | 在 `报警` 中引用 UINT16 点位，给出条件、阈值、等级与文本；页面行写 `{"报警状态":"温度过高"}` | 原生事件监测该点位；该行显示文案和该事件分类的状态灯。不是报警历史列表。 |
| 点按执行宏 | 在 `宏` 中声明名称和动作；按钮填 `{"名称":"置示例值","执行宏":"SetBenchValue"}` | 仅按下绑定键才执行。支持对已声明点位写常数、从另一 UINT16 点位复制，不接受任意宏源代码。 |
| 配方操作 | 配方表增加 `应用映射`，每项填 `字段` 和 `目标点`；页面放置 `配方选择`、每个映射字段的 `配方预览` 及一个 `配方应用` 行 | 输入记录号（从 1 开始），按“预览记录”，核对待应用值和已预览记录号；再按“应用配方”才写目标点。 |

每条报警独用一个类别（0~7）；报警显示使用屏内分类状态位。配方暂存自动避开需求中的本机地址。不带 `应用映射` 的表仍只建字段和记录；不会自动下发。记录号与已预览号不同、未预览或暂存值越界时，不写目标。多点应用为逐点写入，不承诺 PLC 侧事务或通讯成功。示例使用虚构地址，不是现场验收。

示例核对：在“参数设定”按“置示例值”，本机工作值应为 50；对应的低值报警条件是小于 20。在“配方操作”输入记录号 2 并按“预览记录”，应看到待应用值 120、75，工作值仍应为 50。只有“应用配方”才会尝试写入目标；没有仪表时，不以外部写入是否成功判定预览结果。

六页示例同时示范条件宏、报警确认及事件列表。选择 `PLC回执` 时，配方目标为 PLC 暂存区；PLC 应在请求序号改变后取数，先写结果码，最后发布匹配的应答序号。未取得应答不会显示成功。未实现超时重发或自动恢复，屏端不是 PLC 程序。

## 周期采样

顶层 `趋势` 定义 1~8 个 UINT16 单通道组。支持 0.1 至 0.9 秒（步长 0.1）或 1 至 9 秒（步长 1）；`保存天数:0` 指沿用厂家策略，不承诺保存固定天数。页面行 `{"采样读数":"温区采样"}` 是当前数显；`{"趋势图":"温区采样","纵轴":[0,300]}` 是厂家的单通道实时曲线。每工程可放一个绘图区，采样组可独立运行。未实现历史曲线回放、多笔叠图、指定保存天数和其他驱动。事件列表是独立原生控件，不是实时曲线或外部数据库的替身。

## 模板与交付

`assembly.Assembler` 按母版名分发需求。集成方可以在自己的进程中注册本地构建函数：`Assembler({"site-template": build_here}).build(args)`，签名为 `build_here(request, dest, template_path=None)`，注册表不从需求文件读取。标准服务不注册任何现场适配器。

`engine.py` 校验统一需求及引用，`native.py` 负责原生序列化，`templates/` 只加载 JSON（不执行脚本）。可以给同适配器的已标定底板另写模板配置，通过 `WEINTEK_TEMPLATE_DIR` 指向可信的本机模板目录。不同对象类型或工程格式需要相应的适配器，并非替换文件名就能支持。

输入文件不会被复制进成品目录；`assembly.json` 含模板指纹、实际端点、点位绑定和可写限值。使用真实需求后，成品和该清单都应作为项目资料管理。此包不是用于擦除其他工程敏感信息的工具。
