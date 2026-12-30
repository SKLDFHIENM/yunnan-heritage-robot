# 滇韵绿智 · 云南—东盟数字文旅非遗交互机器人（v6.0）

**第 41 届云南省青少年科技创新大赛机器人竞赛（机器人创意比赛）参赛作品工程仓库**

- **参赛题目**：《“滇韵绿智”——基于轻量化微调非遗大模型与多模态感知的云南—东盟数字文旅交互机器人》
- **比赛主题**：数智赋能兴云岭，绿电驱动联东盟
- **研发留痕**：完整保留 `v1.0` 至 `v6.0` 全部里程碑 Commit、Git Tags 与 GitHub Releases 迭代证明。

## 一、v6.0 核心工程与科研创新底座

1. **三层“云南非遗—东盟同源”数字文旅大模型数据库与知识图谱**（[scripts/build_yunnan_tourism_db.py](scripts/build_yunnan_tourism_db.py)）：
   - 对实采的中国非物质文化遗产网（`ihchina.cn`）100 条原始资料执行页脚去噪、非云南过滤与 MD5 去重（剔除 67 条噪声/重复，留存 33 篇权威干净文献）；
   - 构建覆盖云南“金、木、土、石、布”及节庆农耕的 24 项权威结构化非遗核心库（[data/yunnan_tourism_db.sqlite](data/yunnan_tourism_db.sqlite)）与 **127 节点 / 186 三元组知识图谱**（[data/yunnan_asean_kg.json](data/yunnan_asean_kg.json)）；
   - 生成 **544 条**标准 ShareGPT/OpenAI JSONL 指令微调数据集（490 训练 + 54 验证，含 60 条专门反幻觉拒答样本）及可复现 `Qwen2.5-1.5B` QLoRA 微调脚本（[training/train_qlora_qwen25.py](training/train_qlora_qwen25.py)）。
2. **轻量化 Hybrid-RAG（SQLite BM25 + 知识图谱 1-Hop 溯源）与 4 组实测消融实验**（[rag_engine.py](rag_engine.py)、[training/eval_benchmark.py](training/eval_benchmark.py)）：
   - 纯 Python 标准库实现，内存占用小于 5MB、检索平均耗时 1—2 毫秒；
   - 在 20 道权威非遗/东盟同源/反幻觉陷阱题上开展 4 组真实消融实验并输出纯矢量 SVG 对比图（[docs/eval_ablation_v6.svg](docs/eval_ablation_v6.svg)）。
3. **A+B 双保险 5 秒断网熔断与大陆直连零 AI 感克隆童声**（`server.py` + `assets/voice_pack/`）：
   - 方案 A 对接国内直连硅基流动 `CosyVoice2-0.5B` 专属复刻零 AI 感童声与 `Qwen3-VL-8B` 实时看图；
   - 方案 B 内置 26 条全量预烘焙离线童声包（6.58MB）与本地 SQLite 知识图谱，断网 0 秒直切、卡顿 5 秒自动熔断。
4. **双端分离 + 后台真服务端密码鉴权 + MediaPipe 468 点 3D 离线引擎**：
   - 14 寸纯净免密展屏（`index.html`）+ 加盐 SHA-256 密码保护的独立后台总控台（`admin.html`，含 0.1 秒 SSE 遥控、图谱实时检索测试与消融实测看板）。

## 二、快速部署与二次开发

```bash
git clone https://github.com/SKLDFHIENM/yunnan-heritage-robot.git
cd yunnan-heritage-robot
pip install -r requirements.txt
python3 server.py 8765
```

- 重建数据库、知识图谱与 544 条 SFT 微调集：`python3 scripts/build_yunnan_tourism_db.py`
- 校验 QLoRA 训练配置：`python3 training/train_qlora_qwen25.py --dry_run`
- 在 GPU / Colab T4 启动 QLoRA 微调：`python3 training/train_qlora_qwen25.py --epochs 3`
- 重跑 4 组 20 题消融实验：`python3 training/eval_benchmark.py`

## 三、核心目录索引

| 路径 | 说明 |
| :--- | :--- |
| `index.html` / `admin.html` | 14 寸前台展屏与密码保护的独立后台总控台（含图谱与消融看板） |
| `server.py` / `rag_engine.py` | 零核心依赖本地服务、SSE 遥控总线、鉴权与毫秒级 SQLite BM25 + 图谱引擎 |
| `data/yunnan_tourism_db.sqlite` | 24 项“金木土石布”与东盟核心非遗 + 33 篇清洗后中国非遗网文献 SQLite 主库 |
| `data/yunnan_asean_kg.json` | 127 节点 / 186 条三元组的云南非遗—东盟同源知识图谱 |
| `training/yunnan_heritage_sft_train.jsonl` | 490 条训练集 + 54 条验证集标准 QLoRA 指令微调数据（含 60 条反幻觉纠偏） |
| `training/train_qlora_qwen25.py` | `Qwen2.5-1.5B-Instruct` 4-bit NF4 QLoRA 完整微调与 Loss 曲线导出脚本 |
| `training/eval_benchmark.py` | 20 题 4 组实测消融评测脚本与纯矢量 SVG 图表生成器 |
| `docs/eval_ablation_v6.svg` | 4 组消融实测对比图（可直接插入 10 页研制报告） |
| `assets/voice_pack/` | 26 条全量预烘焙零 AI 感离线童声包（6.58MB） |
| `vendor/mediapipe/` | 全本地化托管 Google MediaPipe 468 点 3D 人脸引擎 |
