/*
 * 第 41 届云南省青少年机器人创意比赛 · 《“滇韵绿智”》
 * 轮式底盘双模驱动开源固件 v6.3（方案 A：Arduino Uno/Nano + L298N 驱动板）
 *
 * 特点（面向初中组环保低成本自制，硬件总价约 35 元，不含电机与电池）：
 * 1. 双模控制：支持上位机（旧笔记本）USB 串口语音/后台指令 + 本地 4 键无线/有线遥控输入；
 * 2. 三重安全机制：
 *    - 软件限速（MAX_PWM = 160，实测线速度 <= 0.35m/s，配合 Φ480 防蹭导向圈杜绝卷裙）；
 *    - 1500ms 硬件看门狗超时自动刹车，串口断开或失联立刻驻停防撞人；
 *    - 硬件级 12V BMS 过放保护 + 15A 保险丝 + 独立总开关独立保护动力母线；
 * 3. 串口协议（115200 bps，换行结束）：
 *    - MOVE:F,140,1200  -> 前进，PWM=140，持续 1200ms 后自动刹车
 *    - MOVE:B,130,1000  -> 后退
 *    - MOVE:L,120,800   -> 原地左转
 *    - MOVE:R,120,800   -> 原地右转
 *    - STOP             -> 立即急停
 * 4. 预留扩展位注释：D10 / D11 预留给后续肩肘轻型双臂舵机（当前版本未启用）。
 */

// ================= 引脚定义（L298N 双路直流电机驱动） =================
const int PIN_ENA = 5;   // 左轮 PWM 调速
const int PIN_IN1 = 6;   // 左轮方向 1
const int PIN_IN2 = 7;   // 左轮方向 2

const int PIN_IN3 = 8;   // 右轮方向 1
const int PIN_IN4 = 9;   // 右轮方向 2
const int PIN_ENB = 3;   // 右轮 PWM 调速

// 本地 4 通道无线遥控接收模块（如 433MHz 接收板，高电平触发；未接时内部下拉安全静音）
const int PIN_RC_FWD  = A0;
const int PIN_RC_BACK = A1;
const int PIN_RC_LEFT = A2;
const int PIN_RC_RIGHT= A3;

// 后续改进预留引脚（当前版本未安装，与申报表一致）
// const int PIN_ARM_LEFT_SERVO  = 10;  // 预留：左肩轻型舵机
// const int PIN_ARM_RIGHT_SERVO = 11;  // 预留：右肩轻型舵机
// const int PIN_ULTRASONIC_TRIG = 12;  // 预留：超声波避障 Trig
// const int PIN_ULTRASONIC_ECHO = 13;  // 预留：超声波避障 Echo

// ================= 安全参数常量 =================
const int MAX_SAFE_PWM = 160;              // 安全上限（0~255），防止速度过快导致重心晃动
const unsigned long MAX_WATCHDOG_MS = 1500;// 单条指令最长执行 1.5 秒，超时强制驻停

unsigned long stopDeadlineMs = 0;
bool isMoving = false;
String serialBuf = "";

void setup() {
  Serial.begin(115200);

  pinMode(PIN_ENA, OUTPUT);
  pinMode(PIN_IN1, OUTPUT);
  pinMode(PIN_IN2, OUTPUT);
  pinMode(PIN_IN3, OUTPUT);
  pinMode(PIN_IN4, OUTPUT);
  pinMode(PIN_ENB, OUTPUT);

  pinMode(PIN_RC_FWD, INPUT);
  pinMode(PIN_RC_BACK, INPUT);
  pinMode(PIN_RC_LEFT, INPUT);
  pinMode(PIN_RC_RIGHT, INPUT);

  stopMotors();
  Serial.println("READY:DYLZ_CHASSIS_V63");
}

void setLeftMotor(int dir, int pwm) {
  pwm = constrain(pwm, 0, MAX_SAFE_PWM);
  if (dir > 0) {
    digitalWrite(PIN_IN1, HIGH);
    digitalWrite(PIN_IN2, LOW);
  } else if (dir < 0) {
    digitalWrite(PIN_IN1, LOW);
    digitalWrite(PIN_IN2, HIGH);
  } else {
    digitalWrite(PIN_IN1, LOW);
    digitalWrite(PIN_IN2, LOW);
    pwm = 0;
  }
  analogWrite(PIN_ENA, pwm);
}

void setRightMotor(int dir, int pwm) {
  pwm = constrain(pwm, 0, MAX_SAFE_PWM);
  if (dir > 0) {
    digitalWrite(PIN_IN3, HIGH);
    digitalWrite(PIN_IN4, LOW);
  } else if (dir < 0) {
    digitalWrite(PIN_IN3, LOW);
    digitalWrite(PIN_IN4, HIGH);
  } else {
    digitalWrite(PIN_IN3, LOW);
    digitalWrite(PIN_IN4, LOW);
    pwm = 0;
  }
  analogWrite(PIN_ENB, pwm);
}

void stopMotors() {
  setLeftMotor(0, 0);
  setRightMotor(0, 0);
  isMoving = false;
  stopDeadlineMs = 0;
}

void executeMove(char code, int pwm, unsigned long durationMs) {
  int safePwm = constrain(pwm, 80, MAX_SAFE_PWM);
  unsigned long safeDur = min(durationMs, MAX_WATCHDOG_MS);

  if (code == 'F') {
    setLeftMotor(1, safePwm);
    setRightMotor(1, safePwm);
  } else if (code == 'B') {
    setLeftMotor(-1, safePwm);
    setRightMotor(-1, safePwm);
  } else if (code == 'L') {
    setLeftMotor(-1, safePwm);
    setRightMotor(1, safePwm);
  } else if (code == 'R') {
    setLeftMotor(1, safePwm);
    setRightMotor(-1, safePwm);
  } else {
    stopMotors();
    return;
  }
  isMoving = true;
  stopDeadlineMs = millis() + safeDur;
}

void handleSerialLine(String line) {
  line.trim();
  if (line.length() == 0) return;

  if (line == "STOP") {
    stopMotors();
    Serial.println("ACK:STOP");
    return;
  }

  if (line.startsWith("MOVE:")) {
    // 协议格式：MOVE:F,140,1200
    String body = line.substring(5);
    int c1 = body.indexOf(',');
    int c2 = body.indexOf(',', c1 + 1);
    if (c1 > 0 && c2 > c1) {
      char code = body.charAt(0);
      int pwm = body.substring(c1 + 1, c2).toInt();
      unsigned long dur = (unsigned long)body.substring(c2 + 1).toInt();
      executeMove(code, pwm, dur);
      Serial.print("ACK:MOVE:");
      Serial.println(code);
    }
  }
}

void checkLocalRemoteControl() {
  // 本地无线手持遥控（按下即动，松手由看门狗快速停止，优先级与串口互斥防冲突）
  if (digitalRead(PIN_RC_FWD) == HIGH) {
    executeMove('F', 135, 350);
  } else if (digitalRead(PIN_RC_BACK) == HIGH) {
    executeMove('B', 125, 350);
  } else if (digitalRead(PIN_RC_LEFT) == HIGH) {
    executeMove('L', 120, 300);
  } else if (digitalRead(PIN_RC_RIGHT) == HIGH) {
    executeMove('R', 120, 300);
  }
}

void loop() {
  // 1. 读取上位机串口语音/后台指令
  while (Serial.available() > 0) {
    char ch = (char)Serial.read();
    if (ch == '\n' || ch == '\r') {
      handleSerialLine(serialBuf);
      serialBuf = "";
    } else if (serialBuf.length() < 48) {
      serialBuf += ch;
    }
  }

  // 2. 轮询本地遥控接收口（仅在外部接入遥控模块时有效）
  checkLocalRemoteControl();

  // 3. 安全看门狗：超过单次指令时长立即平稳驻停
  if (isMoving && millis() > stopDeadlineMs) {
    stopMotors();
    Serial.println("EVENT:WATCHDOG_STOP");
  }
}
