#!/usr/bin/env bash
# 云岭非遗 · 滇韵智灵：每次语音迭代一键校验、记日志、打 Tag 并推送 GitHub 脚本
# 用法示例：
#   bash github_push_version.sh v3.1 "语音需求：优化白族扎染工艺步骤说明并增大按钮字体"

set -euo pipefail
cd "$(dirname "$0")"

VER="${1:-}"
NOTE="${2:-}"

if [[ -z "$VER" || -z "$NOTE" ]]; then
  echo "用法: bash github_push_version.sh <版本号，如 v3.1> <本次语音迭代说明>"
  exit 1
fi

echo "[1/5] 正在校验 server.py 与 index.html 语法..."
python3 -m py_compile server.py
python3 - <<'PY'
import re, subprocess, tempfile, os
with open("index.html", "r", encoding="utf-8") as f:
    scripts = re.findall(r"<script>([\s\S]*?)</script>", f.read())
assert len(scripts) == 1, "index.html script 块数量异常"
with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as tf:
    tf.write(scripts[0])
    tmp = tf.name
try:
    subprocess.run(["node", "--check", tmp], check=True)
finally:
    os.remove(tmp)
PY
echo "      语法校验通过！"

echo "[2/5] 正在进行防 API Key 泄露扫描..."
if grep -rnE "(sk|pk)-[A-Za-z0-9]{20,}" index.html admin.html server.py README.md docs/ 2>/dev/null; then
  echo "[拦截] 检测到疑似明文 API Key，已中止提交！"
  exit 1
fi
echo "      安全扫描通过！"

TODAY="$(date +%Y-%m-%d)"
NOW="$(date '+%Y-%m-%d %H:%M')"

echo "[3/5] 正在追加本次迭代记录到 CHANGELOG.md 与 docs/ITERATION_LOG.md..."
python3 - "$VER" "$NOTE" "$TODAY" "$NOW" <<'PY'
import sys
ver, note, today, now = sys.argv[1:5]

with open("CHANGELOG.md", "r", encoding="utf-8") as f:
    ch = f.read()
entry = f"\n## [{ver}] - {today}\n\n- **迭代说明**：{note}\n"
if f"## [{ver}]" not in ch:
    marker = "完整记录研发演进轨迹。\n"
    if marker in ch:
        ch = ch.replace(marker, marker + entry, 1)
    else:
        ch = ch + entry
    with open("CHANGELOG.md", "w", encoding="utf-8") as f:
        f.write(ch)

with open("docs/ITERATION_LOG.md", "r", encoding="utf-8") as f:
    log = f.read()
if f"版本 `{ver}`" not in log:
    block = f"\n### 日期：{now} ｜ 版本 `{ver}`\n\n- **语音提出的新想法 / 改进点**：{note}\n- **验证状态**：已通过 Python / JS 语法检查与敏感信息防泄漏扫描。\n"
    log = log.rstrip() + "\n" + block
    with open("docs/ITERATION_LOG.md", "w", encoding="utf-8") as f:
        f.write(log)
PY

echo "[4/5] 正在创建 Git Commit 与版本 Tag (${VER})..."
git add -A
if git diff --cached --quiet; then
  echo "      当前无新文件改动，跳过 commit。"
else
  git commit -m "feat(${VER}): ${NOTE}"
fi
git tag -f -a "${VER}" -m "${VER}: ${NOTE}"

echo "[5/5] 正在推送到 GitHub 并自动创建 Release (${VER})..."
TOKEN_FILE="/root/.yunnan_robot_gh_token"
if git remote get-url origin >/dev/null 2>&1; then
  if [[ -f "$TOKEN_FILE" ]]; then
    GH_TOKEN="$(tr -d '\r\n' < "$TOKEN_FILE")"
    B64_AUTH="$(printf "SKLDFHIENM:%s" "$GH_TOKEN" | base64 -w0)"
    git -c "http.https://github.com/.extraheader=AUTHORIZATION: basic ${B64_AUTH}" push -u origin main --tags
    python3 - "$VER" "$NOTE" "$GH_TOKEN" <<'PY'
import json, sys, urllib.request
ver, note, tok = sys.argv[1:4]
req = urllib.request.Request(
    "https://api.github.com/repos/SKLDFHIENM/yunnan-heritage-robot/releases",
    data=json.dumps({
        "tag_name": ver,
        "name": f"{ver} — {note[:64]}",
        "body": f"### 版本里程碑 `{ver}`\n\n- **本版迭代内容**：{note}\n- **研发方式**：初中生语音驱动 AI 协同迭代与自动验证留痕。",
    }).encode("utf-8"),
    headers={"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json", "Content-Type": "application/json", "User-Agent": "YunnanHeritageRobot"},
    method="POST",
)
try:
    urllib.request.urlopen(req, timeout=15)
    print(f"[OK] 已自动发布 GitHub Release: https://github.com/SKLDFHIENM/yunnan-heritage-robot/releases/tag/{ver}")
except Exception as e:
    print(f"[INFO] Release 已存在或暂跳过: {e}")
PY
  else
    git push -u origin main --tags
  fi
  echo "[完成] 版本 ${VER} 及所有历史标签已成功推送到 GitHub！"
else
  echo "[提示] 尚未绑定 GitHub 远程仓库。"
fi
