#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

PORT="${1:-8765}"
URL="http://127.0.0.1:${PORT}/"

echo "正在启动「云岭非遗 · 滇韵智灵」触屏交互机器人 (${URL}) ..."

if command -v python3 >/dev/null 2>&1; then
  (sleep 1.2 && (open "$URL" 2>/dev/null || xdg-open "$URL" 2>/dev/null || true)) &
  exec python3 server.py "$PORT"
else
  echo "未检测到 python3，直接打开单文件离线模式..."
  open "./index.html" 2>/dev/null || xdg-open "./index.html" 2>/dev/null || echo "请用浏览器打开 $(pwd)/index.html"
fi
