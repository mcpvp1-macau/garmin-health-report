@echo off
chcp 65001 >nul 2>&1
title Garmin Health Report
cd /d "%~dp0"
cls

echo ============================================
echo   Garmin Health Report 启动中...
echo ============================================
echo.

:: 检测 Python
where python >nul 2>&1
if %errorlevel% neq 0 (
    where python3 >nul 2>&1
    if %errorlevel% neq 0 (
        echo ❌ 未检测到 Python
        echo.
        echo 请先安装 Python：
        echo   1. 访问 https://www.python.org/downloads/
        echo   2. 下载并安装 Python 3.12（安装时勾选 Add to PATH）
        echo   3. 安装完成后再双击此文件
        echo.
        pause
        exit /b 1
    )
    set PYTHON=python3
) else (
    set PYTHON=python
)

echo √ Python 已就绪

:: 自动创建虚拟环境
if not exist ".venv" (
    echo.
    echo 首次运行，正在配置环境（约1-2分钟）...
    %PYTHON% -m venv .venv
    call .venv\Scripts\activate.bat
    pip install --upgrade pip -q
    pip install -r requirements.txt -q
    echo √ 依赖安装完成
) else (
    call .venv\Scripts\activate.bat
)

echo.
echo 启动应用...
echo.
%PYTHON% main.py
pause
