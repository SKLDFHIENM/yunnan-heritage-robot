@echo off
chcp 65001 >nul
title 云岭非遗 · 滇韵智灵 v2.0（实时视觉大模型版）
cd /d "%~dp0"

echo ========================================================
echo   正在启动「云岭非遗 · 滇韵智灵 v2.0」实时视觉对话机器人
echo   提示：优先使用 Microsoft Edge 打开（国内实时语音最稳定）
echo   将窗口拖至外接触摸屏后按 F11 全屏，即可开始实时对话
echo ========================================================

set "OPEN_CMD=start http://127.0.0.1:8765/"
where msedge >nul 2>nul
if %errorlevel%==0 (
    set "OPEN_CMD=start msedge --app=http://127.0.0.1:8765/"
) else if exist "%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe" (
    set "OPEN_CMD=start "" "%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe" --app=http://127.0.0.1:8765/"
) else if exist "%ProgramFiles%\Microsoft\Edge\Application\msedge.exe" (
    set "OPEN_CMD=start "" "%ProgramFiles%\Microsoft\Edge\Application\msedge.exe" --app=http://127.0.0.1:8765/"
)

where python >nul 2>nul
if %errorlevel%==0 (
    start "" cmd /c "timeout /t 2 >nul && %OPEN_CMD%"
    python server.py 8765
    goto :eof
)

where py >nul 2>nul
if %errorlevel%==0 (
    start "" cmd /c "timeout /t 2 >nul && %OPEN_CMD%"
    py -3 server.py 8765
    goto :eof
)

echo [提示] 未检测到 Python，已自动降级直接打开纯本地模式...
start "" "%~dp0index.html"
pause
