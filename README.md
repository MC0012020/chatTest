# chatTest v0.5

最小 PC 网络诊断 Agent，Python 3.10+ 标准库，不依赖 Agent 框架。

## 运行（Windows PowerShell）

先将 PcTrafficMonitor 更新至 V3.13.23 或更新版本并运行，再执行：

```powershell
git pull
py -3.14 .\gui.py
```

GUI 顶部输入 API Key，不保存；默认勾选流式输出，取消则一次性显示完整回答。流式模式使用 HTTP SSE（stream=true），增量正文进入 GUI 消息队列，工具参数完整拼接后才执行，原有 Agent Loop 不变。命令行入口仍为 main.py。

## 工具

- get_local_time：本地日期时间。
- get_daily_traffic：今日累计字节。
- get_live_traffic：最近采样期上下行速率。
- get_top_processes：实时流量排名前20程序。
- get_monitor_status：ETW及代理状态。
- web_search(query)：独立搜索API，返回最多5条带来源的原始搜索摘要，按次收费。
- web_search_answer(query)：单独调用 DeepSeek 模型，声明服务端搜索工具，返回综合回答及来源。服务端搜索不单独收费，但模型 Token 仍计费。

前三个流量相关接口与状态接口均通过本机 HTTP（127.0.0.1:18765）读取内存快照，不再读取 daily.json。累计和速率共用 /api/traffic；排名 /api/processes；状态 /api/status。接口不可用明确报错，不返回假数据。速率单位字节/秒，null 代表不可用；排名不代表今日累计。

## 架构

gui.py / main.py → agent.py → llm.py → DeepSeek API
agent.py → tools.py → 本地 HTTP API / 系统时间

每次发送 messages 与工具定义，模型自主选择工具，Agent 执行并回传结果，最多6轮。新增客户端联网搜索工具：模型返回 web_search 工具调用，tools.py 使用现有 DeepSeek Key 请求 POST https://api.deepseek.com/v1/tools/search，再将结果交回模型。无需额外 Key；该独立接口按成功搜索计费（官方文档当前为5元/1000次），模型 token 费用另计。服务端搜索由 search_answer.py 封装，与普通 function tools 分开请求；主模型自主选择两种方式，默认优先综合搜索，需原始资料时才使用独立搜索。两种方式均使用 DeepSeek Key。搜索仅用于公开信息，非保证实时的天气数据。工具结果中的本地时间、流量、程序名及采集状态可能发送给 DeepSeek，不传文件路径、目标地址及本地接口密钥。

## 测试

```powershell
py -3.14 -m unittest -v
```

使用模拟模型、模拟搜索响应与本机模拟 HTTP 服务，无需真实 API Key。真实 Windows 采集和 DeepSeek 联调需用户验证。
