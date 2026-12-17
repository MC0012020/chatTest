# chatTest v1.0

基于原生 Python 3.10+ 和 Tkinter 的桌面 Agent 学习项目。支持多轮聊天、联网检索、图文展示和 PC 流量诊断。图片预览依赖 Pillow。

[版本进度与已知限制](RELEASE_NOTES.md) · [分阶段学习计划](ROADMAP.md) · [Agent 学习速记](Agent学习速记.md)

## 运行

\`\`\`powershell
git pull
py -3.14 -m pip install -r requirements.txt
py -3.14 .\gui.py
\`\`\`

## API 配置

配置弹窗只有两组：

- 主模型：DeepSeek / GLM / 魔搭 ModelScope / OpenAI compatible（Chat Completions），配置协议、模型、完整 API URL 和 Key。
- 选择「魔搭 ModelScope」后默认使用 `Qwen/Qwen3-8B` 和 `https://api-inference.modelscope.cn/v1/chat/completions`。在 API Key 中填写[魔搭访问令牌](https://www.modelscope.cn/my/myaccesstoken)。搜索可以继续使用 Tavily，模型可用性和额度以魔搭平台为准。
- 搜索服务：三选一，配置后只有所选后端生效。
- 每个主模型协议和每个搜索服务分别保留自己的地址、模型及 Key。切换下拉选项不会清空已填写内容；点击一次“确定”会把所有服务配置一起保存，下次打开仍可切回查看。
- GUI 点击“确定”后自动保存全部配置到项目目录的 `config.local.json`，下次启动自动恢复；API Key 在 Windows 上使用当前用户 DPAPI 加密。旧版配置会自动迁移，原有当前服务配置不会丢失。该文件已加入 `.gitignore`，不会随 Git 提交。

搜索服务选项：

1. DeepSeek Search API（独立）：Python 调用 POST /v1/tools/search，返回网页资料。主模型为官方 DeepSeek 时，搜索 Key 可留空复用主模型 Key；其他主模型需单独填写 DeepSeek Key。
2. DeepSeek 内置搜索：请求中声明 deepseek_web_search，由 DeepSeek 模型自行决定是否联网并返回引用。复用主模型 Key；仅支持官方 DeepSeek API 的 deepseek-flash。
3. Tavily：Python 调用 Tavily Search API，必须填写独立 Tavily Key。

外部搜索通过本地函数 web_search 执行，内置搜索由 DeepSeek 服务端执行。每次只启用一个搜索后端，另有本机时间和流量工具。来源链接在当前回答中显示，跨轮不重发平台专用字段。

## 工具

1. get_local_time：本机时间。
2. get_daily_traffic：今日累计流量。
3. get_live_traffic：实时上下行速率。
4. get_top_processes：当前采样的程序速率排名。
5. get_monitor_status：采集及代理状态。
6. web_search：仅在选中并配置外部搜索服务时注册。DeepSeek 内置搜索不是本地 Python 函数。
7. get_process_history：PcTrafficMonitor V3.13.27+ 提供今日或指定区间程序累计排名。默认今天，days=7 表示含今天的近七个自然日，start、end 可指定最近 90 天内的起止日期。仅计升级后采样，不推算缺失数据。
   V3.13.28+ 支持指定时段。start_time 和 end_time 成对填写，例如 10:00 到 11:00。包含开始，不含结束。查询截至 15 点的当日累计时，填写 00:00 到 15:00。建议使用 PcTrafficMonitor v3.13.30 或以上，程序排名只计可区分代理和本地的记录。
8. web_fetch：读取用户提供或搜索返回的公开网页。
9. image_search：使用 Tavily 补充主题相关图片。

## 上下文与调用详情

模型先选择工具。外部 web_search 支持 read、images、published_on。网页搜索和 web_fetch 可并行读取最多 5 页，单页保留前 4500 字符供摘录。日期以本机时区核对，未知日期单独标记，天气预报按目标日期核对。网页及图片由本机访问，不执行页面脚本。DeepSeek 内置搜索由服务端执行。客户端按引用位置和来源网址匹配图片，缺图时最多并行读取 3 个引用页。无法确定对应条目的图片独立展示。调用详情区分网页搜索、图片搜索和读取网页。

每轮最多 4 次外部搜索（含搜图）、10 次网页读取。成功结果仅在会话内存缓存，搜索 2 分钟，网页 5 分钟。调用详情显示实际请求、缓存命中、过滤和模型用量。

需要图片时优先使用正文图片或网页封面，点击图片打开原图，点击标题打开来源。Tavily 可额外调用 image_search 补充相关图片。网页配图不保证为现场照片。流式输出默认关闭。名称带 VL、Vision 或 GLM 视觉标识的模型自动检查配图，其他模型默认仅显示，明确要求检查图片时可尝试发送。每轮最多发送 3 张缩略图，可能产生额外用量。已知纯文本接口只展示图片。

当前会话在内存保留完整问答。换平台后继续发送会将筛选后的历史问答交给新平台，点击新会话可清空。每次请求使用约 16000 Token 的总预算，预留 2048 输出。优先保留本轮工具链和最近最多 8 轮完整问答，较早内容按关键词、偏好和时间做本地摘录。旧工具原始数据不重发。Token 估算不等同于平台计费。

每条回复或错误下方可展开调用详情，查看请求数、工具、耗时、输入输出与上下文裁剪情况。

流量软件 V3.13.23+ 通过本机 HTTP（127.0.0.1:18765）提供内存快照。诊断数据按需发送给主模型；搜索只发送公开查询词。

## 日志排查

GUI 运行日志默认保存在 `%LOCALAPPDATA%\chatTest\logs\chatTest.log`，单个文件 1 MB，保留最近 3 个轮转备份。记录模型/搜索服务、耗时、HTTP 状态、工具执行结果和错误类型；不记录 API Key、用户问题、搜索词、搜索内容或本机流量数据。遇到问题时复现一次，再提供该日志文件排查。

## 测试

\`\`\`powershell
py -3.14 -m unittest -v
\`\`\`

测试使用模拟模型、搜索响应和本机 HTTP 服务，不需要真实 Key。真实 DeepSeek 内置搜索、第三方搜索服务及 Windows GUI 仍需实机验证。模型需支持 Chat Completions 和 Function Calling；未实现 Responses / Claude Messages 协议。

### 图文卡片

新闻默认尝试取图，也可要求“纯文字”。推荐清单或介绍可以要求“带图”。模型按本轮来源编号生成条目，客户端从工具结果匹配同一网页的图片，明确选中的独立搜索图标为相关示意图。点击缩略图查看原图，点击域名阅读来源。没有匹配图或加载失败时保留标题、摘要和来源。复制及会话历史使用 Markdown。未按卡片格式返回的回答仍支持普通 Markdown 和独立图库。仅展示图片无需视觉模型。

### 开发者调试

点击顶部「开发者调试」，按轮次、时间和问题切换查看当前会话各轮的上下文、实际 POST 请求体、模型返回（流式内容合并后展示）、工具调用和回填、用量及失败阶段。调试窗口明文显示已有事件的完整内容和原始调用编号，不采集请求头。配置页直接显示模型和搜索密钥。调试记录只存内存，关闭调试窗口仍可回看。清空全部、新会话或退出程序会移除记录。请勿分享含密钥的截图。
