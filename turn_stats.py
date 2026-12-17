"""Per-turn diagnostics. Keep only counts and timing, never prompts or results."""
from time import monotonic
from context_manager import estimate, INPUT


class TurnStats:
    def __init__(self, llm):
        self.model = getattr(llm, "model", "模型")
        self.start = monotonic()
        self.requests = []
        self.tools = []
        self.web = {}
        self.pictures = 0
        self.display_only = False
        self.ok = False
        self.seconds = 0

    def request(self, llm, messages, tools, context):
        start = monotonic()
        response = None
        try:
            response = llm.chat(messages, tools)
            return response
        finally:
            usage = getattr(llm, "last_usage", {})
            if not isinstance(usage, dict):
                usage = {}
            entry = dict(context, ms=round((monotonic() - start) * 1000), ok=response is not None)
            for name, key in (("input", "prompt_tokens"), ("output", "completion_tokens")):
                actual = usage.get(key)
                entry[name + "_actual"] = type(actual) is int and actual >= 0
                if entry[name + "_actual"]:
                    entry[name] = actual
                elif name == "output":
                    entry[name] = estimate(response) if response else None
            self.requests.append(entry)

    def total(self, key):
        if any(r[key] is None for r in self.requests):
            return "未知"
        prefix = "" if all(r[key + "_actual"] for r in self.requests) else "约 "
        return prefix + str(sum(r[key] for r in self.requests))

    def headline(self):
        state = "完成" if self.ok else "失败"
        return (f"{state}  ·  {self.seconds:.2f} 秒  ·  模型 {len(self.requests)} 次"
                f"  ·  工具 {len(self.tools)} 次")

    def details(self):
        lines = [f"{self.model}    输入 {self.total('input')} / 输出 {self.total('output')} Token",
                 "“约”包含本机估算，非账单用量。失败请求无法确认扣费。"]
        for i, r in enumerate(self.requests, 1):
            state = "成功" if r["ok"] else "失败"
            lines.append(f"请求 {i}  {state}  {r['ms']} ms   输入 {'' if r['input_actual'] else '约 '}{r['input']}"
                         f"   输出 {'' if r['output_actual'] or r['output'] is None else '约 '}"
                         f"{r['output'] if r['output'] is not None else '未知'}")
        if self.requests:
            last = self.requests[-1]
            lines.append(f"末次上下文  ·  输入预算 {INPUT} Token  ·  完整保留 {last['recent']} 轮"
                         f"  ·  更早 {last['older']} 轮摘录约 {last['summary']} Token"
                         f"  ·  裁剪 {last['trimmed']} 条工具结果")
        if any(self.web.values()):
            lines.append(("搜索 {search} 次 · 读取 {pages} 页 · 失败 {failed} 页 · 缓存命中 {hits} 次"
                          " · 去重 {duplicates} 条 · 日期过滤 {filtered} 条").format(**self.web))
            lines.append(f"发送给模型的缩略图 {self.pictures} 张")
        if self.display_only:
            lines.append("当前接口仅接受文本，配图只在本地展示，模型未查看图片。")
        for name, ok, ms in self.tools:
            duration = f"{ms} ms" if ms is not None else "耗时计入模型请求"
            lines.append(f"{name}  ·  {'成功' if ok else '失败'}  ·  {duration}")
        return "\n".join(lines)
