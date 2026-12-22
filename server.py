#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
云岭非遗 · 滇韵智灵多模态民族文化交互机器人
极简零依赖本地运行服务（仅使用 Python 3 标准库，无需 pip install）

功能：
1. 提供 http://127.0.0.1:8765 本地安全上下文，免除浏览器摄像头/麦克风权限受限问题；
2. 提供 /api/chat 大模型 API 代理，解决前端直连 DeepSeek/通义千问等接口的 CORS 跨域问题；
3. 本地持久化保存 AI 配置(config.json)、少数民族真人原声(recordings/) 与实验日志(experiment_logs.csv)。
"""

import base64
import csv
import json
import os
import re
import sys
import urllib.error
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")
RECORDINGS_DIR = os.path.join(BASE_DIR, "recordings")
LOG_CSV_PATH = os.path.join(BASE_DIR, "experiment_logs.csv")

SAFE_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")


def ensure_dirs():
    os.makedirs(RECORDINGS_DIR, exist_ok=True)


def load_config():
    if not os.path.exists(CONFIG_PATH):
        return {}
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def list_recordings():
    ensure_dirs()
    result = {}
    for fname in os.listdir(RECORDINGS_DIR):
        stem, ext = os.path.splitext(fname)
        if ext.lower() in {".webm", ".mp3", ".wav", ".ogg", ".m4a"} and SAFE_ID_RE.match(stem):
            result[stem] = f"/recordings/{fname}"
    return result


def append_csv_log(item):
    file_exists = os.path.exists(LOG_CSV_PATH)
    with open(LOG_CSV_PATH, "a", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        if not file_exists:
            writer.writerow(["时间", "交互模态", "民族", "触发内容", "响应耗时(ms)", "决策引擎"])
        writer.writerow([
            item.get("time", ""),
            item.get("modality", ""),
            item.get("ethnic", ""),
            item.get("input", ""),
            item.get("latency", ""),
            item.get("engine", ""),
        ])


class HeritageRobotHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=BASE_DIR, **kwargs)

    def log_message(self, fmt, *args):
        # 保持终端输出清爽
        sys.stdout.write("[滇韵智灵] " + (fmt % args) + "\n")
        sys.stdout.flush()

    def _send_json(self, code, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self, max_bytes=12 * 1024 * 1024):
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return None, "无效的 Content-Length"
        if length <= 0 or length > max_bytes:
            return None, "请求体大小超出限制"
        raw = self.rfile.read(length)
        try:
            return json.loads(raw.decode("utf-8")), None
        except Exception:
            return None, "JSON 解析失败"

    def do_GET(self):
        if self.path == "/api/health":
            self._send_json(200, {
                "ok": True,
                "service": "yunnan-heritage-robot",
                "config": load_config(),
                "recordings": list_recordings(),
            })
            return
        if self.path in ("/", ""):
            self.path = "/index.html"
        super().do_GET()

    def do_POST(self):
        if self.path == "/api/config":
            data, err = self._read_json_body(max_bytes=64 * 1024)
            if err or not isinstance(data, dict):
                self._send_json(400, {"ok": False, "error": err or "配置格式错误"})
                return
            with open(CONFIG_PATH, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            self._send_json(200, {"ok": True})
            return

        if self.path == "/api/log":
            data, err = self._read_json_body(max_bytes=64 * 1024)
            if err or not isinstance(data, dict):
                self._send_json(400, {"ok": False, "error": err or "日志格式错误"})
                return
            try:
                append_csv_log(data)
                self._send_json(200, {"ok": True})
            except Exception as exc:
                self._send_json(500, {"ok": False, "error": str(exc)})
            return

        if self.path == "/api/recording":
            data, err = self._read_json_body()
            if err or not isinstance(data, dict):
                self._send_json(400, {"ok": False, "error": err or "音频数据错误"})
                return
            rec_id = str(data.get("id", "")).strip()
            data_url = str(data.get("dataUrl", ""))
            if not SAFE_ID_RE.match(rec_id) or not data_url.startswith("data:audio/"):
                self._send_json(400, {"ok": False, "error": "非法的音频标识或格式"})
                return
            try:
                header, b64_part = data_url.split(",", 1)
                ext = ".webm"
                if "mpeg" in header or "mp3" in header:
                    ext = ".mp3"
                elif "wav" in header:
                    ext = ".wav"
                elif "ogg" in header:
                    ext = ".ogg"
                ensure_dirs()
                # 清理同 ID 旧格式文件
                for old in os.listdir(RECORDINGS_DIR):
                    if os.path.splitext(old)[0] == rec_id:
                        os.remove(os.path.join(RECORDINGS_DIR, old))
                target = os.path.join(RECORDINGS_DIR, rec_id + ext)
                with open(target, "wb") as f:
                    f.write(base64.b64decode(b64_part))
                self._send_json(200, {"ok": True, "url": f"/recordings/{rec_id}{ext}"})
            except Exception as exc:
                self._send_json(500, {"ok": False, "error": str(exc)})
            return

        if self.path == "/api/chat":
            data, err = self._read_json_body(max_bytes=256 * 1024)
            if err or not isinstance(data, dict):
                self._send_json(400, {"ok": False, "error": err or "请求参数错误"})
                return
            base_url = str(data.get("baseUrl", "")).strip().rstrip("/")
            api_key = str(data.get("apiKey", "")).strip()
            model = str(data.get("model", "deepseek-chat")).strip()
            messages = data.get("messages", [])
            if not (base_url.startswith("http://") or base_url.startswith("https://")) or not api_key:
                self._send_json(400, {"ok": False, "error": "缺少有效的 API Base URL 或 API Key"})
                return

            endpoint = base_url + "/chat/completions"
            payload = json.dumps({
                "model": model,
                "messages": messages,
                "temperature": 0.7,
                "max_tokens": 420,
            }).encode("utf-8")

            req = urllib.request.Request(
                endpoint,
                data=payload,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {api_key}",
                    "User-Agent": "YunnanHeritageRobot/1.0",
                },
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=14) as resp:
                    body = json.loads(resp.read().decode("utf-8"))
                    reply = body["choices"][0]["message"]["content"]
                    self._send_json(200, {"ok": True, "reply": reply})
            except urllib.error.HTTPError as he:
                detail = he.read().decode("utf-8", errors="ignore")[:240]
                self._send_json(502, {"ok": False, "error": f"上游模型返回 {he.code}: {detail}"})
            except Exception as exc:
                self._send_json(502, {"ok": False, "error": f"上游连接失败: {exc}"})
            return

        self._send_json(404, {"ok": False, "error": "未知接口"})


def main():
    port = 8765
    if len(sys.argv) > 1 and sys.argv[1].isdigit():
        port = int(sys.argv[1])
    ensure_dirs()
    server = ThreadingHTTPServer(("127.0.0.1", port), HeritageRobotHandler)
    print("============================================================")
    print("  云岭非遗 · 滇韵智灵多模态民族文化交互机器人已启动")
    print(f"  触屏交互地址: http://127.0.0.1:{port}/")
    print("  提示: 将浏览器窗口拖至外接触摸屏后按 F11 即可全屏展示")
    print("============================================================")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n服务已安全退出。")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
