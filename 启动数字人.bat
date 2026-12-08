@echo off
setlocal EnableExtensions DisableDelayedExpansion
chcp 65001 >nul
title LiveTalking
pushd "%~dp0" || (
    echo 无法进入 LiveTalking 项目目录。
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo 找不到 .venv\Scripts\python.exe，请确认项目的 Python 环境完整。
    popd
    pause
    exit /b 1
)

set "PYTHONUTF8=1"
set "LIVETALKING_OPEN_BROWSER=1"
echo 正在启动数字人工作台，页面将在就绪后自动打开。使用期间请保留服务窗口。
".venv\Scripts\python.exe" -u app.py --stun= --REF_FILE zh-CN-XiaoxiaoNeural
set "result=%errorlevel%"
popd
if not "%result%"=="0" pause
exit /b %result%
