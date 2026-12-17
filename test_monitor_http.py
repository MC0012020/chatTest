import json
import threading
import unittest
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch
import tools


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.headers.get("X-PcTrafficMonitor-Client") != "local":
            self.send_error(403)
            return
        if self.server.code != 200:
            self.send_response(self.server.code)
            self.send_header("Location", "/api/status")
            self.end_headers()
            return
        stamp = datetime.now().astimezone() - timedelta(seconds=self.server.age)
        data = {"ok": True, "sampled_at": stamp.isoformat(), "date": stamp.date().isoformat(),
                "status": {"local_ready": True, "proxy_connected": True, "proxy_running": True,
                           "lost_events": 0, "overflow": False}}
        if self.path == "/api/traffic":
            data["traffic"] = {k: {"today_download_bytes": 10, "today_upload_bytes": 2,
                "rate": None if k == "unknown" else {"download_bps": 100, "upload_bps": 5}}
                for k in ("proxy", "direct", "unknown")}
        elif self.path.startswith("/api/processes/history?"):
            self.server.path = self.path
            data.update(start=data["date"], end=data["date"], sampled_dates=[data["date"]],
                        samples=1, first_sample=data["sampled_at"], last_sample=data["sampled_at"],
                        unattributed_bytes=4, processes=[dict(name="C:/test/a.exe", download_bytes=30,
                                                            upload_bytes=20, target="private")])
        elif self.path == "/api/processes":
            data["processes"] = [{"name": "C:\\Users\\app.exe", "download_bps": 100, "upload_bps": 5,
                                   "target": "private"}]
        body = json.dumps(data).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class HTTPTests(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.code = 200
        self.server.age = 0
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.patcher = patch.object(tools, "BASE_URL", f"http://127.0.0.1:{self.server.server_port}")
        self.patcher.start()

    def tearDown(self):
        self.patcher.stop()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def test_history(self):
        today = datetime.now().date()
        result = tools.execute("get_process_history", '{"days":7}')
        self.assertEqual(self.server.path, f"/api/processes/history?start={today-timedelta(days=6)}&end={today}")
        self.assertEqual(result["processes"], [dict(name="a.exe", download=30, upload=20, total=50)])
        timed = tools.execute("get_process_history", '{"start_time":"10:00","end_time":"12:00"}')
        self.assertEqual(timed["end_time_exclusive"], "12:00")
        self.assertTrue(self.server.path.endswith("&from=10:00&to=12:00"))
        self.assertFalse(tools.get_process_history(start_time="10:00", end_time="09:00")["ok"])
        self.assertFalse(tools.get_process_history(start_time="10:00&x", end_time="12:00")["ok"])
        for args in ('{"days":91}', '{"days":true}', '{"start":"bad"}', '{"pid":3}'):
            self.assertFalse(tools.execute("get_process_history", args)["ok"])
        self.server.code = 404
        self.assertIn("程序累计接口不可用", tools.get_process_history()["error"])

    def test_all_tools(self):
        self.assertEqual(tools.get_daily_traffic()["total"], 36)
        live = tools.get_live_traffic()
        self.assertEqual(live["traffic"]["proxy"]["download_bps"], 100)
        self.assertIsNone(live["traffic"]["unknown"])
        self.assertEqual(tools.get_top_processes()["processes"], [{"name": "app.exe", "download_bps": 100, "upload_bps": 5}])
        self.assertTrue(tools.get_monitor_status()["status"]["proxy_connected"])
        self.assertTrue(tools.execute("get_local_time", "{}")["ok"])
        self.assertFalse(tools.execute("shell", "{}")["ok"])

    def test_unavailable(self):
        self.server.code = 503
        self.assertFalse(tools.get_daily_traffic()["ok"])
        self.server.code = 302
        self.assertFalse(tools.get_monitor_status()["ok"])
        self.server.code = 200
        self.server.age = 10
        self.assertFalse(tools.get_live_traffic()["ok"])
