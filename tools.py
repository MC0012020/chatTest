"""Read-only local HTTP tools; the model selects names, Python executes."""
import json
from datetime import datetime
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler

BASE_URL = "http://127.0.0.1:18765"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def monitor_get(path):
    request = Request(BASE_URL + path, headers={"X-PcTrafficMonitor-Client": "local"})
    try:
        # Loopback requests must never go through a system proxy or redirect.
        with build_opener(ProxyHandler({}), NoRedirect()).open(request, timeout=3) as response:
            raw = response.read(65537)
        if len(raw) > 65536:
            raise ValueError("oversize response")
        data = json.loads(raw)
        if not isinstance(data, dict) or data.get("ok") is not True:
            raise ValueError("invalid response")
        stamp = datetime.fromisoformat(data["sampled_at"])
        age = (datetime.now().astimezone() - stamp).total_seconds()
        if not -2 <= age <= 5:
            return {"ok": False, "error": "流量快照已过期或时间异常"}
        status = data["status"]
        keys = ("local_ready", "proxy_connected", "proxy_running", "overflow")
        if any(type(status[k]) is not bool for k in keys):
            raise ValueError("invalid status")
        if type(status["lost_events"]) is not int or status["lost_events"] < 0:
            raise ValueError("invalid lost_events")
        result = {"ok": True, "sampled_at": stamp.isoformat(), "date": data["date"],
                  "status": {k: status[k] for k in (*keys, "lost_events")}}
        if path == "/api/traffic":
            result["traffic"] = {}
            for key in ("proxy", "direct", "unknown"):
                item = data["traffic"][key]
                down, up = item["today_download_bytes"], item["today_upload_bytes"]
                if any(type(v) is not int or v < 0 for v in (down, up)):
                    raise ValueError("invalid counters")
                result["traffic"][key] = {"today_download_bytes": down,
                    "today_upload_bytes": up, "rate": validate_rate(item["rate"])}
        elif path == "/api/processes":
            rows = data["processes"]
            if not isinstance(rows, list) or len(rows) > 20:
                raise ValueError("invalid processes")
            result["processes"] = []
            for row in rows:
                name = row["name"]
                if not isinstance(name, str):
                    raise ValueError("invalid name")
                name = name.replace("\\", "/").rsplit("/", 1)[-1]
                result["processes"].append({"name": name, **validate_rate(row)})
        return result
    except HTTPError as exc:
        if exc.code == 503:
            return {"ok": False, "error": "流量软件尚未采集或快照已过期"}
        return {"ok": False, "error": f"流量接口 HTTP {exc.code}"}
    except (URLError, OSError, TimeoutError):
        return {"ok": False, "error": "无法连接流量软件，请运行 V3.13.23 或更新版本"}
    except (ValueError, KeyError, TypeError, OverflowError):
        return {"ok": False, "error": "流量接口数据格式异常"}


def validate_rate(rate):
    if rate is None:
        return None
    result = {k: rate[k] for k in ("download_bps", "upload_bps")}
    if any(type(v) not in (int, float) or not 0 <= v < float("inf") for v in result.values()):
        raise ValueError("invalid rate")
    return result


def get_daily_traffic():
    result = monitor_get("/api/traffic")
    if result["ok"]:
        traffic = result.pop("traffic")
        result["unit"] = "bytes"
        for key, item in traffic.items():
            down, up = item["today_download_bytes"], item["today_upload_bytes"]
            result[key] = {"download": down, "upload": up, "total": down + up}
        result["total"] = sum(result[k]["total"] for k in traffic)
    return result


def get_live_traffic():
    result = monitor_get("/api/traffic")
    if result["ok"]:
        result["unit"] = "bytes/second"
        result["traffic"] = {k: v["rate"] for k, v in result["traffic"].items()}
    return result


def get_top_processes():
    result = monitor_get("/api/processes")
    if result["ok"]:
        result["unit"] = "bytes/second"
    return result


def get_monitor_status():
    return monitor_get("/api/status")


def get_local_time():
    return {"ok": True, "local_time": datetime.now().astimezone().isoformat()}


def schema(name, description):
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
    }}


REGISTRY = {
    "get_daily_traffic": (schema("get_daily_traffic", "查询今日累计代理、直连、未归类上传下载字节数，不用于查询实时网速"), get_daily_traffic),
    "get_live_traffic": (schema("get_live_traffic", "查询当前采样的代理、直连、未归类上下行网速，单位字节/秒，null 表示不可用"), get_live_traffic),
    "get_top_processes": (schema("get_top_processes", "查询当前采样期流量速率排名前20的程序名称及上下行速率，不是今日累计排名"), get_top_processes),
    "get_monitor_status": (schema("get_monitor_status", "查询ETW采集、Clash/Mihomo运行与接口连接、丢失事件及容量超限状态"), get_monitor_status),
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
