"""Read-only local HTTP tools; the model selects names, Python executes."""
import json
import time
from datetime import datetime
from api_config import (DEEPSEEK_SEARCH, SEARCH_PRESETS, SearchConfig, validate_url,
                        SEARCH_DEEPSEEK_NATIVE, SEARCH_DEEPSEEK_API, SEARCH_TAVILY)
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler
from diagnostics import logger

BASE_URL = "http://127.0.0.1:18765"
SEARCH_URL = DEEPSEEK_SEARCH


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def monitor_get(path):
    request = Request(BASE_URL + path, headers={"X-PcTrafficMonitor-Client": "local"})
    started = time.monotonic()
    logger.info("monitor request started path=%s", path)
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
            logger.warning("monitor request failed path=%s reason=stale_snapshot elapsed_ms=%d",
                           path, int((time.monotonic() - started) * 1000))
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
        logger.info("monitor request completed path=%s elapsed_ms=%d",
                    path, int((time.monotonic() - started) * 1000))
        return result
    except HTTPError as exc:
        logger.warning("monitor request failed path=%s http_status=%d elapsed_ms=%d",
                       path, exc.code, int((time.monotonic() - started) * 1000))
        if exc.code == 503:
            return {"ok": False, "error": "流量软件尚未采集或快照已过期"}
        return {"ok": False, "error": f"流量接口 HTTP {exc.code}"}
    except (URLError, OSError, TimeoutError) as exc:
        logger.warning("monitor request failed path=%s error_type=%s elapsed_ms=%d",
                       path, type(exc).__name__, int((time.monotonic() - started) * 1000))
        return {"ok": False, "error": "无法连接流量软件，请运行 V3.13.23 或更新版本"}
    except (ValueError, KeyError, TypeError, OverflowError) as exc:
        logger.warning("monitor request failed path=%s error_type=%s elapsed_ms=%d",
                       path, type(exc).__name__, int((time.monotonic() - started) * 1000))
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


def web_search(query, *, api_key=None, endpoint=SEARCH_URL, protocol=SEARCH_DEEPSEEK_API):
    """Search public webpages using the independently configured credential."""
    if not isinstance(query, str) or not 1 <= len(query.strip()) <= 128:
        return {"ok": False, "error": "搜索词必须为1至128个字符"}
    if not api_key:
        return {"ok": False, "error": "缺少独立搜索 API Key"}
    if api_key in query:
        return {"ok": False, "error": "搜索词不能包含密钥"}
    try:
        endpoint = validate_url(endpoint)
        if protocol not in SEARCH_PRESETS:
            raise ValueError("不支持的搜索协议")
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    if protocol == SEARCH_DEEPSEEK_NATIVE:
        return {"ok": False, "error": "内置搜索由 DeepSeek 模型 API 直接执行"}
    if protocol == SEARCH_TAVILY:
        payload = {"query": query.strip(), "max_results": 5, "search_depth": "basic",
                   "include_answer": False, "include_raw_content": False}
    else:
        payload = {"query": query.strip(), "count": 5, "need_content": False}
    request = Request(endpoint, method="POST",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Authorization": "Bearer " + api_key, "Content-Type": "application/json"})
    started = time.monotonic()
    logger.info("search started backend=%s", protocol)
    try:
        with build_opener(NoRedirect()).open(request, timeout=30) as response:
            raw = response.read(262145)
        if len(raw) > 262144:
            raise ValueError("oversize search response")
        rows = json.loads(raw)["results"]
        if not isinstance(rows, list):
            raise ValueError("invalid results")
        results = []
        for row in rows[:5]:
            if not isinstance(row, dict):
                raise ValueError("invalid result")
            if not all(isinstance(row.get(k), str) for k in ("title", "url")):
                raise ValueError("invalid source")
            if not row["url"].startswith(("https://", "http://")):
                continue
            item = {k: row[k][:limit] for k, limit in (("title", 300), ("url", 2048), ("summary", 1200), ("snippet", 400), ("date", 64)) if isinstance(row.get(k), str)}
            if protocol == SEARCH_TAVILY and isinstance(row.get("content"), str):
                item["summary"] = row["content"][:1200]
            results.append(item)
        logger.info("search completed backend=%s result_count=%d elapsed_ms=%d",
                    protocol, len(results), int((time.monotonic() - started) * 1000))
        return {"ok": True, "query": query.strip(), "results": results}
    except HTTPError as exc:
        logger.warning("search failed backend=%s http_status=%d elapsed_ms=%d",
                       protocol, exc.code, int((time.monotonic() - started) * 1000))
        return {"ok": False, "error": f"搜索接口 HTTP {exc.code}"}
    except (URLError, OSError, TimeoutError) as exc:
        logger.warning("search failed backend=%s error_type=%s elapsed_ms=%d",
                       protocol, type(exc).__name__, int((time.monotonic() - started) * 1000))
        return {"ok": False, "error": "搜索接口连接失败或超时"}
    except (ValueError, KeyError, TypeError) as exc:
        logger.warning("search failed backend=%s error_type=%s elapsed_ms=%d",
                       protocol, type(exc).__name__, int((time.monotonic() - started) * 1000))
        return {"ok": False, "error": "搜索接口数据格式异常"}


def schema(name, description):
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
    }}


REGISTRY = {
    "web_search": ({"type": "function", "function": {
        "name": "web_search", "description": "调用配置中选定的外部网页搜索服务，返回搜索摘要及链接。适合查询实时公开信息；不用于本地数据或简单常识，不传私有数据或密钥。",
        "parameters": {"type": "object", "properties": {"query": {"type": "string", "minLength": 1, "maxLength": 128, "description": "具体搜索词，必要时包含城市和日期"}}, "required": ["query"], "additionalProperties": False},
    }}, web_search),
    "get_daily_traffic": (schema("get_daily_traffic", "查询今日累计代理、直连、未归类上传下载字节数，不用于查询实时网速"), get_daily_traffic),
    "get_live_traffic": (schema("get_live_traffic", "查询当前采样的代理、直连、未归类上下行网速，单位字节/秒，null 表示不可用"), get_live_traffic),
    "get_top_processes": (schema("get_top_processes", "查询当前采样期流量速率排名前20的程序名称及上下行速率，不是今日累计排名"), get_top_processes),
    "get_monitor_status": (schema("get_monitor_status", "查询ETW采集、Clash/Mihomo运行与接口连接、丢失事件及容量超限状态"), get_monitor_status),
    "get_local_time": (schema("get_local_time", "读取电脑当前本地日期时间及UTC偏移"), get_local_time),
}


def schemas(search_config=None):
    config = search_config or SearchConfig()
    result = [entry[0] for name, entry in REGISTRY.items() if config.enabled(name)]
    if config.protocol == SEARCH_DEEPSEEK_NATIVE:
        result.append({"type": "deepseek_web_search"})
    return result


def execute(name, arguments, *, api_key=None, search_config=None):
    if not isinstance(name, str) or name not in REGISTRY:
        return {"ok": False, "error": "工具不在白名单"}
    try:
        args = json.loads(arguments)
        if type(args) is not dict:
            return {"ok": False, "error": "参数必须为JSON对象"}
    except (ValueError, TypeError):
        return {"ok": False, "error": "参数不是有效JSON对象"}
    if name == "web_search":
        if set(args) != {"query"}:
            return {"ok": False, "error": "搜索工具仅接受query参数"}
        if search_config is None:
            # Explicit legacy direct calls only; Agent always supplies its config.
            return REGISTRY[name][1](args["query"], api_key=api_key)
        if not search_config.enabled(name):
            return {"ok": False, "error": "搜索工具未配置"}
        query = args["query"]
        if isinstance(query, str) and any(k and k in query for k in
                (api_key, search_config.api_key)):
            return {"ok": False, "error": "搜索词不能包含密钥"}
        return web_search(query, api_key=search_config.api_key,
                          endpoint=search_config.endpoint, protocol=search_config.protocol)
    if args:
        return {"ok": False, "error": "该工具不接受参数"}
    return REGISTRY[name][1]()
