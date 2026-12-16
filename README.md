# chatTest v0.9

Python 3.10+，标准库实现的 PC 网络诊断 Agent。

## 运行

\`\`\`powershell
git pull
py -3.14 .\gui.py
\`\`\`

## API 配置

配置弹窗只有两组：

- 主模型：DeepSeek / GLM / OpenAI compatible（Chat Completions），配置协议、模型、完整 API URL 和 Key。
- 搜索服务：三选一，配置后只有所选后端生效。
- 每个主模型协议和每个搜索服务分别保留自己的地址、模型及 Key。切换下拉选项不会清空已填写内容；点击一次“确定”会把所有服务配置一起保存，下次打开仍可切回查看。
- GUI 点击“确定”后自动保存全部配置到项目目录的 `config.local.json`，下次启动自动恢复；API Key 在 Windows 上使用当前用户 DPAPI 加密。旧版配置会自动迁移，原有当前服务配置不会丢失。该文件已加入 `.gitignore`，不会随 Git 提交。

搜索服务选项：

1. DeepSeek Search API（独立）：Python 调用 POST /v1/tools/search，返回网页资料。主模型为官方 DeepSeek 时，搜索 Key 可留空复用主模型 Key；其他主模型需单独填写 DeepSeek Key。
2. DeepSeek 内置搜索：请求中声明 deepseek_web_search，由 DeepSeek 模型自行决定是否联网并返回引用。复用主模型 Key；仅支持官方 DeepSeek API 的 deepseek-flash。
3. Tavily：Python 调用 Tavily Search API，必须填写独立 Tavily Key。

外部搜索通过本地函数 web_search 执行；内置搜索是 DeepSeek API 服务端工具，不由 Python 执行。每次只能选择一个搜索后端。内置搜索与本地五个 Function Calling 工具一起声明；Chat Completions 响应中的 server_tool_calls 和 annotations 会保留到上下文，并显示来源链接。

## 工具

1. get_local_time：本机时间。
2. get_daily_traffic：今日累计流量。
3. get_live_traffic：实时上下行速率。
4. get_top_processes：进程流量排名。
5. get_monitor_status：采集及代理状态。
6. web_search：仅在选中并配置外部搜索服务时注册。DeepSeek 内置搜索不是本地 Python 函数。

流量软件 V3.13.23+ 通过本机 HTTP（127.0.0.1:18765）提供内存快照。诊断数据按需发送给主模型；搜索只发送公开查询词。

## 日志排查

GUI 运行日志默认保存在 `%LOCALAPPDATA%\chatTest\logs\chatTest.log`，单个文件 1 MB，保留最近 3 个轮转备份。记录模型/搜索服务、耗时、HTTP 状态、工具执行结果和错误类型；不记录 API Key、用户问题、搜索词、搜索内容或本机流量数据。遇到问题时复现一次，再提供该日志文件排查。

## 测试

\`\`\`powershell
py -3.14 -m unittest -v
\`\`\`

测试使用模拟模型、搜索响应和本机 HTTP 服务，不需要真实 Key。真实 DeepSeek 内置搜索、第三方搜索服务及 Windows GUI 仍需实机验证。模型需支持 Chat Completions 和 Function Calling；未实现 Responses / Claude Messages 协议。
