# 换工程包，不换组装器
<!-- Source: pcyamzguy12138/weintek-hmi-mcp -->

工程包是一个显式选择的本地 JSON。它提供命名规则和布局；设备需求提供机型、项目页面、点表、通讯、命令动作和其他工艺配置。可把公司的工程包放在独立私有目录，不必复制到源码仓库。没有 `pack_path` 时按原有方式生成。

| 示例 | 设备需求 | 工程包与生成效果 |
|---|---|---|
| 八区加热台：总览、温度参数、传动巡检；绿色字体 | [Excel](../examples/packs/heating/设备需求.xlsx) · [JSON](../examples/packs/heating/input.json) | [pack.json](../examples/packs/heating/pack.json) · [布局预览](../examples/packs/heating/preview.html) |
| 泵站：泵组操作、联锁巡检；蓝色双列 | [Excel](../examples/packs/pumps/设备需求.xlsx) · [JSON](../examples/packs/pumps/input.json) | [pack.json](../examples/packs/pumps/pack.json) · [布局预览](../examples/packs/pumps/preview.html) |

安装后，在仓库根目录运行：

```powershell
.\.venv\Scripts\python.exe quickstart.py review --pack examples/packs/heating/pack.json --request examples/packs/heating/input.json --out work/heating-review --excel
```

打开输出的预览和“需求核对.xlsx”。也可把 `--request` 换为 `--workbook` 读取分类工程表；原始设备表的“页面扩展”保存页型、编号和动作。输出的核对 Excel 是**已经展开**的标准需求，可独立重建，不必再套一次工程包。确认后按[快速开始](quickstart.md)的 build 步骤生成工程。切换示例时同时更换输入与工程包、使用新输出目录。

## 工程包约定 v1

- 根字段：`schema=weintek-design-pack/1`、名称、版本、母版、页型；可选样式。母版必须和工程师输入一致。
- 一个页型可以有样式、图元、控件调整、排版，以及一个重复分组。分组复用现有的 **参数行 / 命令＋独立反馈 / 状态矩阵**。这些分组目前适配 1920×1080；不是所有母版都支持所有控件。
- 设备页面通过“页型”引用；有分组时给“编号”；命令组还必须在设备需求中指定“动作”。包不能提供点位地址或可执行脚本。可直接写不使用页型的普通页面，与已有配方、宏、报警等同工程组装。
- 工程样式覆盖包的全局样式；页级样式在全局之上，页面显式设置覆盖页型的同名设置。图元按“页型在前，页面在后”拼接；控件调整按控件标识覆盖。布局冲突按普通组装器规则报告，不自动覆盖缺失点位。
- 本版按显式点名绑定，不会上网搜索、不扫描用户目录或加载任意插件，也不模糊匹配相似点名。可复制公共 JSON 自建私有包。不要把含客户配置的包或输出提交到公共仓库。
