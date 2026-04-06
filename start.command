#!/bin/bash
# ============================================================
#  Garmin Health Report - Mac 一键启动
#  双击此文件即可运行，无需打开终端
# ============================================================

cd "$(dirname "$0")"
clear

echo "============================================"
echo "  🏃 Garmin Health Report 启动中..."
echo "============================================"
echo ""

# 检测 Python3
if ! command -v python3 &>/dev/null; then
    echo "❌ 未检测到 Python3"
    echo ""
    echo "请先安装 Python："
    echo "  1. 访问 https://www.python.org/downloads/"
    echo "  2. 下载并安装最新的 Python 3.12"
    echo "  3. 安装完成后再双击此文件"
    echo ""
    read -p "按回车键退出..."
    exit 1
fi

echo "✓ Python3 已就绪: $(python3 --version)"

# 自动创建虚拟环境
if [ ! -d ".venv" ]; then
    echo ""
    echo "📦 首次运行，正在配置环境（约1-2分钟）..."
    python3 -m venv .venv
    source .venv/bin/activate
    pip install --upgrade pip -q
    pip install -r requirements.txt -q
    echo "✓ 依赖安装完成"
else
    source .venv/bin/activate
fi

echo ""
echo "🚀 启动应用..."
echo ""
python3 main.py
