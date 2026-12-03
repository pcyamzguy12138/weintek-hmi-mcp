# 在本机准备报警列表和趋势图
<!-- Source: pcyamzguy12138/weintek-hmi-mcp -->

只有**生成带原生事件列表或实时趋势图的 CMTP**需要相应控件记录。核对 Excel、看 HTML、定义报警或采样，以及生成不含这两种显示控件的页面，都不需要安装这两个资源。

在安装 MCP 的 Python 环境中，指定你有权使用的本地 EBPro 示例。两个控件可来自同一文件，也可以分开：

```powershell
.\.venv\Scripts\python.exe -m portable_weintek.local_controls import event "D:\HMI\MyAlarmSample.cmtp"
.\.venv\Scripts\python.exe -m portable_weintek.local_controls import trend "D:\HMI\MyTrendSample.cmtp"
.\.venv\Scripts\python.exe -m portable_weintek.local_controls status
```

- **event：** 在匹配版本的横屏工程中准备一个普通的全分类事件显示对象，使用 Local HMI 和默认样式。不要使用事件条、PLC 报警表或完全自定义的显示对象。
- **trend：** 准备普通单通道实时趋势图，使用本机 UINT16 采样组、默认字体/布局与单一限值对象。校准样例为 300 × 200、仿宋、纵轴 0～250。公共 clean-lab 底板版本为 6.09.01.617。其他 EBPro 版本或不同样式不保证兼容。
- 导入器只查找匹配的对象；将对象名称、位置、编号和已支持的显示参数归一化后比对完整 SHA-256。未匹配会报错，不改样例，也不替换已有资源。已有经核实的本机原型也可直接作为 `.bin` 导入。
- Windows 默认缓存目录为 `%LOCALAPPDATA%\weintek-hmi-mcp\controls`。可在 MCP 服务的环境中设置 `WEINTEK_NATIVE_ASSET_DIR` 改用指定目录；导入命令和 MCP 进程须使用同一目录。运行时再次校验内容，不从网络下载，不回退到包内文件。
- 只导入需求用到的那一项即可。`status` 的 `ready` 表示本机原型就绪，不表示已编译或经过现场验收。请勿提交缓存、源工程或编译成品。
