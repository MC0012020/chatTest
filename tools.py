"""Read-only tools. The model selects names; Python controls execution."""
import json
import os
import time
from datetime import date, datetime
from pathlib import Path


def ledger_path():
    root = os.environ.get("LOCALAPPDATA")
    if not root:
        raise OSError("LOCALAPPDATA unavailable")
    return Path(root) / "PcTrafficMonitorV31" / "daily.json"


def get_daily_traffic():
    """Read the actual Go Ledger: days[date] = [Proxy, Direct, Unknown]."""
    try:
        path = ledger_path()
        with path.open("rb") as f:
            raw = f.read(65537)
            saved = os.fstat(f.fileno()).st_mtime
        if len(raw) > 65536:
            raise ValueError("oversize ledger")
        today = date.today().isoformat()
        counts = json.loads(raw)["days"].get(today)
        if counts is None:
            return {"ok": False, "error": "今日尚无已保存的流量数据"}
        if not isinstance(counts, list) or len(counts) != 3:
            raise ValueError("invalid counts")
        result = {"ok": True, "date": today, "unit": "bytes",
                  "saved_at": datetime.fromtimestamp(saved).astimezone().isoformat(),
                  "age_seconds": round(max(0, time.time() - saved), 1),
                  "source": "PcTrafficMonitor daily.json; cumulative saved data, not live speed"}
        for key, item in zip(("proxy", "direct", "unknown"), counts):
            down, up = item["Down"], item["Up"]
            if any(type(v) is not int or not 0 <= v < 2**64 for v in (down, up)):
                raise ValueError("invalid byte counter")
            result[key] = {"download": down, "upload": up, "total": down + up}
        result["total"] = sum(result[key]["total"] for key in ("proxy", "direct", "unknown"))
        return result
    except FileNotFoundError:
        return {"ok": False, "error": "未找到流量记录，请先运行 PcTrafficMonitor"}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {"ok": False, "error": "流量记录不可读或格式异常"}


def get_local_time():
    return {"ok": True, "local_time": datetime.now().astimezone().isoformat()}


def schema(name, description):
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
    }}


REGISTRY = {
    "get_daily_traffic": (schema("get_daily_traffic",
        "读取 PcTrafficMonitor 今日已保存的代理、直连、未归类上传下载累计字节数及更新时间。不能查询实时网速或进程。"),
        get_daily_traffic),
    "get_local_time": (schema("get_local_time", "读取电脑当前本地日期时间及UTC偏移"), get_local_time),
}


def schemas():
    return [entry[0] for entry in REGISTRY.values()]


def execute(name, arguments):
    if not isinstance(name, str) or name not in REGISTRY:
        return {"ok": False, "error": "工具不在白名单"}
    try:
        args = json.loads(arguments)
        if type(args) is not dict or args:
            return {"ok": False, "error": "该工具不接受参数"}
    except (ValueError, TypeError):
        return {"ok": False, "error": "参数不是有效JSON对象"}
    return REGISTRY[name][1]()
