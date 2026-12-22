#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
云岭非遗 · 滇韵智灵多模态民族文化交互机器人 v2.0
极简零依赖本地运行服务（仅使用 Python 3 标准库，无需 pip install）

v2.0 新增能力：
1. /api/chat_stream：SSE 流式多模态大模型转发（支持摄像头画面 image_url + 多轮对话），首句 1 秒内开说；
2. 视觉模型自动降级保护：若填入纯文本模型(如 deepseek-chat)不支持图片，自动剥离图片重试，现场零报错；
3. /api/postcard：保存观众现场拍摄的「AR民族头饰 + AI祝福」非遗数字明信片到 postcards/ 目录；
4. 保留 /api/health、/api/config、/api/recording、/api/log、/api/chat 全部能力。
"""

import base64
import csv
import datetime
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
POSTCARDS_DIR = os.path.join(BASE_DIR, "postcards")
LOG_CSV_PATH = os.path.join(BASE_DIR, "experiment_logs.csv")

SAFE_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")


def ensure_dirs():
    os.makedirs(RECORDINGS_DIR, exist_ok=True)
    os.makedirs(POSTCARDS_DIR, exist_ok=True)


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


def strip_images_from_messages(messages):
    """将多模态 messages 降级为纯文本 messages，兼容不支持视觉的大模型。"""
    cleaned = []
    has_image = False
    for m in messages:
        role = m.get("role", "user")
        content = m.get("content", "")
        if isinstance(content, list):
            texts = []
            for part in content:
                if isinstance(part, dict):
                    if part.get("type") == "text":
                        texts.append(str(part.get("text", "")))
                    elif part.get("type") == "image_url":
                        has_image = True
            cleaned.append({"role": role, "content": "\n".join(texts).strip() or "你好"})
        else:
            cleaned.append({"role": role, "content": str(content)})
    return cleaned, has_image


def build_llm_request(base_url, api_key, model, messages, stream=False, max_tokens=360):
    endpoint = base_url.rstrip("/") + "/chat/completions"
    payload = json.dumps({
        "model": model,
        "messages": messages,
        "temperature": 0.72,
        "max_tokens": max_tokens,
        "stream": stream,
    }).encode("utf-8")
    return urllib.request.Request(
        endpoint,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
            "User-Agent": "YunnanHeritageRobot/2.0",
        },
        method="POST",
    )


class HeritageRobotHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=BASE_DIR, **kwargs)

    def log_message(self, fmt, *args):
        sys.stdout.write("[滇韵智灵 v2.0] " + (fmt % args) + "\n")
        sys.stdout.flush()

    def _send_json(self, code, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self, max_bytes=16 * 1024 * 1024):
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
                "version": "2.0",
                "service": "yunnan-heritage-robot",
                "config": load_config(),
                "recordings": list_recordings(),
            })
            return
        if self.path in ("/", ""):
            self.path = "/index.html"
        super().do_GET()

    def _handle_chat_stream(self, data):
        base_url = str(data.get("baseUrl", "")).strip().rstrip("/")
        api_key = str(data.get("apiKey", "")).strip()
        model = str(data.get("model", "glm-4v-flash")).strip()
        messages = data.get("messages", [])
        if not (base_url.startswith("http://") or base_url.startswith("https://")) or not api_key:
            self._send_json(400, {"ok": False, "error": "缺少有效的 API Base URL 或 API Key"})
            return

        req = build_llm_request(base_url, api_key, model, messages, stream=True)
        resp = None
        vision_fallback = False
        try:
            resp = urllib.request.urlopen(req, timeout=18)
        except urllib.error.HTTPError as he:
            # 若视觉模型参数被纯文本模型拒绝，自动去掉图像重试一次
            cleaned, had_img = strip_images_from_messages(messages)
            if had_img and he.code in (400, 404, 422):
                try:
                    req2 = build_llm_request(base_url, api_key, model, cleaned, stream=True)
                    resp = urllib.request.urlopen(req2, timeout=18)
                    vision_fallback = True
                except Exception as exc2:
                    self._send_json(502, {"ok": False, "error": f"上游降级重试失败: {exc2}"})
                    return
            else:
                detail = he.read().decode("utf-8", errors="ignore")[:240]
                self._send_json(502, {"ok": False, "error": f"上游模型返回 {he.code}: {detail}"})
                return
        except Exception as exc:
            self._send_json(502, {"ok": False, "error": f"上游连接失败: {exc}"})
            return

        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()

        if vision_fallback:
            meta_evt = 'data: ' + json.dumps({"meta": {"visionFallback": True}}) + "\n\n"
            self.wfile.write(meta_evt.encode("utf-8"))
            self.wfile.flush()

        try:
            while True:
                line = resp.readline()
                if not line:
                    break
                text = line.decode("utf-8", errors="ignore").strip()
                if not text:
                    continue
                if text.startswith("data:"):
                    self.wfile.write((text + "\n\n").encode("utf-8"))
                    self.wfile.flush()
                    if text == "data: [DONE]":
                        break
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            try:
                resp.close()
            except Exception:
                pass

    def _handle_chat_sync(self, data):
        base_url = str(data.get("baseUrl", "")).strip().rstrip("/")
        api_key = str(data.get("apiKey", "")).strip()
        model = str(data.get("model", "glm-4v-flash")).strip()
        messages = data.get("messages", [])
        if not (base_url.startswith("http://") or base_url.startswith("https://")) or not api_key:
            self._send_json(400, {"ok": False, "error": "缺少有效的 API Base URL 或 API Key"})
            return

        vision_fallback = False
        try:
            req = build_llm_request(base_url, api_key, model, messages, stream=False)
            with urllib.request.urlopen(req, timeout=18) as resp:
                body = json.loads(resp.read().decode("utf-8"))
                reply = body["choices"][0]["message"]["content"]
                self._send_json(200, {"ok": True, "reply": reply, "visionFallback": False})
                return
        except urllib.error.HTTPError as he:
            cleaned, had_img = strip_images_from_messages(messages)
            if had_img and he.code in (400, 404, 422):
                try:
                    req2 = build_llm_request(base_url, api_key, model, cleaned, stream=False)
                    with urllib.request.urlopen(req2, timeout=18) as resp2:
                        body2 = json.loads(resp2.read().decode("utf-8"))
                        reply2 = body2["choices"][0]["message"]["content"]
                        vision_fallback = True
                        self._send_json(200, {"ok": True, "reply": reply2, "visionFallback": vision_fallback})
                        return
                except Exception as exc2:
                    self._send_json(502, {"ok": False, "error": f"上游降级重试失败: {exc2}"})
                    return
            detail = he.read().decode("utf-8", errors="ignore")[:240]
            self._send_json(502, {"ok": False, "error": f"上游模型返回 {he.code}: {detail}"})
        except Exception as exc:
            self._send_json(502, {"ok": False, "error": f"上游连接失败: {exc}"})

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

        if self.path == "/api/postcard":
            data, err = self._read_json_body(max_bytes=8 * 1024 * 1024)
            if err or not isinstance(data, dict):
                self._send_json(400, {"ok": False, "error": err or "明信片数据错误"})
                return
            data_url = str(data.get("dataUrl", ""))
            ethnic = re.sub(r"[^a-zA-Z0-9_-]", "", str(data.get("ethnic", "yunnan")))[:20] or "yunnan"
            if not data_url.startswith("data:image/png;base64,"):
                self._send_json(400, {"ok": False, "error": "仅支持 PNG 明信片格式"})
                return
            try:
                ensure_dirs()
                b64_part = data_url.split(",", 1)[1]
                ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
                fname = f"postcard_{ethnic}_{ts}.png"
                target = os.path.join(POSTCARDS_DIR, fname)
                with open(target, "wb") as f:
                    f.write(base64.b64decode(b64_part))
                self._send_json(200, {"ok": True, "url": f"/postcards/{fname}", "filename": fname})
            except Exception as exc:
                self._send_json(500, {"ok": False, "error": str(exc)})
            return

        if self.path == "/api/chat_stream":
            data, err = self._read_json_body(max_bytes=4 * 1024 * 1024)
            if err or not isinstance(data, dict):
                self._send_json(400, {"ok": False, "error": err or "请求参数错误"})
                return
            self._handle_chat_stream(data)
            return

        if self.path == "/api/chat":
            data, err = self._read_json_body(max_bytes=4 * 1024 * 1024)
            if err or not isinstance(data, dict):
                self._send_json(400, {"ok": False, "error": err or "请求参数错误"})
                return
            self._handle_chat_sync(data)
            return

        self._send_json(404, {"ok": False, "error": "未知接口"})


def main():
    port = 8765
    if len(sys.argv) > 1 and sys.argv[1].isdigit():
        port = int(sys.argv[1])
    ensure_dirs()
    server = ThreadingHTTPServer(("127.0.0.1", port), HeritageRobotHandler)
    print("============================================================")
    print("  云岭非遗 · 滇韵智灵多模态视觉对话机器人 v2.0 已启动")
    print(f"  触屏交互地址: http://127.0.0.1:{port}/")
    print("  推荐浏览器: Windows 自带 Microsoft Edge（中文语音最稳）")
    print("  提示: 拖至外接触摸屏后按 F11 全屏，开启实时自由对话")
    print("============================================================")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n服务已安全退出。")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
