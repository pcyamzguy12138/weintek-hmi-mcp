# 八区加热台 · 四页操作台
<!-- Source: pcyamzguy12138/weintek-hmi-mcp -->

直接打开 [HTML 预览](preview.html)。切到「传动巡检」打开命令，到「I/O 监视」查看：右侧命令变为 ON，左侧反馈保持 OFF。命令和反馈是独立信号，预览不模拟 PLC。

| 文件 | 用途 |
|---|---|
| [设备需求.xlsx](设备需求.xlsx) | 工程师编辑。工程点表填写名称、设备、地址、类型和权限；页面控件填写点名、控件、标签及单位。 |
| [input.json](input.json) | 与 Excel 等价，供程序编辑。二者只选一个作为输入。 |
| [pack.json](pack.json) | 可复用页型：分区总览、分区参数、驱动操作、I/O监视。不依赖示例的窗口名、点名或地址。 |

**录入规则：**同一窗口每两行组成一对，按行号先填反馈，再填命令或设定。监视页两行都选「指示灯」(BOOL) 或「数显」(UINT16)，即使底层点位可写也不提供操作。每页可放 1～9 对，更多信号新建窗口；其他三个页型每页 1～8 对。分区参数选「数显、数值输入」，驱动操作选「指示灯、切换」。输入和切换必须使用读写点位。数值单位填写在页面控件的「单位」列。窗口名可改，页型关联见「页面扩展」配置或 JSON 的「页型」。本套像素模板为 clean-lab 的 1920 × 1080 画布，工程不限于四页。

在仓库根目录执行：

```powershell
python quickstart.py review --workbook examples/packs/heating-console/设备需求.xlsx --pack examples/packs/heating-console/pack.json --out review-io
```

打开核对目录中的预览。确认后用同一版本的需求指纹生成工程；MCP 入口是 `hmi_engineering_pipeline`，先 `prepare`，再 `deliver`。`target: compile` 使用本机匹配的官方 EBPro。工程没有真实 PLC 地址或下载操作。
