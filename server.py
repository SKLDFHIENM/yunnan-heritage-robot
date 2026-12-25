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

import asyncio
import base64
import csv
import datetime
import hashlib
import json
import os
import queue
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

# ================= v5.0 前后台实时遥控总线（极轻量 SSE 广播） =================
_CTRL_LOCK = threading.Lock()
_CTRL_SUBSCRIBERS = []
_KIOSK_STATE = {
    "view": "ip",
    "ethnic": "bai",
    "baiStyle": "male",
    "camActive": False,
    "liveChat": False,
    "speaking": False,
    "fps": 0,
    "faceDetected": False,
    "smilePct": 0,
    "showMesh": False,
    "arScale": 1.0,
    "updatedAt": 0,
}


def broadcast_control(payload):
    with _CTRL_LOCK:
        dead = []
        delivered = 0
        for q in _CTRL_SUBSCRIBERS:
            try:
                q.put_nowait(payload)
                delivered += 1
            except queue.Full:
                dead.append(q)
        for q in dead:
            if q in _CTRL_SUBSCRIBERS:
                _CTRL_SUBSCRIBERS.remove(q)
        return delivered


def read_recent_logs(limit=60):
    if not os.path.isfile(LOG_CSV_PATH):
        return []
    rows = []
    try:
        with open(LOG_CSV_PATH, "r", encoding="utf-8-sig", newline="") as f:
            reader = csv.reader(f)
            header = next(reader, None)
            for r in reader:
                if len(r) >= 6:
                    rows.append({
                        "time": r[0], "modality": r[1], "ethnic": r[2],
                        "input": r[3], "latency": r[4], "engine": r[5],
                    })
    except Exception:
        return []
    return list(reversed(rows[-limit:]))

try:
    import edge_tts
    HAS_EDGE_TTS = True
except Exception:
    edge_tts = None
    HAS_EDGE_TTS = False

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")
RECORDINGS_DIR = os.path.join(BASE_DIR, "recordings")
POSTCARDS_DIR = os.path.join(BASE_DIR, "postcards")
TTS_CACHE_DIR = os.path.join(BASE_DIR, "tts_cache")
LOG_CSV_PATH = os.path.join(BASE_DIR, "experiment_logs.csv")

SAFE_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")

VOICE_PROFILES = {
    "zh-yunxia": {
        "voice": "zh-CN-YunxiaNeural",
        "chat": ("-4%", "+8Hz"),
        "happy": ("+1%", "+12Hz"),
        "story": ("-5%", "+6Hz"),
    },
    "zh-yunxia-raw": {
        "voice": "zh-CN-YunxiaNeural",
        "chat": ("+0%", "+0Hz"),
        "happy": ("+3%", "+4Hz"),
        "story": ("-2%", "+0Hz"),
    },
    "zh-kid-girl": {
        "voice": "zh-CN-XiaoyiNeural",
        "chat": ("-2%", "+18Hz"),
        "happy": ("+2%", "+22Hz"),
        "story": ("-3%", "+15Hz"),
    },
    "zh-xiaoyi": {
        "voice": "zh-CN-XiaoyiNeural",
        "chat": ("+3%", "+2Hz"),
        "happy": ("+7%", "+4Hz"),
        "story": ("+0%", "+0Hz"),
    },
    "zh-xiaoxiao": {
        "voice": "zh-CN-XiaoxiaoNeural",
        "chat": ("+0%", "+0Hz"),
        "happy": ("+4%", "+2Hz"),
        "story": ("-2%", "+0Hz"),
    },
    "zh-yunxi": {
        "voice": "zh-CN-YunxiNeural",
        "chat": ("+2%", "+0Hz"),
        "happy": ("+5%", "+2Hz"),
        "story": ("+0%", "+0Hz"),
    },
}

LANG_VOICE_MAP = {
    "en": "en-US-AriaNeural",
    "th": "th-TH-PremwadeeNeural",
    "vi": "vi-VN-HoaiMyNeural",
    "my": "my-MM-NilarNeural",
}


def ensure_dirs():
    os.makedirs(RECORDINGS_DIR, exist_ok=True)
    os.makedirs(POSTCARDS_DIR, exist_ok=True)
    os.makedirs(TTS_CACHE_DIR, exist_ok=True)


def synth_neural_tts_mp3(text, lang="zh-CN", voice_pref="zh-yunxia", mood="chat"):
    """调用微软 Edge Neural TTS 生成真人级呆萌童声/多语自然 MP3，并做磁盘 MD5 缓存。"""
    if not HAS_EDGE_TTS:
        return None, "edge_tts 未安装"
    clean = re.sub(r"[\r\n]+", "，", str(text or "")).strip()
    clean = re.sub(r"[*#`_<>【】\[\]]+", "", clean)[:600]
    if not clean:
        return None, "文本为空"

    lang_l = str(lang or "zh-CN").lower()
    if lang_l.startswith("th"):
        voice, rate, pitch = LANG_VOICE_MAP["th"], "+0%", "+0Hz"
    elif lang_l.startswith("vi"):
        voice, rate, pitch = LANG_VOICE_MAP["vi"], "+0%", "+0Hz"
    elif lang_l.startswith("my"):
        voice, rate, pitch = LANG_VOICE_MAP["my"], "+0%", "+0Hz"
    elif lang_l.startswith("en"):
        voice, rate, pitch = LANG_VOICE_MAP["en"], "+0%", "+0Hz"
    else:
        prof = VOICE_PROFILES.get(voice_pref) or VOICE_PROFILES["zh-yunxia"]
        voice = prof["voice"]
        mood_key = mood if mood in ("chat", "happy", "story") else "chat"
        rate, pitch = prof[mood_key]

    key = hashlib.md5(f"{voice}|{rate}|{pitch}|{clean}".encode("utf-8")).hexdigest()
    ensure_dirs()
    out_path = os.path.join(TTS_CACHE_DIR, f"{key}.mp3")
    if os.path.isfile(out_path) and os.path.getsize(out_path) > 512:
        with open(out_path, "rb") as f:
            return f.read(), None

    tmp_path = out_path + f".{os.getpid()}.tmp"
    async def _run(r_arg, p_arg):
        comm = edge_tts.Communicate(clean, voice=voice, rate=r_arg, pitch=p_arg)
        await comm.save(tmp_path)

    for r_arg, p_arg in ((rate, pitch), ("+0%", "+0Hz")):
        try:
            asyncio.run(_run(r_arg, p_arg))
            if os.path.isfile(tmp_path) and os.path.getsize(tmp_path) > 512:
                os.replace(tmp_path, out_path)
                with open(out_path, "rb") as f:
                    return f.read(), None
        except Exception as exc:
            last_err = str(exc)
            if os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass
    return None, last_err if "last_err" in locals() else "合成失败"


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
            result[stem] = f"recordings/{fname}"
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
    extensions_map = {
        **SimpleHTTPRequestHandler.extensions_map,
        ".mjs": "application/javascript; charset=utf-8",
        ".js": "application/javascript; charset=utf-8",
        ".wasm": "application/wasm",
        ".task": "application/octet-stream",
        ".json": "application/json; charset=utf-8",
    }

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
            with _CTRL_LOCK:
                online_kiosks = len(_CTRL_SUBSCRIBERS)
            self._send_json(200, {
                "ok": True,
                "version": "5.1",
                "neural_tts": HAS_EDGE_TTS,
                "default_voice": "zh-yunxia",
                "online_kiosks": online_kiosks,
                "service": "yunnan-heritage-robot",
                "config": load_config(),
                "recordings": list_recordings(),
            })
            return
        if self.path == "/api/kiosk/state":
            with _CTRL_LOCK:
                st = dict(_KIOSK_STATE)
                st["online_clients"] = len(_CTRL_SUBSCRIBERS)
            self._send_json(200, {"ok": True, "state": st})
            return
        if self.path == "/api/logs":
            self._send_json(200, {"ok": True, "logs": read_recent_logs(60)})
            return
        if self.path == "/api/logs/csv":
            if os.path.isfile(LOG_CSV_PATH):
                with open(LOG_CSV_PATH, "rb") as f:
                    data = f.read()
            else:
                data = "\ufeff时间,交互模态,民族,触发内容,响应耗时(ms),决策引擎\n".encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/csv; charset=utf-8")
            self.send_header("Content-Disposition", "attachment; filename=experiment_logs.csv")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        if self.path == "/api/control/stream":
            q = queue.Queue(maxsize=32)
            with _CTRL_LOCK:
                if len(_CTRL_SUBSCRIBERS) >= 12:
                    _CTRL_SUBSCRIBERS.pop(0)
                _CTRL_SUBSCRIBERS.append(q)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()
            try:
                init_evt = "data: " + json.dumps({"cmd": "connected", "ts": time.time()}, ensure_ascii=False) + "\n\n"
                self.wfile.write(init_evt.encode("utf-8"))
                self.wfile.flush()
                while True:
                    try:
                        evt = q.get(timeout=15)
                        msg = "data: " + json.dumps(evt, ensure_ascii=False) + "\n\n"
                        self.wfile.write(msg.encode("utf-8"))
                        self.wfile.flush()
                    except queue.Empty:
                        self.wfile.write(b": ping\n\n")
                        self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass
            finally:
                with _CTRL_LOCK:
                    if q in _CTRL_SUBSCRIBERS:
                        _CTRL_SUBSCRIBERS.remove(q)
            return
        if self.path in ("/", ""):
            self.path = "/index.html"
        elif self.path in ("/admin", "/admin/"):
            self.path = "/admin.html"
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
            broadcast_control({"cmd": "config_updated", "config": data, "ts": time.time()})
            self._send_json(200, {"ok": True})
            return

        if self.path == "/api/control/cmd":
            data, err = self._read_json_body(max_bytes=64 * 1024)
            if err or not isinstance(data, dict) or not data.get("cmd"):
                self._send_json(400, {"ok": False, "error": err or "缺少 cmd 参数"})
                return
            data["ts"] = time.time()
            n = broadcast_control(data)
            self._send_json(200, {"ok": True, "delivered": n})
            return

        if self.path == "/api/kiosk/state":
            data, err = self._read_json_body(max_bytes=32 * 1024)
            if err or not isinstance(data, dict):
                self._send_json(400, {"ok": False, "error": err or "状态格式错误"})
                return
            with _CTRL_LOCK:
                _KIOSK_STATE.update(data)
                _KIOSK_STATE["updatedAt"] = time.time()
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
                self._send_json(200, {"ok": True, "url": f"recordings/{rec_id}{ext}"})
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
                self._send_json(200, {"ok": True, "url": f"postcards/{fname}", "filename": fname})
            except Exception as exc:
                self._send_json(500, {"ok": False, "error": str(exc)})
            return

        if self.path == "/api/tts":
            data, err = self._read_json_body(max_bytes=64 * 1024)
            if err or not isinstance(data, dict):
                self._send_json(400, {"ok": False, "error": err or "参数错误"})
                return
            audio_bytes, tts_err = synth_neural_tts_mp3(
                text=data.get("text", ""),
                lang=data.get("lang", "zh-CN"),
                voice_pref=data.get("voice") or "zh-yunxia",
                mood=data.get("mood", "chat"),
            )
            if not audio_bytes:
                self._send_json(503, {"ok": False, "error": tts_err or "TTS不可用"})
                return
            self.send_response(200)
            self.send_header("Content-Type", "audio/mpeg")
            self.send_header("Content-Length", str(len(audio_bytes)))
            self.send_header("Cache-Control", "public, max-age=86400")
            self.end_headers()
            self.wfile.write(audio_bytes)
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
    env_port = os.environ.get("PORT", "")
    if env_port.isdigit():
        port = int(env_port)
    if len(sys.argv) > 1 and sys.argv[1].isdigit():
        port = int(sys.argv[1])
    ensure_dirs()
    server = ThreadingHTTPServer(("0.0.0.0", port), HeritageRobotHandler)
    print("============================================================")
    print("  云岭非遗 · 滇韵智灵多模态视觉对话机器人 v2.0 已启动")
    print(f"  触屏交互地址: http://0.0.0.0:{port}/")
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
