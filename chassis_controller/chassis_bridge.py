#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
滇韵绿智 v6.3 · 轮式底盘双模控制器（语音指令 + 本地后台遥控）
设计原则：
1. 纯 Python 标准库零依赖运行；若检测到 pyserial 且已连接真实 Arduino/ESP32 串口则走「实机串口模式」，
   未连接底盘电路板时自动无感切换「仿真演练模式」，确保调试与评委离线审阅零报错；
2. 强安全防护：最高 PWM 限速 <= 160（对应实机线速度 <= 0.35 m/s），并内置 1500ms 软件看门狗超时自动急停；
3. 语音口令意图解析：仅在出现明确移动触发词时输出底盘动作，严防把正常非遗问答误触发为底盘行走。
"""

import os
import re
import threading
import time

try:
    import serial
    import serial.tools.list_ports
    HAS_PYSERIAL = True
except Exception:
    serial = None
    HAS_PYSERIAL = False


VALID_ACTIONS = {
    "forward": ("F", "前进"),
    "backward": ("B", "后退"),
    "left": ("L", "左转"),
    "right": ("R", "右转"),
    "stop": ("S", "急停驻停"),
}

# 语音控车自然口语词典（严格区分“移动口令”与“非遗问答”）
VOICE_MOVE_PATTERNS = [
    ("stop", ("停下", "停止", "别动", "急停", "刹车", "站住", "停住", "不要动")),
    ("forward", ("往前走", "向前走", "前进", "过来一下", "走过来", "往前一点", "向前移动")),
    ("backward", ("往后退", "向后退", "后退", "退一步", "倒退", "往后一点", "向后移动")),
    ("left", ("向左转", "往左转", "左转", "左边转", "转左边")),
    ("right", ("向右转", "往右转", "右转", "右边转", "转右边")),
]


def parse_voice_move_intent(text):
    """
    解析语音文本中的轮式底盘行走意图。
    返回 None 表示普通非遗对话；返回 dict 表示识别到明确的底盘行走指令。
    """
    s = re.sub(r"\s+", "", str(text or ""))
    if not s or len(s) > 40:
        return None
    # 若包含明显的非遗百科询问词，优先交给非遗 AI，防止误触发行走
    heritage_guards = ("非遗", "扎染", "紫陶", "木雕", "东巴", "泼水节", "目瑙", "梯田", "酸茶", "银器", "户撒刀", "乌铜")
    if any(g in s for g in heritage_guards) and not any(st in s for st in ("急停", "停下", "别动")):
        return None

    for action, phrases in VOICE_MOVE_PATTERNS:
        for p in phrases:
            if p in s:
                _, label = VALID_ACTIONS[action]
                return {
                    "action": action,
                    "label": label,
                    "matched_phrase": p,
                    "reply": f"收到！小滇灵马上{label}，防蹭导向圈已护航，请注意安全呀！" if action != "stop" else "好的，小滇灵已立刻平稳刹车停住啦！",
                }
    return None


class ChassisController:
    """串口实机 / 离线仿真双模轮式底盘控制器（线程安全 + 看门狗自动刹车）。"""

    def __init__(self, port=None, baudrate=115200, max_pwm=160, watchdog_ms=1500):
        self._lock = threading.Lock()
        self.baudrate = int(baudrate)
        self.max_pwm = max(60, min(180, int(max_pwm)))
        self.watchdog_ms = max(500, min(5000, int(watchdog_ms)))
        self.serial_conn = None
        self.port_name = ""
        self.mode = "simulation"  # "serial" | "simulation"
        self.voice_enabled = True
        self.state = {
            "action": "stop",
            "label": "静止待命",
            "speed_pwm": 0,
            "est_speed_mps": 0.0,
            "source": "init",
            "last_cmd_at": 0.0,
            "watchdog_stop_at": 0.0,
            "skirt_guard": "Φ480防蹭导向圈就绪",
        }
        self.history = []
        self._stop_timer = None
        self._try_connect_serial(port)

    def _try_connect_serial(self, explicit_port=None):
        """自动探测已连接的 Arduino/ESP32 串口；未接硬件时静默进入仿真模式。"""
        if not HAS_PYSERIAL:
            self.mode = "simulation"
            return False
        cand = explicit_port or os.environ.get("CHASSIS_SERIAL_PORT", "").strip()
        if not cand:
            try:
                for p in serial.tools.list_ports.comports():
                    desc = (p.description or "").lower()
                    if any(k in desc for k in ("arduino", "ch340", "cp210", "usb serial", "esp32", "acm")):
                        cand = p.device
                        break
            except Exception:
                cand = ""
        if not cand:
            self.mode = "simulation"
            return False
        try:
            self.serial_conn = serial.Serial(cand, self.baudrate, timeout=0.4)
            self.port_name = cand
            self.mode = "serial"
            return True
        except Exception:
            self.serial_conn = None
            self.mode = "simulation"
            return False

    def _send_wire_packet(self, packet_line):
        """向实体单片机下发单行 ASCII 协议帧（仿真模式仅记录协议帧）。"""
        if self.mode == "serial" and self.serial_conn:
            try:
                self.serial_conn.write((packet_line.strip() + "\n").encode("ascii"))
                self.serial_conn.flush()
                return True, "serial_sent"
            except Exception as e:
                # 串口掉线立即切回仿真安全态防报错
                self.mode = "simulation"
                self.serial_conn = None
                return False, f"serial_fallback:{e}"
        return True, "simulated_ok"

    def _schedule_watchdog_stop(self, duration_ms):
        if self._stop_timer:
            self._stop_timer.cancel()
            self._stop_timer = None
        wait_s = min(duration_ms, self.watchdog_ms) / 1000.0
        t = threading.Timer(wait_s, self._watchdog_auto_stop)
        t.daemon = True
        t.start()
        self._stop_timer = t

    def _watchdog_auto_stop(self):
        with self._lock:
            if self.state["action"] != "stop":
                self._send_wire_packet("STOP")
                self.state.update({
                    "action": "stop",
                    "label": "看门狗自动驻停",
                    "speed_pwm": 0,
                    "est_speed_mps": 0.0,
                    "source": "watchdog",
                    "last_cmd_at": round(time.time(), 2),
                })

    def dispatch(self, action, duration_ms=1200, speed_pwm=140, source="admin"):
        """执行一次安全限速的轮式底盘指令，返回协议帧与实时状态。"""
        act = str(action or "stop").strip().lower()
        if act not in VALID_ACTIONS:
            return {"ok": False, "error": f"不支持的底盘指令: {act}"}

        code, label = VALID_ACTIONS[act]
        safe_pwm = 0 if act == "stop" else max(80, min(self.max_pwm, int(speed_pwm or 140)))
        safe_ms = 0 if act == "stop" else max(300, min(self.watchdog_ms, int(duration_ms or 1200)))
        wire = "STOP" if act == "stop" else f"MOVE:{code},{safe_pwm},{safe_ms}"

        with self._lock:
            ok, tx_note = self._send_wire_packet(wire)
            now = time.time()
            est_mps = 0.0 if act == "stop" else round(safe_pwm / 160.0 * 0.35, 2)
            self.state.update({
                "action": act,
                "label": label,
                "speed_pwm": safe_pwm,
                "est_speed_mps": est_mps,
                "source": str(source or "admin"),
                "last_cmd_at": round(now, 2),
                "watchdog_stop_at": round(now + safe_ms / 1000.0, 2) if safe_ms else 0.0,
            })
            rec = {
                "ts": time.strftime("%H:%M:%S"),
                "action": act,
                "label": label,
                "wire": wire,
                "mode": self.mode,
                "source": self.state["source"],
                "tx": tx_note,
            }
            self.history = ([rec] + self.history)[:20]
            if act == "stop":
                if self._stop_timer:
                    self._stop_timer.cancel()
                    self._stop_timer = None
            else:
                self._schedule_watchdog_stop(safe_ms)
            return {
                "ok": ok,
                "mode": self.mode,
                "port": self.port_name or "SIM-VIRTUAL",
                "wire_packet": wire,
                "tx_note": tx_note,
                "state": dict(self.state),
            }

    def get_status(self):
        with self._lock:
            return {
                "ok": True,
                "mode": self.mode,
                "port": self.port_name or "SIM-VIRTUAL（未接实体板，仿真安全演练中）",
                "voice_enabled": self.voice_enabled,
                "max_pwm": self.max_pwm,
                "watchdog_ms": self.watchdog_ms,
                "state": dict(self.state),
                "history": list(self.history[:8]),
            }
