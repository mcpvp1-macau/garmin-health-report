#!/usr/bin/env python3
"""
Garmin Health Report - 主入口
运行方式: python main.py
"""
import os
import sys
import yaml
import time
import threading
import webbrowser
from datetime import date, datetime, timedelta
from pathlib import Path

if getattr(sys, 'frozen', False):
    # Running as compiled bundle
    BASE_DIR = Path(sys._MEIPASS)
else:
    # Running from source
    BASE_DIR = Path(__file__).parent

sys.path.insert(0, str(BASE_DIR))

from core import db
from web.app import app, set_config

# 获取用户主目录下的应用数据文件夹 (macOS 商业级规范路径)
import platform
if platform.system() == "Darwin":
    USER_DATA_DIR = Path(os.path.expanduser("~")) / "Library" / "Application Support" / "GarminHealthReport"
    LOG_DIR = Path(os.path.expanduser("~")) / "Library" / "Logs" / "GarminHealthReport"
else:
    USER_DATA_DIR = Path(os.path.expanduser("~")) / ".garmin-health-report"
    LOG_DIR = USER_DATA_DIR / "logs"

USER_DATA_DIR.mkdir(exist_ok=True, parents=True)
LOG_DIR.mkdir(exist_ok=True, parents=True)

# 重定向 stdout 和 stderr 到日志文件
if getattr(sys, 'frozen', False):
    log_file = LOG_DIR / "app.log"
    sys.stdout = open(log_file, "a", buffering=1)
    sys.stderr = sys.stdout

CONFIG_PATH = USER_DATA_DIR / "config.yaml"

def load_config() -> dict:
    if not CONFIG_PATH.exists():
        # 如果用户目录没有配置文件，从项目根目录复制一份默认的
        default_config = BASE_DIR / "config.yaml"
        if default_config.exists():
            import shutil
            shutil.copy2(default_config, CONFIG_PATH)
        else:
            print("[错误] 未找到默认 config.yaml")
            sys.exit(1)
            
    with open(CONFIG_PATH, encoding="utf-8") as f:
        return yaml.safe_load(f)


def setup_scheduler(config: dict):
    """设置定时任务（如果开启）"""
    try:
        from apscheduler.schedulers.background import BackgroundScheduler
        from apscheduler.triggers.cron import CronTrigger
    except ImportError:
        print("[警告] 定时任务需要 apscheduler，请运行: pip install apscheduler")
        return

    from core import report

    scheduler = BackgroundScheduler()

    # ── 早安问候定时任务 ──────────────────────────────────
    greeting_cfg = config.get("greeting", {}).get("morning", {})
    if greeting_cfg.get("enabled", False):
        morning_time = greeting_cfg.get("time", "07:30")
        mh, mm = morning_time.split(":")

        def run_morning_greeting():
            from core import greeting
            print(f"\n[早安] 开始生成早安问候...")
            content = greeting.generate_morning_greeting(config)
            # 推送到飞书
            if greeting_cfg.get("feishu_push", True):
                feishu_cfg = config.get("sync", {}).get("feishu", {})
                if feishu_cfg.get("enabled", False) and feishu_cfg.get("webhook_url"):
                    from sync import feishu
                    feishu.send(content, config, summary_only=False, report_kind="morning")

        scheduler.add_job(run_morning_greeting, CronTrigger(hour=int(mh), minute=int(mm)))
        print(f"  - 早安问候定时推送: {morning_time}")

    # ── 每日日报定时任务 ──────────────────────────────────
    feishu_cfg = config.get("sync", {}).get("feishu", {})
    rollover_hour = int(feishu_cfg.get("day_rollover_hour", 4))

    if feishu_cfg.get("enabled", False) and feishu_cfg.get("daily_enabled", True):
        daily_time = feishu_cfg.get("daily_time", "00:00")
        h, m = daily_time.split(":")

        def run_daily():
            anchor_date = _scheduled_anchor_date(datetime.now(), rollover_hour)
            print(f"\n[自动推送] 先生成每日日报 {anchor_date}")
            content = report.generate_daily_report(anchor_date, config)
            _dispatch_sync(content, f"daily_{anchor_date}", config)

        scheduler.add_job(run_daily, CronTrigger(hour=int(h), minute=int(m)))
        print(f"  - 每日飞书自动推送: {daily_time}")

    # ── 每周趋势报告定时任务 ──────────────────────────────
    if feishu_cfg.get("enabled", False) and feishu_cfg.get("weekly_enabled", True):
        weekly_day = feishu_cfg.get("weekly_day", 0)
        weekly_time = feishu_cfg.get("weekly_time", "08:30")
        wh, wm = weekly_time.split(":")

        def run_weekly():
            print(f"\n[自动推送] 先生成每周趋势报告")
            content = report.generate_trend_report(7, config)
            _dispatch_sync(content, f"trend_7d_{date.today()}", config)

        scheduler.add_job(run_weekly, CronTrigger(day_of_week=weekly_day, hour=int(wh), minute=int(wm)))
        print(f"  - 每周飞书自动推送: 周{weekly_day+1} {weekly_time}")

    scheduler.start()
    return scheduler


def _scheduled_anchor_date(now: datetime, rollover_hour: int) -> date:
    return now.date() if now.hour >= rollover_hour else now.date() - timedelta(days=1)


def _dispatch_sync(content: str, filename: str, config: dict):
    """分发到各同步渠道"""
    from sync import local, feishu

    sync_cfg = config.get("sync", {})
    report_kind = "daily" if filename.startswith("daily_") else "weekly"
    if sync_cfg.get("local", {}).get("enabled", True):
        fmt = sync_cfg.get("local", {}).get("format", "markdown")
        local.save(content, filename, fmt)

    feishu_cfg = sync_cfg.get("feishu", {})
    if _push_enabled(feishu_cfg, report_kind):
        feishu.send(content, config, feishu_cfg.get("summary_only", True), report_kind=report_kind)


def _push_enabled(channel_cfg: dict, report_kind: str) -> bool:
    if not channel_cfg.get("enabled", False):
        return False
    key = "weekly_enabled" if report_kind == "weekly" else "daily_enabled"
    value = channel_cfg.get(key)
    if value is None:
        return True
    return bool(value)


def open_browser(port: int):
    time.sleep(1.5)
    webbrowser.open(f"http://localhost:{port}")


def main():
    print("=" * 50)
    print("  🏃 Garmin Health Report")
    print("=" * 50)

    config = load_config()
    print("- 配置文件加载完成")

    db.init_db()

    set_config(config)

    # 定时任务
    scheduler = setup_scheduler(config)

    port = config.get("app", {}).get("port", 8080)
    auto_open = config.get("app", {}).get("auto_open_browser", True)

    if auto_open:
        threading.Thread(target=open_browser, args=(port,), daemon=True).start()

    print(f"\n- 服务启动成功！")
    print(f"  [浏览器] 打开浏览器访问: http://localhost:{port}")
    print(f"  按 Ctrl+C 停止服务\n")

    # 在单独的线程中运行 Flask
    flask_thread = threading.Thread(
        target=lambda: app.run(host="0.0.0.0", port=port, debug=False, use_reloader=False),
        daemon=True
    )
    flask_thread.start()

    # 启动 Rumps 状态栏应用
    import rumps
    import os
    import signal

    class GarminApp(rumps.App):
        def __init__(self):
            # 将 quit_button=None 可以去掉自带的英文 "Quit"
            super(GarminApp, self).__init__("📈 Garmin", quit_button=None)
            self.menu = [
                rumps.MenuItem("打开控制面板", callback=self.open_dashboard),
                None,  # 分隔线
                rumps.MenuItem("退出", callback=self.quit_app)
            ]

        def open_dashboard(self, _):
            webbrowser.open(f"http://localhost:{port}")

        def quit_app(self, _):
            # 暴力但有效的退出方式：直接结束当前进程
            # 这能确保后台所有的守护线程（比如 Flask）一并被销毁
            os.kill(os.getpid(), signal.SIGTERM)

    GarminApp().run()


if __name__ == "__main__":
    main()
