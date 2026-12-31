#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
滇韵绿智 v6.2 · 云南非遗数字文旅交互机器人本地运行服务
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
import hmac
import http.cookies
import json
import os
import queue
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

try:
    import rag_engine
    HERITAGE_RAG = rag_engine.YunnanHeritageRAG()
except Exception:
    HERITAGE_RAG = None

try:
    from chassis_controller import chassis_bridge
    CHASSIS_CTRL = chassis_bridge.ChassisController()
except Exception:
    chassis_bridge = None
    CHASSIS_CTRL = None

# ================= v5.5 后台管理员会话鉴权（仅存加盐 SHA-256 哈希，零明文泄露） =================
_ADMIN_PWD_SALT = "yn_heritage_admin_v55:"
DEFAULT_ADMIN_PWD_HASH = "a093966b7dbb5b7ac7bddb9605eb8912632f038cee2d8150f0f6bf3e93caadaf"
_AUTH_LOCK = threading.Lock()
_ADMIN_SESSIONS = {}  # token -> expire_ts
_LOGIN_FAILS = {}     # ip -> (fail_count, lock_until)
_ADMIN_SESSION_TTL = 86400


def hash_admin_pwd(pwd):
    return hashlib.sha256((_ADMIN_PWD_SALT + str(pwd or "")).encode("utf-8")).hexdigest()


def verify_admin_pwd(pwd):
    cand = str(pwd or "").strip()
    if not cand:
        return False
    env_pwd = os.environ.get("ADMIN_PASSWORD", "").strip()
    if env_pwd:
        return hmac.compare_digest(cand, env_pwd)
    cfg = load_config()
    stored_hash = str(cfg.get("adminPasswordHash", "")).strip() or DEFAULT_ADMIN_PWD_HASH
    return hmac.compare_digest(hash_admin_pwd(cand), stored_hash)


def sanitize_public_config(cfg):
    """剥离所有敏感密钥与密码哈希，供未登录的前台 14 寸展屏安全读取。"""
    if not isinstance(cfg, dict):
        return {}
    safe = dict(cfg)
    for k in ("apiKey", "ttsApiKey", "adminPasswordHash", "newAdminPassword"):
        if k in safe:
            safe[k] = ""
    return safe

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
    "planBMode": False,
    "updatedAt": 0,
}
_CLOUD_TTS_COOLDOWN_UNTIL = 0.0
_VOICE_PACK_MTIME = 0.0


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
VOICE_PACK_DIR = os.path.join(BASE_DIR, "assets", "voice_pack")
VOICE_PACK_MANIFEST = os.path.join(VOICE_PACK_DIR, "manifest.json")
LOG_CSV_PATH = os.path.join(BASE_DIR, "experiment_logs.csv")

SAFE_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")

GEMINI_CLI_BIN = shutil.which("cm-gemini-api") or shutil.which("gemini-api")
HAS_GEMINI_TTS = bool(GEMINI_CLI_BIN)
_GEMINI_TTS_LOCK = threading.Lock()
_VOICE_PACK_CACHE = None

# v5.2 电影级零 AI 味大模型语音（Google Gemini 3.8 Flash Native TTS，真呼吸真笑意、零播音腔）
GEMINI_VOICE_PROFILES = {
    "gemini-fairy": {
        "voice": "voice_kdhkd7libb22",
        "fallback_voice": "Puck",
        "chat": "普通话吐字清晰标准。用天真软萌、像动画片里可爱小精灵跟好朋友面对面聊天一样的自然语气，有真实轻快呼吸和淡淡笑意，完全口语化，不要播音腔或AI机械感。",
        "happy": "普通话吐字清晰标准。用特别开心、软萌俏皮、像可爱动画小精灵发现好朋友时的兴奋聊天语气，带轻快笑意和自然呼吸停顿，完全口语化，不要播音腔。",
        "story": "普通话吐字清晰标准。用温柔好奇、娓娓道来、像可爱小精灵给朋友讲奇妙故事的自然口吻，有真实呼吸停顿和亲切感，绝不要播音腔或朗诵腔。",
    },
    "gemini-puck": {
        "voice": "Puck",
        "fallback_voice": "Leda",
        "chat": "普通话吐字清晰标准。用调皮活泼、软萌真诚、像动画小灵童跟朋友面对面说话一样的自然语气，有轻快呼吸和笑意，完全口语化，不要播音腔。",
        "happy": "普通话吐字清晰标准。用开朗俏皮、充满好奇心和笑意的小灵童打招呼语气，自然停顿，像真人现场聊天，毫无AI机械感。",
        "story": "普通话吐字清晰标准。用生动有趣、绘声绘色的自然少年小灵童讲故事语气，像朋友聊天一样娓娓道来，不要播音腔。",
    },
    "gemini-zephyr": {
        "voice": "Zephyr",
        "fallback_voice": "Leda",
        "chat": "普通话吐字清晰标准。用呆萌软糯、温柔好奇、像毛绒萌宠小精灵悄悄跟朋友说话一样的自然语气，有真实轻柔呼吸停顿，完全不像AI。",
        "happy": "普通话吐字清晰标准。用软糯甜美、开心又有点害羞的小精灵打招呼语气，轻声带笑，自然亲切，完全不要播音腔。",
        "story": "普通话吐字清晰标准。用轻柔温暖、慢悠悠带点好奇的自然讲故事语气，有真实呼吸感，零机械感。",
    },
    "gemini-natural": {
        "voice": "zh-cn-techagent-1",
        "fallback_voice": "Aoede",
        "chat": "普通话吐字清晰标准。用轻松亲切、像邻家大姐姐跟朋友面对面闲聊的自然日常语气，带淡淡微笑和真实呼吸停顿，绝对不要客服腔或播音腔。",
        "happy": "普通话吐字清晰标准。用热情开朗、真实自然的日常朋友打招呼语气，轻快带笑，毫无播音腔或AI味。",
        "story": "普通话吐字清晰标准。用温暖松弛、像朋友在云南旅行路上随口分享趣事的自然口语讲述，零朗诵腔。",
    },
}

# v5.2 Edge Neural 兜底声线（彻底取消 +8Hz/+18Hz 毁音色变调，全部 0Hz 原声降低 AI 机械感）
VOICE_PROFILES = {
    "zh-tw-hsiaochen": {
        "voice": "zh-TW-HsiaoChenNeural",
        "chat": ("+0%", "+0Hz"),
        "happy": ("+2%", "+0Hz"),
        "story": ("-2%", "+0Hz"),
    },
    "zh-yunxia": {
        "voice": "zh-CN-YunxiaNeural",
        "chat": ("+0%", "+0Hz"),
        "happy": ("+2%", "+0Hz"),
        "story": ("-2%", "+0Hz"),
    },
    "zh-yunxia-raw": {
        "voice": "zh-CN-YunxiaNeural",
        "chat": ("+0%", "+0Hz"),
        "happy": ("+2%", "+0Hz"),
        "story": ("-2%", "+0Hz"),
    },
    "zh-kid-girl": {
        "voice": "zh-CN-XiaoyiNeural",
        "chat": ("+0%", "+0Hz"),
        "happy": ("+3%", "+0Hz"),
        "story": ("-2%", "+0Hz"),
    },
    "zh-xiaoyi": {
        "voice": "zh-CN-XiaoyiNeural",
        "chat": ("+0%", "+0Hz"),
        "happy": ("+3%", "+0Hz"),
        "story": ("-2%", "+0Hz"),
    },
    "zh-xiaoxiao": {
        "voice": "zh-CN-XiaoxiaoNeural",
        "chat": ("+0%", "+0Hz"),
        "happy": ("+2%", "+0Hz"),
        "story": ("-2%", "+0Hz"),
    },
    "zh-yunxi": {
        "voice": "zh-CN-YunxiNeural",
        "chat": ("+0%", "+0Hz"),
        "happy": ("+2%", "+0Hz"),
        "story": ("-2%", "+0Hz"),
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


def _clean_tts_text(text):
    clean = re.sub(r"[\r\n]+", "，", str(text or "")).strip()
    return re.sub(r"[*#`_<>【】\[\]]+", "", clean)[:600]


def _load_voice_pack_manifest():
    global _VOICE_PACK_CACHE, _VOICE_PACK_MTIME
    if not os.path.isfile(VOICE_PACK_MANIFEST):
        _VOICE_PACK_CACHE = {}
        return _VOICE_PACK_CACHE
    try:
        mtime = os.path.getmtime(VOICE_PACK_MANIFEST)
        if _VOICE_PACK_CACHE is None or mtime != _VOICE_PACK_MTIME:
            with open(VOICE_PACK_MANIFEST, "r", encoding="utf-8") as f:
                data = json.load(f)
                _VOICE_PACK_CACHE = data if isinstance(data, dict) else {}
                _VOICE_PACK_MTIME = mtime
    except Exception:
        _VOICE_PACK_CACHE = _VOICE_PACK_CACHE or {}
    return _VOICE_PACK_CACHE


def lookup_voice_pack(clean_text, voice_pref="gemini-fairy", allow_fuzzy=False):
    """优先命中离线预烘焙的电影级零 AI 感童声包（0.01s 零延迟；离线/5秒熔断兜底时支持关键词语义匹配）。"""
    pack = _load_voice_pack_manifest()
    if not pack:
        return None
    for key in (clean_text, f"{voice_pref}|{clean_text}", f"gemini-fairy|{clean_text}"):
        rel = pack.get(key) if key else None
        if isinstance(rel, str):
            fpath = os.path.join(VOICE_PACK_DIR, os.path.basename(rel))
            if os.path.isfile(fpath) and os.path.getsize(fpath) > 512:
                with open(fpath, "rb") as f:
                    return f.read()
    if allow_fuzzy:
        kw_map = pack.get("_keywords", {})
        if isinstance(kw_map, dict):
            chosen = None
            for kw, rel in kw_map.items():
                if kw != "_default" and kw in clean_text:
                    chosen = rel
                    break
            if not chosen:
                chosen = kw_map.get("_default")
            if isinstance(chosen, str):
                fpath = os.path.join(VOICE_PACK_DIR, os.path.basename(chosen))
                if os.path.isfile(fpath) and os.path.getsize(fpath) > 512:
                    with open(fpath, "rb") as f:
                        return f.read()
    return None


def synth_custom_openai_tts(clean_text, cfg, timeout=5.0):
    """调用用户自配的 OpenAI 兼容零 AI 感大模型语音（硅基流动 CosyVoice2 / 百炼 / FishAudio，严格 5 秒超时防卡死）。"""
    base_url = str(cfg.get("ttsBaseUrl", "")).strip().rstrip("/")
    api_key = str(cfg.get("ttsApiKey", "")).strip()
    model = str(cfg.get("ttsModel", "")).strip() or "FunAudioLLM/CosyVoice2-0.5B"
    voice = str(cfg.get("ttsVoice", "")).strip() or "FunAudioLLM/CosyVoice2-0.5B:anna"
    if not (base_url.startswith("http://") or base_url.startswith("https://")) or not api_key:
        return None, "未配置自定义大模型 TTS 参数"

    key = hashlib.md5(f"custom|{base_url}|{model}|{voice}|{clean_text}".encode("utf-8")).hexdigest()
    ensure_dirs()
    out_path = os.path.join(TTS_CACHE_DIR, f"custom_{key}.mp3")
    if os.path.isfile(out_path) and os.path.getsize(out_path) > 512:
        with open(out_path, "rb") as f:
            return f.read(), None

    endpoint = base_url if base_url.endswith("/audio/speech") else base_url + "/audio/speech"
    payload_obj = {
        "model": model,
        "input": clean_text,
        "voice": voice,
        "response_format": "mp3",
    }
    if "siliconflow" in base_url.lower():
        payload_obj["sample_rate"] = 32000
        payload_obj["speed"] = 1.0
    payload = json.dumps(payload_obj).encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
            "User-Agent": "YunnanHeritageRobot/5.4",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            audio = resp.read()
            if len(audio) > 512:
                with open(out_path, "wb") as f:
                    f.write(audio)
                try:
                    os.chmod(out_path, 0o644)
                except OSError:
                    pass
                return audio, None
    except Exception as exc:
        return None, f"自定义 TTS 超时或失败: {exc}"
    return None, "自定义 TTS 返回空音频"


def synth_gemini_tts_wav(clean_text, lang="zh-CN", voice_pref="gemini-fairy", mood="chat"):
    """调用 Google Gemini 3.8 Flash Native TTS 生成零 AI 味、带自然呼吸与笑意的真人级童声（单并发锁防小内存抖动）。"""
    if not HAS_GEMINI_TTS:
        return None, "本机未安装 cm-gemini-api"
    prof = GEMINI_VOICE_PROFILES.get(voice_pref) or GEMINI_VOICE_PROFILES["gemini-fairy"]
    mood_key = mood if mood in ("chat", "happy", "story") else "chat"
    style = prof[mood_key]
    lang_code = str(lang or "zh-CN")
    if lang_code.lower().startswith("en"):
        style = "Natural, warm, cheerful young companion speaking conversational English with light authentic pauses."

    candidates = [prof["voice"]]
    if prof.get("fallback_voice") and prof["fallback_voice"] not in candidates:
        candidates.append(prof["fallback_voice"])

    ensure_dirs()
    for v_id in candidates:
        key = hashlib.md5(f"gemini38|{v_id}|{lang_code}|{mood_key}|{clean_text}".encode("utf-8")).hexdigest()
        out_path = os.path.join(TTS_CACHE_DIR, f"gm_{key}.wav")
        if os.path.isfile(out_path) and os.path.getsize(out_path) > 1024:
            with open(out_path, "rb") as f:
                return f.read(), None

        tmp_path = os.path.join(TTS_CACHE_DIR, f"gm_{key}.{os.getpid()}.tmp.wav")
        cmd = [
            GEMINI_CLI_BIN, "tts", clean_text,
            "--language", lang_code,
            "--voice", v_id,
            "--style", style,
            "--out", tmp_path,
            "--output-format", "json",
        ]
        try:
            with _GEMINI_TTS_LOCK:
                res = subprocess.run(cmd, capture_output=True, text=True, timeout=22)
            if res.returncode == 0 and os.path.isfile(tmp_path) and os.path.getsize(tmp_path) > 1024:
                os.replace(tmp_path, out_path)
                try:
                    os.chmod(out_path, 0o644)
                except OSError:
                    pass
                with open(out_path, "rb") as f:
                    return f.read(), None
            last_err = (res.stderr or res.stdout or "gemini tts 返回失败")[:180]
        except Exception as exc:
            last_err = str(exc)
        finally:
            if os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass
    return None, last_err if "last_err" in locals() else "Gemini TTS 失败"


def synth_neural_tts_mp3(text, lang="zh-CN", voice_pref="custom-llm-tts", mood="chat", bypass_pack=False, offline_only=False):
    """A+B 双保险 5 秒熔断语音引擎：离线方案 B 全量童声包 <-> 硅基流动 CosyVoice2 <-> Gemini 3.8 <-> 0Hz 纯净 Edge。"""
    global _CLOUD_TTS_COOLDOWN_UNTIL
    clean = _clean_tts_text(text)
    if not clean:
        return None, "文本为空", "none"

    lang_l = str(lang or "zh-CN").lower()
    is_zh = lang_l.startswith("zh") or not lang_l

    # 0) 强制方案 B 离线兜底模式（前端 5 秒熔断 / 检测到无网 / 后台手动切方案 B）
    if offline_only and is_zh:
        packed = lookup_voice_pack(clean, "gemini-fairy", allow_fuzzy=True)
        if packed:
            return packed, None, "plan-b-offline-pack"

    # 1) 精确命中预烘焙真人级童声包（0.01s 零延迟，省流量零卡顿；后台试听可传 bypass_pack 跳过）
    if (not bypass_pack) and is_zh and voice_pref in ("custom-llm-tts", "gemini-fairy", "zh-yunxia", ""):
        packed = lookup_voice_pack(clean, "gemini-fairy", allow_fuzzy=False)
        if packed:
            return packed, None, "plan-b-studio-pack"

    # 2) 方案 A：用户自配国内直连大模型 TTS（硅基流动 CosyVoice2 / 百炼），严格 5 秒超时并触发 30 秒熔断切方案 B
    if voice_pref == "custom-llm-tts" and (bypass_pack or time.time() >= _CLOUD_TTS_COOLDOWN_UNTIL):
        cfg = load_config()
        audio, err = synth_custom_openai_tts(clean, cfg, timeout=5.0)
        if audio:
            _CLOUD_TTS_COOLDOWN_UNTIL = 0.0
            tag = "siliconflow-cosyvoice2" if "siliconflow" in str(cfg.get("ttsBaseUrl", "")).lower() else "custom-llm-tts"
            return audio, None, tag
        if not bypass_pack:
            _CLOUD_TTS_COOLDOWN_UNTIL = time.time() + 30.0
            if is_zh:
                packed = lookup_voice_pack(clean, "gemini-fairy", allow_fuzzy=True)
                if packed:
                    return packed, None, "plan-b-auto-5s-fallback"

    # 若方案 A 处于 30 秒熔断冷却期，直接走方案 B 离线真童声包避免再次卡顿
    if (not bypass_pack) and is_zh and voice_pref == "custom-llm-tts" and time.time() < _CLOUD_TTS_COOLDOWN_UNTIL:
        packed = lookup_voice_pack(clean, "gemini-fairy", allow_fuzzy=True)
        if packed:
            return packed, None, "plan-b-cooldown-pack"

    # 3) Google Gemini 3.8 Flash 原生大模型语音（零播音腔、真呼吸笑意）
    if is_zh and (voice_pref in GEMINI_VOICE_PROFILES or (voice_pref == "custom-llm-tts" and bypass_pack)) and HAS_GEMINI_TTS:
        gv = voice_pref if voice_pref in GEMINI_VOICE_PROFILES else "gemini-fairy"
        audio, err = synth_gemini_tts_wav(clean, lang=lang or "zh-CN", voice_pref=gv, mood=mood)
        if audio:
            return audio, None, f"gemini-3.8-flash-tts:{gv}"

    # 4) 若所有云端失败，优先回落方案 B 预烘焙真童声包，其次才是 0Hz Edge TTS
    if is_zh and not bypass_pack:
        packed = lookup_voice_pack(clean, "gemini-fairy", allow_fuzzy=True)
        if packed:
            return packed, None, "plan-b-offline-pack"

    # 4) 0Hz 纯净 Edge Neural TTS 兜底（彻底去掉毁音色变调）
    if not HAS_EDGE_TTS:
        return None, "无可用云端或本地神经语音引擎", "none"

    if lang_l.startswith("th"):
        voice, rate, pitch = LANG_VOICE_MAP["th"], "+0%", "+0Hz"
    elif lang_l.startswith("vi"):
        voice, rate, pitch = LANG_VOICE_MAP["vi"], "+0%", "+0Hz"
    elif lang_l.startswith("my"):
        voice, rate, pitch = LANG_VOICE_MAP["my"], "+0%", "+0Hz"
    elif lang_l.startswith("en"):
        voice, rate, pitch = LANG_VOICE_MAP["en"], "+0%", "+0Hz"
    else:
        prof = VOICE_PROFILES.get(voice_pref) or VOICE_PROFILES["zh-tw-hsiaochen"]
        voice = prof["voice"]
        mood_key = mood if mood in ("chat", "happy", "story") else "chat"
        rate, pitch = prof[mood_key]

    key = hashlib.md5(f"{voice}|{rate}|{pitch}|{clean}".encode("utf-8")).hexdigest()
    ensure_dirs()
    out_path = os.path.join(TTS_CACHE_DIR, f"{key}.mp3")
    if os.path.isfile(out_path) and os.path.getsize(out_path) > 512:
        with open(out_path, "rb") as f:
            return f.read(), None, f"edge-tts:{voice}"

    tmp_path = out_path + f".{os.getpid()}.tmp"
    async def _run(r_arg, p_arg):
        comm = edge_tts.Communicate(clean, voice=voice, rate=r_arg, pitch=p_arg)
        await comm.save(tmp_path)

    for r_arg, p_arg in ((rate, pitch), ("+0%", "+0Hz")):
        try:
            asyncio.run(_run(r_arg, p_arg))
            if os.path.isfile(tmp_path) and os.path.getsize(tmp_path) > 512:
                os.replace(tmp_path, out_path)
                try:
                    os.chmod(out_path, 0o644)
                except OSError:
                    pass
                with open(out_path, "rb") as f:
                    return f.read(), None, f"edge-tts:{voice}"
        except Exception as exc:
            last_err = str(exc)
            if os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass
    return None, last_err if "last_err" in locals() else "合成失败", "none"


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

    def end_headers(self):
        path_only = self.path.split("?", 1)[0]
        if path_only in ("/", "", "/index.html", "/admin.html", "/admin", "/admin/"):
            self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
        super().end_headers()

    def log_message(self, fmt, *args):
        sys.stdout.write("[滇韵绿智 v6.2] " + (fmt % args) + "\n")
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

    def _extract_admin_token(self):
        tok = str(self.headers.get("X-Admin-Token", "")).strip()
        if tok:
            return tok
        cookie_hdr = self.headers.get("Cookie", "")
        if cookie_hdr:
            c = http.cookies.SimpleCookie()
            try:
                c.load(cookie_hdr)
                if "yn_admin_token" in c:
                    return str(c["yn_admin_token"].value).strip()
            except Exception:
                pass
        return ""

    def _is_admin_authed(self):
        tok = self._extract_admin_token()
        if not tok:
            return False
        now = time.time()
        with _AUTH_LOCK:
            exp = _ADMIN_SESSIONS.get(tok, 0)
            if exp > now:
                return True
            if tok in _ADMIN_SESSIONS:
                _ADMIN_SESSIONS.pop(tok, None)
        return False

    def _require_admin(self):
        if self._is_admin_authed():
            return True
        self._send_json(401, {"ok": False, "auth_required": True, "error": "需要输入后台管理员密码"})
        return False

    def do_GET(self):
        if self.path == "/api/admin/check":
            self._send_json(200, {"ok": True, "authenticated": self._is_admin_authed()})
            return
        if self.path == "/api/kg":
            kg_file = os.path.join(BASE_DIR, "data", "yunnan_asean_kg.json")
            ds_file = os.path.join(BASE_DIR, "training", "dataset_card.json")
            kg_data = {}
            ds_data = {}
            if os.path.isfile(kg_file):
                with open(kg_file, "r", encoding="utf-8") as f:
                    kg_data = json.load(f)
            if os.path.isfile(ds_file):
                with open(ds_file, "r", encoding="utf-8") as f:
                    ds_data = json.load(f)
            self._send_json(200, {"ok": True, "kg": kg_data, "dataset_card": ds_data})
            return
        if self.path == "/api/eval/summary":
            ev_file = os.path.join(BASE_DIR, "training", "eval_results_v6.json")
            if os.path.isfile(ev_file):
                with open(ev_file, "r", encoding="utf-8") as f:
                    ev = json.load(f)
                self._send_json(200, {
                    "ok": True,
                    "benchmark": ev.get("benchmark"),
                    "timestamp": ev.get("timestamp"),
                    "question_counts": ev.get("question_counts"),
                    "summary": ev.get("summary", []),
                })
            else:
                self._send_json(200, {"ok": True, "summary": []})
            return
        if self.path == "/api/health":
            with _CTRL_LOCK:
                online_kiosks = len(_CTRL_SUBSCRIBERS)
            cfg = load_config()
            is_admin = self._is_admin_authed()
            has_custom_tts = bool(str(cfg.get("ttsBaseUrl", "")).strip() and str(cfg.get("ttsApiKey", "")).strip())
            has_llm_key = bool(str(cfg.get("apiKey", "")).strip())
            pack_files = len([f for f in os.listdir(VOICE_PACK_DIR) if f.endswith((".wav", ".mp3"))]) if os.path.isdir(VOICE_PACK_DIR) else 0
            out_cfg = {k: v for k, v in cfg.items() if k != "adminPasswordHash"} if is_admin else sanitize_public_config(cfg)
            self._send_json(200, {
                "ok": True,
                "version": "6.3",
                "authenticated": is_admin,
                "has_llm_key": has_llm_key,
                "kg_ready": bool(HERITAGE_RAG and HERITAGE_RAG.ready),
                "kg_stats": HERITAGE_RAG.kg_stats if (HERITAGE_RAG and HERITAGE_RAG.ready) else {},
                "chassis": CHASSIS_CTRL.get_status() if CHASSIS_CTRL else {"ok": False, "mode": "unavailable"},
                "neural_tts": has_custom_tts or HAS_GEMINI_TTS or HAS_EDGE_TTS or pack_files > 0,
                "custom_tts": has_custom_tts,
                "gemini_tts": HAS_GEMINI_TTS,
                "edge_tts": HAS_EDGE_TTS,
                "voice_pack_count": pack_files,
                "default_voice": cfg.get("voice") or ("custom-llm-tts" if has_custom_tts else "gemini-fairy"),
                "online_kiosks": online_kiosks,
                "service": "yunnan-heritage-robot",
                "config": out_cfg,
                "recordings": list_recordings(),
            })
            return
        if self.path == "/api/chassis/status":
            if CHASSIS_CTRL:
                self._send_json(200, CHASSIS_CTRL.get_status())
            else:
                self._send_json(503, {"ok": False, "error": "底盘控制器未就绪"})
            return
        if self.path == "/api/kiosk/state":
            if not self._require_admin():
                return
            with _CTRL_LOCK:
                st = dict(_KIOSK_STATE)
                st["online_clients"] = len(_CTRL_SUBSCRIBERS)
            self._send_json(200, {"ok": True, "state": st})
            return
        if self.path == "/api/logs":
            if not self._require_admin():
                return
            self._send_json(200, {"ok": True, "logs": read_recent_logs(60)})
            return
        if self.path == "/api/logs/csv":
            if not self._require_admin():
                return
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

    def _augment_messages_with_kg(self, messages):
        """自动用本地 SQLite BM25 + 知识图谱 1-Hop 三元组增强最后一条用户提问，压低幻觉率。"""
        if not (HERITAGE_RAG and HERITAGE_RAG.ready and isinstance(messages, list) and messages):
            return messages
        last_q = ""
        for m in reversed(messages):
            if m.get("role") == "user":
                c = m.get("content", "")
                if isinstance(c, list):
                    last_q = " ".join(str(p.get("text", "")) for p in c if isinstance(p, dict) and p.get("type") == "text")
                else:
                    last_q = str(c)
                break
        if not last_q.strip():
            return messages
        r = HERITAGE_RAG.query(last_q, top_k=2)
        if not r.get("context"):
            return messages
        enriched = [dict(m) for m in messages]
        fc_banner = ""
        if r.get("fact_check") and r["fact_check"].get("matched"):
            fc_banner = (
                "【高优先级反幻觉指令】下方已检出用户提问含虚构非遗或事实错误前提，"
                "你必须第一句直接礼貌否定并按权威纠偏结论作答，严禁顺着错误前提编造！\n"
            )
        kg_note = (
            f"\n\n{fc_banner}【后端 7表 SQLite+127节点图谱实时检索权威依据（严格依据下方编号与事实作答）】\n"
            + r["context"]
        )
        if enriched[0].get("role") == "system":
            enriched[0]["content"] = str(enriched[0].get("content", "")) + kg_note
        else:
            enriched.insert(0, {"role": "system", "content": kg_note.strip()})
        return enriched

    def _handle_chat_stream(self, data):
        saved_cfg = load_config()
        base_url = (str(data.get("baseUrl", "")).strip() or str(saved_cfg.get("baseUrl", "")).strip()).rstrip("/")
        api_key = str(data.get("apiKey", "")).strip() or str(saved_cfg.get("apiKey", "")).strip()
        model = str(data.get("model", "")).strip() or str(saved_cfg.get("model", "glm-4v-flash")).strip()
        messages = self._augment_messages_with_kg(data.get("messages", []))
        if not (base_url.startswith("http://") or base_url.startswith("https://")) or not api_key:
            self._send_json(400, {"ok": False, "error": "缺少有效的 API Base URL 或 API Key"})
            return

        req = build_llm_request(base_url, api_key, model, messages, stream=True)
        resp = None
        vision_fallback = False
        try:
            resp = urllib.request.urlopen(req, timeout=5.0)
        except urllib.error.HTTPError as he:
            # 若视觉模型参数被纯文本模型拒绝，自动去掉图像重试一次
            cleaned, had_img = strip_images_from_messages(messages)
            if had_img and he.code in (400, 404, 422):
                try:
                    req2 = build_llm_request(base_url, api_key, model, cleaned, stream=True)
                    resp = urllib.request.urlopen(req2, timeout=5.0)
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
        saved_cfg = load_config()
        base_url = (str(data.get("baseUrl", "")).strip() or str(saved_cfg.get("baseUrl", "")).strip()).rstrip("/")
        api_key = str(data.get("apiKey", "")).strip() or str(saved_cfg.get("apiKey", "")).strip()
        model = str(data.get("model", "")).strip() or str(saved_cfg.get("model", "glm-4v-flash")).strip()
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
        if self.path == "/api/admin/login":
            data, err = self._read_json_body(max_bytes=8 * 1024)
            if err or not isinstance(data, dict):
                self._send_json(400, {"ok": False, "error": "请求格式错误"})
                return
            ip = (self.headers.get("X-Forwarded-For") or self.client_address[0] or "local").split(",")[0].strip()
            now = time.time()
            with _AUTH_LOCK:
                fails, lock_until = _LOGIN_FAILS.get(ip, (0, 0.0))
                if lock_until > now:
                    wait_s = int(lock_until - now) + 1
                    self._send_json(429, {"ok": False, "error": f"密码尝试次数过多，请 {wait_s} 秒后再试"})
                    return
            pwd = str(data.get("password", ""))
            if not verify_admin_pwd(pwd):
                with _AUTH_LOCK:
                    fails, _ = _LOGIN_FAILS.get(ip, (0, 0.0))
                    fails += 1
                    _LOGIN_FAILS[ip] = (fails, now + 15.0) if fails >= 5 else (fails, 0.0)
                self._send_json(401, {"ok": False, "error": "管理员密码不正确"})
                return
            tok = secrets.token_urlsafe(32)
            with _AUTH_LOCK:
                _LOGIN_FAILS.pop(ip, None)
                if len(_ADMIN_SESSIONS) >= 64:
                    oldest = min(_ADMIN_SESSIONS, key=_ADMIN_SESSIONS.get)
                    _ADMIN_SESSIONS.pop(oldest, None)
                _ADMIN_SESSIONS[tok] = now + _ADMIN_SESSION_TTL
            body = json.dumps({"ok": True, "token": tok}, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Set-Cookie", f"yn_admin_token={tok}; Path=/; HttpOnly; SameSite=Lax; Max-Age={_ADMIN_SESSION_TTL}")
            self.end_headers()
            self.wfile.write(body)
            return

        if self.path == "/api/admin/logout":
            tok = self._extract_admin_token()
            if tok:
                with _AUTH_LOCK:
                    _ADMIN_SESSIONS.pop(tok, None)
            body = json.dumps({"ok": True}, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Set-Cookie", "yn_admin_token=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0")
            self.end_headers()
            self.wfile.write(body)
            return

        if self.path == "/api/config":
            if not self._require_admin():
                return
            data, err = self._read_json_body(max_bytes=64 * 1024)
            if err or not isinstance(data, dict):
                self._send_json(400, {"ok": False, "error": err or "配置格式错误"})
                return
            old_cfg = load_config()
            new_pwd = str(data.pop("newAdminPassword", "") or "").strip()
            if new_pwd:
                data["adminPasswordHash"] = hash_admin_pwd(new_pwd)
            elif old_cfg.get("adminPasswordHash"):
                data["adminPasswordHash"] = old_cfg["adminPasswordHash"]
            with open(CONFIG_PATH, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            try:
                os.chmod(CONFIG_PATH, 0o600)
            except OSError:
                pass
            broadcast_control({"cmd": "config_updated", "config": sanitize_public_config(data), "has_llm_key": bool(str(data.get("apiKey", "")).strip()), "ts": time.time()})
            self._send_json(200, {"ok": True})
            return

        if self.path == "/api/control/cmd":
            if not self._require_admin():
                return
            data, err = self._read_json_body(max_bytes=64 * 1024)
            if err or not isinstance(data, dict) or not data.get("cmd"):
                self._send_json(400, {"ok": False, "error": err or "缺少 cmd 参数"})
                return
            data["ts"] = time.time()
            n = broadcast_control(data)
            self._send_json(200, {"ok": True, "delivered": n})
            return

        if self.path == "/api/chassis/status":
            if CHASSIS_CTRL:
                self._send_json(200, CHASSIS_CTRL.get_status())
            else:
                self._send_json(503, {"ok": False, "error": "底盘控制器未就绪"})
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
            if not self._require_admin():
                return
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
            audio_bytes, tts_err, tts_engine = synth_neural_tts_mp3(
                text=data.get("text", ""),
                lang=data.get("lang", "zh-CN"),
                voice_pref=data.get("voice") or "custom-llm-tts",
                mood=data.get("mood", "chat"),
                bypass_pack=bool(data.get("bypass_pack", False)),
                offline_only=bool(data.get("offline_only", False)),
            )
            if not audio_bytes:
                self._send_json(503, {"ok": False, "error": tts_err or "TTS不可用"})
                return
            mime = "audio/wav" if audio_bytes[:4] == b"RIFF" else "audio/mpeg"
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(audio_bytes)))
            self.send_header("X-TTS-Engine", tts_engine)
            self.send_header("Cache-Control", "public, max-age=86400")
            self.end_headers()
            self.wfile.write(audio_bytes)
            return

        if self.path == "/api/chassis/cmd":
            if not self._require_admin():
                return
            data, err = self._read_json_body(max_bytes=16 * 1024)
            if err or not isinstance(data, dict):
                self._send_json(400, {"ok": False, "error": err or "底盘指令格式错误"})
                return
            if not CHASSIS_CTRL:
                self._send_json(503, {"ok": False, "error": "底盘控制器未就绪"})
                return
            voice_txt = str(data.get("voice_text", "")).strip()
            if voice_txt and chassis_bridge:
                intent = chassis_bridge.parse_voice_move_intent(voice_txt)
                if not intent:
                    self._send_json(200, {"ok": True, "matched": False, "message": "未识别为行走口令（已保护防误触）"})
                    return
                res = CHASSIS_CTRL.dispatch(intent["action"], duration_ms=data.get("duration_ms", 1200), speed_pwm=data.get("speed_pwm", 140), source="admin_voice")
                res["matched"] = True
                res["intent"] = intent
                broadcast_control({"cmd": "chassis", "action": intent["action"], "label": intent["label"], "mode": res["mode"], "wire": res["wire_packet"]})
                self._send_json(200, res)
                return
            action = str(data.get("action", "stop")).strip().lower()
            res = CHASSIS_CTRL.dispatch(action, duration_ms=data.get("duration_ms", 1200), speed_pwm=data.get("speed_pwm", 140), source="admin_remote")
            if res.get("ok"):
                broadcast_control({"cmd": "chassis", "action": action, "label": res["state"]["label"], "mode": res["mode"], "wire": res["wire_packet"]})
            self._send_json(200 if res.get("ok") else 400, res)
            return

        if self.path == "/api/chassis/voice":
            data, err = self._read_json_body(max_bytes=8 * 1024)
            if err or not isinstance(data, dict):
                self._send_json(400, {"ok": False, "error": err or "参数错误"})
                return
            if not (CHASSIS_CTRL and chassis_bridge and CHASSIS_CTRL.voice_enabled):
                self._send_json(200, {"ok": True, "matched": False})
                return
            intent = chassis_bridge.parse_voice_move_intent(data.get("text", ""))
            if not intent:
                self._send_json(200, {"ok": True, "matched": False})
                return
            res = CHASSIS_CTRL.dispatch(intent["action"], duration_ms=1100, speed_pwm=135, source="voice")
            broadcast_control({"cmd": "chassis", "action": intent["action"], "label": intent["label"], "mode": res["mode"], "wire": res["wire_packet"]})
            self._send_json(200, {"ok": True, "matched": True, "intent": intent, "chassis": res})
            return

        if self.path == "/api/rag/query":
            data, err = self._read_json_body(max_bytes=32 * 1024)
            if err or not isinstance(data, dict):
                self._send_json(400, {"ok": False, "error": err or "参数错误"})
                return
            if not (HERITAGE_RAG and HERITAGE_RAG.ready):
                self._send_json(503, {"ok": False, "error": "非遗知识图谱库未就绪"})
                return
            q = str(data.get("query", "")).strip()
            top_k = max(1, min(6, int(data.get("top_k", 3))))
            res = HERITAGE_RAG.query(q, top_k=top_k)
            offline_ans, _ = HERITAGE_RAG.offline_answer(q)
            res["offline_answer"] = offline_ans
            self._send_json(200, res)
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
    print("  滇韵绿智 v6.3 · 云南非遗数字文旅交互机器人服务已启动（含双模底盘总线）")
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
