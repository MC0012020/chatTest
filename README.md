# chatTest v0.8

Python 3.10+，标准库实现的 PC 网络诊断 Agent。

## 运行

```powershell
git pull
py -3.14 .\gui.py
```

点击顶部「配置」打开弹窗，只配置两组服务：

- 主模型（必需）：DeepSeek / GLM / OpenAI compatible（Chat Completions），设置完整 API URL、模型名和 Key。
- 独立网页搜索（可选）：DeepSeek Search 或 Tavily Search，设置搜索 API URL 和独立 Key。对应唯一搜索工具为 `web_search`，返回网页摘要和链接；由主模型决定何时调用。
- 搜索 Key 留空时，`web_search` 不会提供给模型。不会自动借用主模型 Key。
- 不再调用第二个大模型，不再提供 DeepSeek 服务端综合搜索；`deepseek_web_search` 是 DeepSeek API 的内置搜索工具类型，不是本项目的本地工具，本版本不使用。
- 确定后应用，取消不修改；Key 只保存在本次运行内存，不写文件。

## 工具列表

1. `get_local_time`：读取本机时间。
2. `get_daily_traffic`：读取今日累计流量。
3. `get_live_traffic`：读取当前上下行速率。
4. `get_top_processes`：读取当前进程流量排名。
5. `get_monitor_status`：读取采集及代理状态。
6. `web_search`：调用配置的独立搜索服务（Tavily 或 DeepSeek Search），返回网页资料。只有配置搜索 Key 时才注册。

因此不配置搜索时，模型看到5个本地工具；配置搜索后，看到6个工具。

流量软件 V3.13.23+ 通过本机 HTTP（127.0.0.1:18765）提供内存快照。诊断数据按需发送给主模型；搜索只发送公开查询词。

## 测试

```powershell
py -3.14 -m unittest -v
```

模拟模型、搜索响应与本机 HTTP 服务，不需要真实 Key。真实服务与 Windows GUI 需实机验证。模型需支持 Chat Completions 和 Function Calling；未实现 Responses / Claude Messages 协议。
