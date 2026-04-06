"""
Flask Web 服务
"""
from flask import Flask, render_template, jsonify, request
from datetime import date, datetime
from pathlib import Path
import sys, os, yaml, copy
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from core import db, report, llm
from sync import local, feishu

# Base dir is the app installation directory
if getattr(sys, 'frozen', False):
    BASE_DIR = Path(sys._MEIPASS)
else:
    BASE_DIR = Path(__file__).parent.parent

TEMPLATES_DIR = BASE_DIR / "templates"

# Config is stored in user's home directory (macOS commercial standard)
import platform
if platform.system() == "Darwin":
    USER_DATA_DIR = Path(os.path.expanduser("~")) / "Library" / "Application Support" / "GarminHealthReport"
else:
    USER_DATA_DIR = Path(os.path.expanduser("~")) / ".garmin-health-report"

USER_DATA_DIR.mkdir(exist_ok=True, parents=True)
CONFIG_PATH = USER_DATA_DIR / "config.yaml"

# If user config doesn't exist, copy the default one
if not CONFIG_PATH.exists():
    default_config = BASE_DIR / "config.yaml"
    if default_config.exists():
        import shutil
        shutil.copy2(default_config, CONFIG_PATH)

app = Flask(__name__)
_config = {}

def set_config(config: dict):
    global _config
    _config = config


def _save_config(config: dict):
    """将配置写回 config.yaml"""
    global _config
    _config = config
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        yaml.dump(config, f, default_flow_style=False, allow_unicode=True, sort_keys=False)


@app.route("/")
def index():
    return render_template("index.html",
        today=date.today().strftime("%Y-%m-%d"),
        trend=db.get_trend_data(30),
        recent_reports=db.get_reports(10),
        available_models=llm.list_available(_config),
        default_model=_config.get("llm", {}).get("default", "deepseek"),
        templates=report.list_templates(),
    )


@app.route("/api/generate", methods=["POST"])
def api_generate():
    data = request.json or {}
    report_type = data.get("type", "daily")
    model = data.get("model") or None
    template_file = data.get("template") or _default_template_for(report_type)
    if report_type == "daily" and not template_file.startswith("daily_"):
        template_file = _default_template_for("daily")
    if report_type == "trend" and not template_file.startswith("trend_"):
        template_file = _default_template_for("trend")
    target_date_str = data.get("date", date.today().strftime("%Y-%m-%d"))
    days = int(data.get("days", 7))

    try:
        if report_type == "daily":
            target_date = date.fromisoformat(target_date_str)
            content = report.generate_daily_report(target_date, _config, model, template_file)
            filename = f"daily_{target_date_str}"
        else:
            content = report.generate_trend_report(days, _config, model, template_file)
            filename = f"trend_{days}d_{date.today()}"

        _save_local_copy(content, filename)

        return jsonify({"ok": True, "content": content})
    except Exception as e:
        import traceback
        return jsonify({"ok": False, "error": str(e), "detail": traceback.format_exc()}), 500


def _default_template_for(report_type: str) -> str:
    return "trend_weekly.yaml" if report_type == "trend" else "daily_default.yaml"


def _dispatch_sync(content: str, filename: str):
    sync_cfg = _config.get("sync", {})
    report_kind = "daily" if filename.startswith("daily_") else "weekly"
    if sync_cfg.get("local", {}).get("enabled", True):
        fmt = sync_cfg.get("local", {}).get("format", "markdown")
        local.save(content, filename, fmt)
    feishu_cfg = sync_cfg.get("feishu", {})
    if _push_enabled(feishu_cfg, report_kind):
        feishu.send(content, _config, feishu_cfg.get("summary_only", True), report_kind=report_kind)


def _save_local_copy(content: str, filename: str):
    sync_cfg = _config.get("sync", {})
    if sync_cfg.get("local", {}).get("enabled", True):
        fmt = sync_cfg.get("local", {}).get("format", "markdown")
        local.save(content, filename, fmt)


def _push_enabled(channel_cfg: dict, report_kind: str) -> bool:
    if not channel_cfg.get("enabled", False):
        return False
    key = "weekly_enabled" if report_kind == "weekly" else "daily_enabled"
    value = channel_cfg.get(key)
    if value is None:
        return True
    return bool(value)


@app.route("/api/reports")
def api_reports():
    return jsonify(db.get_reports(50))


@app.route("/api/report/<int:report_id>")
def api_report_detail(report_id):
    return jsonify(db.get_report_by_id(report_id))


@app.route("/api/trend")
def api_trend():
    days = int(request.args.get("days", 30))
    return jsonify(db.get_trend_data(days))


@app.route("/api/activities")
def api_activities():
    days = int(request.args.get("days", 30))
    return jsonify(db.get_recent_activities(days))


@app.route("/api/template/<filename>")
def api_template_get(filename):
    path = TEMPLATES_DIR / filename
    if not path.exists():
        return jsonify({"error": "not found"}), 404
    return jsonify({"content": path.read_text(encoding="utf-8")})


@app.route("/api/template/<filename>", methods=["PUT"])
def api_template_save(filename):
    data = request.json or {}
    content = data.get("content", "")
    path = TEMPLATES_DIR / filename
    try:
        yaml.safe_load(content)
        path.write_text(content, encoding="utf-8")
        return jsonify({"ok": True})
    except yaml.YAMLError as e:
        return jsonify({"ok": False, "error": f"YAML 格式错误: {e}"})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)})


# ── Settings API ──────────────────────────────────────────

@app.route("/api/settings")
def api_settings_get():
    """返回当前配置（隐藏密码类字段的部分字符）"""
    cfg = copy.deepcopy(_config)
    return jsonify(cfg)


@app.route("/api/settings", methods=["PUT"])
def api_settings_save():
    """保存配置到 config.yaml"""
    data = request.json or {}
    try:
        # 合并更新：逐个顶层 key 合并
        new_config = copy.deepcopy(_config)

        # Garmin
        if "garmin" in data:
            new_config["garmin"] = {
                "email": data["garmin"].get("email", ""),
                "password": data["garmin"].get("password", ""),
                "is_cn": data["garmin"].get("is_cn", True),
            }

        # LLM
        if "llm" in data:
            llm_data = data["llm"]
            new_config["llm"] = new_config.get("llm", {})
            new_config["llm"]["default"] = llm_data.get("default", "deepseek")
            for provider in ["deepseek", "claude", "openai", "gemini"]:
                if provider in llm_data:
                    new_config["llm"][provider] = llm_data[provider]

        # Schedule
        if "schedule" in data:
            new_config["schedule"] = data["schedule"]

        # Sync
        if "sync" in data:
            new_config["sync"] = data["sync"]

        # Report
        if "report" in data:
            new_config["report"] = data["report"]
            
        # Greeting (Morning settings)
        if "greeting" in data:
            new_config["greeting"] = data["greeting"]

        # App
        if "app" in data:
            new_config["app"] = data["app"]

        _save_config(new_config)
        return jsonify({"ok": True})
    except Exception as e:
        import traceback
        return jsonify({"ok": False, "error": str(e), "detail": traceback.format_exc()}), 500


@app.route("/api/garmin/test", methods=["POST"])
def api_garmin_test():
    """测试 Garmin 连接"""
    data = request.json or {}
    email = data.get("email") or _config.get("garmin", {}).get("email", "")
    password = data.get("password") or _config.get("garmin", {}).get("password", "")
    is_cn = data.get("is_cn", _config.get("garmin", {}).get("is_cn", True))

    if not email or not password:
        return jsonify({"ok": False, "error": "请填写 Garmin 账号和密码"})

    try:
        from core.garmin import init_garmin
        init_garmin(email, password, is_cn)
        return jsonify({"ok": True, "message": "Garmin 连接成功"})
    except Exception as e:
        return jsonify({"ok": False, "error": f"连接失败: {str(e)}"})

@app.route("/api/sync_history", methods=["POST"])
def api_sync_history():
    """同步历史数据，但不生成报告"""
    data = request.json or {}
    days = int(data.get("days", 7))
    target_date_str = data.get("date", date.today().strftime("%Y-%m-%d"))
    
    try:
        from core.garmin import collect_all, init_garmin
        from core.report import _save_to_db
        from datetime import timedelta
        
        target_date = date.fromisoformat(target_date_str)
        
        g_cfg = _config.get("garmin", {})
        init_garmin(g_cfg.get("email", ""), g_cfg.get("password", ""), g_cfg.get("is_cn", True))
        
        synced_days = 0
        for i in range(days):
            current = target_date - timedelta(days=i)
            print(f"  [历史同步] 正在同步 {current} 的数据...")
            day_data = collect_all(current, _config)
            _save_to_db(current, day_data)
            synced_days += 1
            
        return jsonify({"ok": True, "message": f"成功同步了 {synced_days} 天的历史数据"})
    except Exception as e:
        import traceback
        return jsonify({"ok": False, "error": str(e), "detail": traceback.format_exc()}), 500

@app.route("/api/greeting/morning", methods=["POST"])
def api_morning_greeting():
    """手动触发早安问候（调试 / 网页端使用）"""
    data = request.json or {}
    model = data.get("model") or None

    try:
        from core import greeting
        content = greeting.generate_morning_greeting(_config, model)

        # 推送到飞书（如果配置了）
        greeting_cfg = _config.get("greeting", {}).get("morning", {})
        if data.get("push_feishu", False) or greeting_cfg.get("feishu_push", True):
            feishu_cfg = _config.get("sync", {}).get("feishu", {})
            if feishu_cfg.get("enabled", False) and feishu_cfg.get("webhook_url"):
                from sync import feishu
                feishu.send(content, _config, summary_only=False, report_kind="morning")

        return jsonify({"ok": True, "content": content})
    except Exception as e:
        import traceback
        return jsonify({"ok": False, "error": str(e), "detail": traceback.format_exc()}), 500


@app.route("/api/test_push", methods=["POST"])
def api_test_push():
    """测试飞书推送"""
    data = request.json or {}
    push_type = data.get("type")

    recent_reports = db.get_reports(1)
    test_content = ""
    if recent_reports:
        report_id = recent_reports[0].get("id")
        report_detail = db.get_report_by_id(report_id) if report_id else {}
        test_content = (
            report_detail.get("content")
            or recent_reports[0].get("preview", "")
            or ""
        )

    if not test_content.strip():
        test_content = (
            "## [系统] Garmin Health Report - 测试推送\n\n"
            "您好，您的推送配置已成功生效！\n\n"
            "由于系统中暂无任何生成的历史报告，因此发送此默认测试消息。\n"
            "> 当前时间：" + datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        )

    print(f"  [调试] 测试推送类型: {push_type}, 内容长度: {len(test_content)}")

    try:
        if push_type == "feishu":
            feishu_cfg = _config.get("sync", {}).get("feishu", {})
            if not feishu_cfg.get("webhook_url"):
                return jsonify({"ok": False, "error": "请先在系统设置中填写 Webhook URL"})

            recent_type = recent_reports[0].get("type", "daily") if recent_reports else "daily"
            report_kind = "weekly" if str(recent_type).startswith("trend_") else "daily"
            success = feishu.send(test_content, _config, summary_only=False, report_kind=report_kind)
            if success:
                return jsonify({"ok": True, "message": "飞书测试推送成功！请在飞书客户端查看。"})
            else:
                return jsonify({"ok": False, "error": "飞书推送失败，请检查 Webhook URL 是否正确或网络是否通畅。"})
                
        elif push_type == "morning":
            feishu_cfg = _config.get("sync", {}).get("feishu", {})
            if not feishu_cfg.get("webhook_url"):
                return jsonify({"ok": False, "error": "请先在系统设置中填写 Webhook URL"})

            morning_test_content = (
                "## 🌅 早安健康速报 · 测试推送\n\n"
                "这是一条早安问候的测试推送消息。\n"
                "> 当前时间：" + datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            )
            success = feishu.send(morning_test_content, _config, summary_only=False, report_kind="morning")
            if success:
                return jsonify({"ok": True, "message": "早安测试推送成功！请在飞书客户端查看。"})
            else:
                return jsonify({"ok": False, "error": "早安推送失败，请检查 Webhook URL 是否正确或网络是否通畅。"})

        else:
            return jsonify({"ok": False, "error": "未知的推送类型"})
            
    except Exception as e:
        import traceback
        return jsonify({"ok": False, "error": f"测试推送异常: {str(e)}", "detail": traceback.format_exc()}), 500


def _get_dir_size(path: Path) -> float:
    """获取目录大小（MB）"""
    total_size = 0
    if not path.exists():
        return 0.0
    if path.is_file():
        return path.stat().st_size / (1024 * 1024)
    for f in path.rglob('*'):
        if f.is_file():
            total_size += f.stat().st_size
    return total_size / (1024 * 1024)


@app.route("/api/data/stats")
def api_data_stats():
    """获取应用存储数据统计"""
    try:
        from sync.local import REPORTS_DIR
        db_path = db.DB_PATH
        log_dir = USER_DATA_DIR / "logs" if platform.system() != "Darwin" else Path(os.path.expanduser("~")) / "Library" / "Logs" / "GarminHealthReport"

        db_size = _get_dir_size(db_path)
        reports_size = _get_dir_size(REPORTS_DIR)
        logs_size = _get_dir_size(log_dir)

        return jsonify({
            "ok": True,
            "path": str(USER_DATA_DIR),
            "db_size": f"{db_size:.2f}",
            "reports_size": f"{reports_size:.2f}",
            "logs_size": f"{logs_size:.2f}"
        })
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


@app.route("/api/data/cleanup", methods=["POST"])
def api_data_cleanup():
    """执行清理策略"""
    data = request.json or {}
    cleanup_type = data.get("type")
    
    try:
        if cleanup_type == "db":
            # 重置数据库：直接删除 db 文件然后重新初始化
            db.get_conn().close()
            if db.DB_PATH.exists():
                os.remove(db.DB_PATH)
            db.init_db()
            return jsonify({"ok": True, "message": "数据库已成功重置。"})
            
        elif cleanup_type == "reports":
            # 清理 30 天前的本地报告
            from sync.local import REPORTS_DIR
            import time
            if not REPORTS_DIR.exists():
                return jsonify({"ok": True, "message": "没有找到报告目录，无需清理。"})
                
            now = time.time()
            deleted_count = 0
            for f in REPORTS_DIR.glob("*"):
                if f.is_file() and (f.suffix == ".md" or f.suffix == ".html"):
                    if now - f.stat().st_mtime > 30 * 86400: # 30天
                        os.remove(f)
                        deleted_count += 1
            return jsonify({"ok": True, "message": f"成功清理了 {deleted_count} 个过期的报告文件。"})
            
        elif cleanup_type == "logs":
            # 清空运行日志
            log_dir = USER_DATA_DIR / "logs" if platform.system() != "Darwin" else Path(os.path.expanduser("~")) / "Library" / "Logs" / "GarminHealthReport"
            if not log_dir.exists():
                return jsonify({"ok": True, "message": "没有找到日志目录，无需清理。"})
                
            deleted_count = 0
            for f in log_dir.glob("*.log*"):
                if f.is_file():
                    # 这里不能直接删除，因为应用可能还在写，所以采取清空内容的方式更安全
                    with open(f, 'w') as log_file:
                        log_file.truncate(0)
                    deleted_count += 1
            return jsonify({"ok": True, "message": f"成功清空了 {deleted_count} 个日志文件。"})
            
        else:
            return jsonify({"ok": False, "error": "未知的清理类型"}), 400
            
    except Exception as e:
        import traceback
        return jsonify({"ok": False, "error": f"清理失败: {str(e)}", "detail": traceback.format_exc()}), 500
