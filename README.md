# chatTest v0.2

最小 PC 网络诊断 Agent，Python 3.10+ 标准库，不依赖 Agent 框架。

## 运行（Windows PowerShell）

先将 PcTrafficMonitor 更新至 V3.13.23 或更新版本并运行，再执行：

```powershell
git pull
py -3.14 .\gui.py
```

GUI 顶部输入 API Key，不保存。命令行入口仍为 main.py。

## 工具

- get_local_time：本地日期时间。
- get_daily_traffic：今日累计字节。
- get_live_traffic：最近采样期上下行速率。
- get_top_processes：实时流量排名前20程序。
- get_monitor_status：ETW及代理状态。

前三个流量相关接口与状态接口均通过本机 HTTP（127.0.0.1:18765）读取内存快照，不再读取 daily.json。累计和速率共用 /api/traffic；排名 /api/processes；状态 /api/status。接口不可用明确报错，不返回假数据。速率单位字节/秒，null 代表不可用；排名不代表今日累计。

## 架构

gui.py / main.py → agent.py → llm.py → DeepSeek API
agent.py → tools.py → 本地 HTTP API / 系统时间

每次发送 messages 与工具定义，模型自主选择工具，Agent 执行并回传结果，最多6轮。暂未实现联网搜索。工具结果中的本地时间、流量、程序名及采集状态可能发送给 DeepSeek，不传文件路径、目标地址及本地接口密钥。

## 测试

```powershell
py -3.14 -m unittest -v
```

使用模拟模型与本机模拟 HTTP 服务，无需真实 API Key。真实 Windows 采集和 DeepSeek 联调需用户验证。
