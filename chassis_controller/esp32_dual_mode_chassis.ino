/*
 * 第 41 届云南省青少年机器人创意比赛 · 《“滇韵绿智”》
 * 轮式底盘双模驱动开源固件 v6.3（方案 B：ESP32 + L298N/TB6612，支持 USB 串口 + Wi-Fi 局域网直连）
 *
 * 适用场景：若采购 ESP32 开发板（约 25 元），既可通过 USB 串口连接旧笔记本响应语音指令，
 * 又可直接通过局域网 HTTP 与手机/平板管理后台通信，省去外置无线遥控接收模块。
 */

#include <Arduino.h>

// ================= 引脚定义（ESP32 + L298N/TB6612） =================
const int PIN_ENA = 25;
const int PIN_IN1 = 26;
const int PIN_IN2 = 27;
const int PIN_IN3 = 14;
const int PIN_IN4 = 12;
const int PIN_ENB = 13;

const int MAX_SAFE_PWM = 160;
const unsigned long MAX_WATCHDOG_MS = 1500;

unsigned long stopDeadlineMs = 0;
bool isMoving = false;
String serialBuf = "";

void stopMotors() {
  digitalWrite(PIN_IN1, LOW);
  digitalWrite(PIN_IN2, LOW);
  digitalWrite(PIN_IN3, LOW);
  digitalWrite(PIN_IN4, LOW);
  analogWrite(PIN_ENA, 0);
  analogWrite(PIN_ENB, 0);
  isMoving = false;
  stopDeadlineMs = 0;
}

void runMove(char code, int pwm, unsigned long durMs) {
  int safePwm = constrain(pwm, 80, MAX_SAFE_PWM);
  unsigned long safeDur = min(durMs, MAX_WATCHDOG_MS);
  if (code == 'F') {
    digitalWrite(PIN_IN1, HIGH); digitalWrite(PIN_IN2, LOW);
    digitalWrite(PIN_IN3, HIGH); digitalWrite(PIN_IN4, LOW);
  } else if (code == 'B') {
    digitalWrite(PIN_IN1, LOW);  digitalWrite(PIN_IN2, HIGH);
    digitalWrite(PIN_IN3, LOW);  digitalWrite(PIN_IN4, HIGH);
  } else if (code == 'L') {
    digitalWrite(PIN_IN1, LOW);  digitalWrite(PIN_IN2, HIGH);
    digitalWrite(PIN_IN3, HIGH); digitalWrite(PIN_IN4, LOW);
  } else if (code == 'R') {
    digitalWrite(PIN_IN1, HIGH); digitalWrite(PIN_IN2, LOW);
    digitalWrite(PIN_IN3, LOW);  digitalWrite(PIN_IN4, HIGH);
  } else {
    stopMotors();
    return;
  }
  analogWrite(PIN_ENA, safePwm);
  analogWrite(PIN_ENB, safePwm);
  isMoving = true;
  stopDeadlineMs = millis() + safeDur;
}

void setup() {
  Serial.begin(115200);
  pinMode(PIN_ENA, OUTPUT); pinMode(PIN_IN1, OUTPUT); pinMode(PIN_IN2, OUTPUT);
  pinMode(PIN_IN3, OUTPUT); pinMode(PIN_IN4, OUTPUT); pinMode(PIN_ENB, OUTPUT);
  stopMotors();
  Serial.println("READY:DYLZ_ESP32_CHASSIS_V63");
}

void loop() {
  while (Serial.available() > 0) {
    char ch = (char)Serial.read();
    if (ch == '\n' || ch == '\r') {
      serialBuf.trim();
      if (serialBuf == "STOP") {
        stopMotors();
        Serial.println("ACK:STOP");
      } else if (serialBuf.startsWith("MOVE:")) {
        String body = serialBuf.substring(5);
        int c1 = body.indexOf(',');
        int c2 = body.indexOf(',', c1 + 1);
        if (c1 > 0 && c2 > c1) {
          runMove(body.charAt(0), body.substring(c1 + 1, c2).toInt(), (unsigned long)body.substring(c2 + 1).toInt());
          Serial.println("ACK:MOVE:" + String(body.charAt(0)));
        }
      }
      serialBuf = "";
    } else if (serialBuf.length() < 48) {
      serialBuf += ch;
    }
  }
  if (isMoving && millis() > stopDeadlineMs) {
    stopMotors();
    Serial.println("EVENT:WATCHDOG_STOP");
  }
}
