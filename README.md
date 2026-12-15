# chatTest v0.1

最小 PC 网络诊断 Agent。Python 3.10+，只用标准库，不依赖 LangChain 或其他 Agent 框架。

## 运行（Windows PowerShell）

```powershell
git clone https://github.com/MC0012020/chatTest.git
cd chatTest
python main.py
```

启动时隐藏输入 DeepSeek API Key，不保存；也可以预先设置环境变量 DEEPSEEK_API_KEY。默认模型 deepseek-flash；可通过 DEEPSEEK_MODEL 设置官方支持的模型名。第一版使用非思考模式，简化工具调用历史处理。

示例：先运行 PcTrafficMonitor，再询问“今天代理和直连分别用了多少流量？”、“现在几点？结合刚才的数据总结一下”。

工具根据模型返回的 tool_calls 动态选择，不进行关键词匹配。命令行输出工具名称与结果状态。

## 架构

main.py → agent.py → llm.py → DeepSeek Chat Completions API

agent.py → tools.py → PcTrafficMonitor daily.json / 本地时间

- llm.py：HTTP请求、JSON封装、响应解析。
- agent.py：系统提示词、会话历史、工具调用循环（最多6轮）。
- tools.py：JSON Schema、工具白名单、参数校验、实际执行。
- main.py：命令行对话、密钥输入、/reset、/exit。

每次模型请求发送有效 messages 与工具定义；将 assistant 工具调用消息及对应 tool 结果按顺序追加，再调用模型，直到输出最终文本。

## 数据范围

现有 PcTrafficMonitor 已将今日累计保存至 LOCALAPPDATA 下 PcTrafficMonitorV31/daily.json。本版只读其 days 数组（代理、直连、未归类），不修改监控程序、不读取密钥及网络连接明细。按需将累计字节数、日期及更新时间或本地时间发送到 DeepSeek。无文件、无数据或格式异常返回明确错误，不使用假数据。数据不是实时速度，也不代表运营商计费。尚不支持进程排名及网络实时诊断；后续接入监控程序本地只读API。

## 测试

```powershell
python -m unittest -v
```

测试使用模拟模型和临时真实格式的流量记录，不需 API Key、不产生费用。真实 DeepSeek 请求需要用户本地密钥验证。

官方协议：https://api-docs.deepseek.com/zh-cn/guides/tool_calls/
