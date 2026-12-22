# 云岭非遗 · 滇韵智灵（Yunnan Heritage Robot v4.0）

第 41 届云南省青少年科技创新大赛机器人竞赛（机器人创意比赛）参赛作品完整工程仓库。

- **比赛主题**：数智赋能兴云岭，绿电驱动联东盟
- **作品定位**：面向云南少数民族非遗传承与云南—东盟民族团结交流的极简低成本多模态交互机器人（服装模特框架 + 笔记本 + 外接触摸屏 + 摄像头 + 音响 + 无线网卡）
- **研发留痕**：初中生以语音每日驱动 AI 迭代，完整保留 `v1.0` 至 `v4.0` 共 10 个里程碑 Commit、Git Tags 与 GitHub Releases。

---

## 一、v4.0 核心能力总览

1. **Google MediaPipe 468 点 3D 人脸 + 52 维 ARKit 微表情（全本地化离线托管）**：模型与 WASM 内核全置 `vendor/mediapipe/`，零外网 CDN 依赖；支持 1:1 刚体仿射变换跟随穿戴、微笑置信度识别与评委「468点3D网格」工程可视化开关。
2. **解耦式博物馆级写实民族盛装试穿**：`assets/costumes/` 内置 5 套写实高清云南民族盛装，解耦为 10 张独立头冠 (`*_head.png`) 与半身衣袍 (`*_body.png`) 透明 PNG，涵盖白族阿鹏男装、白族金花女装、彝族、傣族、纳西族，支持男女款切换、缩放微调、照片试穿与 AI 题词数字明信片。
3. **真人级多语种神经语音 + 防回声实时对话**：`server.py` 集成微软 Edge Neural TTS (`/api/tts` + MD5 磁盘缓存 + 断网秒回退)，支持中文三性格（晓伊/晓晓/云希）及英/泰/越/缅母语级神经语音；对接智谱 `glm-4v-flash` / 通义 `qwen-vl-plus` 实现 1 秒 SSE 流式抢先开口与半双工硬防回声闭环。
4. **云南—东盟多语种非遗剧场（随时点屏打断 & 断点续播）**：内置 `data/heritage_kb.json`（6 大民族团结专题 × 中/民/英/泰越缅四语同步字幕 + `media/` MP4 自动挂载槽位），播放中轻触画面任意处即暂停提问，答完无缝续播。
5. **中国非物质文化遗产网（`ihchina.cn`）100 条权威实采资料库 + RAG**：内含实采云南专题全 10 页 100 条官方资料（92 条官方正文 + 12 条官方 MP4 直链，`data/ihchina_yunnan_cat20.json`），支持前端实时搜索、朗读与大模型问答 RAG 检索增强。

---

## 二、WorkBuddy / 本地快速拉取、部署与二次开发

### 1. 拉取仓库

```bash
git clone https://github.com/SKLDFHIENM/yunnan-heritage-robot.git
cd yunnan-heritage-robot
```

### 2. 安装可选真人神经语音依赖（推荐，10 秒完成）

```bash
pip install -r requirements.txt
```

> 若不安装 `edge-tts`，程序仍可直接零依赖启动，语音会自动无缝降级为浏览器本地语音合成。

### 3. 本地启动运行

- **Windows**：双击 `一键启动_Windows.bat`（自动以无边框 Microsoft Edge App 模式打开 `http://127.0.0.1:8765/`）；
- **Mac / Linux / WorkBuddy**：运行 `python3 server.py 8765` 或 `bash 一键启动_MacLinux.sh`。

### 4. 修改后规范提交并推送到 GitHub

首次配置隐私提交邮箱（防止触发 GitHub `GH007` 隐私保护拦截）：

```bash
git config user.name "SKLDFHIENM"
git config user.email "SKLDFHIENM@users.noreply.github.com"
```

提交新版本迭代并打 Tag 推送：

```bash
git add -A
git commit -m "feat(v4.1): 你的本次语音迭代改进说明"
git tag -a v4.1 -m "v4.1: 你的本次语音迭代改进说明"
git push origin main --tags
```

---

## 三、仓库完整目录索引

| 路径 | 内容 |
| :--- | :--- |
| `index.html` | v4.0 手机与大触屏双自适应主程序 |
| `server.py` | 零核心依赖本地服务（SSE 视觉代理、`/api/tts` 神经语音、录音/明信片/CSV落盘、WASM MIME 支持） |
| `vendor/mediapipe/` | 本地离线托管 Google MediaPipe FaceLandmarker WASM 与 468 点模型 |
| `assets/costumes/` | 5 套写实民族盛装整图 + 10 张独立解耦头冠/衣袍透明 PNG + `manifest.json` |
| `data/heritage_kb.json` | 云南—东盟 6 大多语种非遗剧场知识库（含 `ihchina.cn` 官方编号） |
| `data/ihchina_yunnan_cat20.json` | 中国非遗网实采全 10 页 100 条权威资料与 12 条官方 MP4 直链 |
| `scripts/crawl_ihchina_yunnan.py` | 中国非遗网云南专题逐页采集脚本 |
| `docs/ARCHITECTURE.md` | 完整系统架构与核心算法原理说明 |
| `docs/ITERATION_LOG.md` | 初中生每日语音驱动 AI 迭代研发日记 |
| `docs/综合设计总方案.md` | 软硬件 BOM、模特改装图、实验设计与 10 页研制报告/展板/答辩总蓝图 |
| `docs/中国非遗网_云南非遗资料汇编_100条.md` | 100 条官方非遗资料完整可读汇编 |
| `CHANGELOG.md` | 语义化版本变更日志（对应 Releases `v1.0`–`v4.0`） |
