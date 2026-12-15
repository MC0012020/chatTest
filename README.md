# chatTest v0.7

Python 3.10+，标准库实现的 PC 网络诊断 Agent。

## 运行

```powershell
git pull
py -3.14 .\gui.py
```

点击顶部「配置」打开独立弹窗，三个 API 分区统一配置。确定后立即生效，取消或关闭不修改配置；主窗口不再显示固定模型名。

- 主模型：DeepSeek / GLM / OpenAI compatible（Chat Completions），可修改完整 API URL、模型名和 Key。切换协议会清空主模型 Key；修改主模型配置后自动开启新会话。
- 独立搜索：DeepSeek Search 或 Tavily Search，分别设置 URL 和搜索 Key。使用 web_search 工具，返回摘要和链接。
- 综合搜索：DeepSeek 服务端搜索协议，单独设置 Chat Completions URL、模型和 Key。使用 web_search_answer 工具，额外调用模型。
- 搜索 Key 留空时对应工具不注册，不自动借用主模型 Key。若两者均使用 DeepSeek，可手动填同一个 Key。
- 默认流式输出，可取消。Key 及配置仅保留于本次运行内存，不写文件。

配置 URL 时请使用可信服务地址；除本机回环外必须 HTTPS。模型须支持所选 Chat Completions 参数及 function calling；不是所有兼容模型都支持工具。未实现 Responses / Claude Messages 等其他协议。

## 工具与数据

get_local_time、get_daily_traffic、get_live_traffic、get_top_processes、get_monitor_status，以及按配置启用的两个搜索工具。流量软件 V3.13.23+ 通过本机 HTTP（127.0.0.1:18765）提供内存快照。诊断数据按需发送至所选模型；搜索只发送公开查询词，可能产生服务费用。CLI main.py 保留 DeepSeek，额外输入可选搜索 Key。

## 测试

```powershell
py -3.14 -m unittest -v
```

模拟模型、搜索响应与本机 HTTP 服务，不需要真实 Key。真实服务与 Windows GUI 需实机验证。
