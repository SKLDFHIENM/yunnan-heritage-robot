@echo off
chcp 65001 >nul
title 云岭非遗 · 滇韵智灵多模态交互机器人
cd /d "%~dp0"

echo ========================================================
echo   正在启动「云岭非遗 · 滇韵智灵」触屏交互机器人...
echo   提示：浏览器打开后，拖到外接触摸屏并按 F11 全屏展示
echo ========================================================

where python >nul 2>nul
if %errorlevel%==0 (
    start "" cmd /c "timeout /t 2 >nul && start http://127.0.0.1:8765/"
    python server.py 8765
    goto :eof
)

where py >nul 2>nul
if %errorlevel%==0 (
    start "" cmd /c "timeout /t 2 >nul && start http://127.0.0.1:8765/"
    py -3 server.py 8765
    goto :eof
)

echo [提示] 未检测到 Python，已自动降级直接打开纯本地单文件模式...
start "" "%~dp0index.html"
pause
