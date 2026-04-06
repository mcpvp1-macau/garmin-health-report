"""
早安问候模块 - 轻量级晨间推送
只拉取睡眠、HRV、身体电量、训练准备度 4 项恢复相关数据，
结合 LLM 生成简短的晨间训练建议，通过飞书推送。
不写入 daily_data 表（避免和日报的完整写入冲突）。
"""
import sys
import yaml
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional

from . import llm

if getattr(sys, 'frozen', False):
    BASE_DIR = Path(sys._MEIPASS)
else:
    BASE_DIR = Path(__file__).parent.parent

TEMPLATES_DIR = BASE_DIR / "templates"


def _fmt(val, unit="", decimals=1, fallback="—"):
    if val is None:
        return fallback
    if isinstance(val, float):
        return f"{val:.{decimals}f}{unit}"
    return f"{val}{unit}"


def _duration(seconds):
    if not seconds:
        return "—"
    h, m = int(seconds // 3600), int((seconds % 3600) // 60)
    return f"{h}h{m:02d}m"


def collect_morning_data(config: dict) -> dict:
    """只拉取晨间所需的 4 项轻量数据"""
    from .garmin import init_garmin, get_sleep, get_hrv, get_body_battery, get_training_readiness

    g_cfg = config.get("garmin", {})
    init_garmin(g_cfg.get("email", ""), g_cfg.get("password", ""), g_cfg.get("is_cn", True))

    # 早安关注的是"昨晚的恢复数据"，数据挂在今天的日期下
    today = date.today()

    print(f"\n[早安] 正在拉取 {today} 的晨间数据...")

    print("  - 睡眠数据")
    sleep = get_sleep(today)

    print("  - HRV 数据")
    hrv = get_hrv(today)

    print("  - 身体电量")
    body_battery = get_body_battery(today)

    print("  - 训练准备度")
    readiness = get_training_readiness(today)

    print("- 晨间数据拉取完成\n")

    return {
        "sleep": sleep,
        "hrv": hrv,
        "body_battery": body_battery,
        "readiness": readiness,
    }


def _build_morning_variables(data: dict, config: dict) -> dict:
    """将晨间数据转为模板变量"""
    s = data.get("sleep", {})
    hrv = data.get("hrv", {})
    bb = data.get("body_battery", {})
    readiness = data.get("readiness", {})
    sleep_total = s.get("duration_seconds") or 0

    return {
        # 睡眠
        "sleep_score": _fmt(s.get("score"), "分", 0),
        "sleep_duration": _duration(sleep_total),
        "deep_sleep": _duration(s.get("deep_seconds")),
        "rem_sleep": _duration(s.get("rem_seconds")),
        "light_sleep": _duration(s.get("light_seconds")),
        "spo2": _fmt(s.get("avg_spo2"), "%"),
        "respiration": _fmt(s.get("avg_respiration"), "次/分"),
        # HRV
        "hrv_last_night": _fmt(hrv.get("last_night"), "", 0),
        "hrv_weekly": _fmt(hrv.get("weekly_avg"), "", 0),
        "hrv_status": hrv.get("status", "—"),
        # 身体电量
        "bb_high": _fmt(bb.get("high"), "", 0),
        "bb_low": _fmt(bb.get("low"), "", 0),
        "bb_charged": _fmt(bb.get("charged"), "", 0),
        "bb_start": _fmt(bb.get("start_level"), "", 0),
        # 训练准备度
        "readiness_score": _fmt(readiness.get("score"), "", 0),
        "readiness_level": readiness.get("level", "—"),
        "readiness_feedback": readiness.get("feedback", "—"),
        # 用户关注点
        "user_focus": config.get("report", {}).get("focus", "综合分析，给出训练和恢复建议"),
        # 日期
        "today": date.today().strftime("%Y-%m-%d"),
        "weekday": ["周一", "周二", "周三", "周四", "周五", "周六", "周日"][date.today().weekday()],
    }


def _fill_template(text: str, variables: dict) -> str:
    for key, val in variables.items():
        text = text.replace("{{" + key + "}}", str(val))
    return text


def generate_morning_greeting(
    config: dict,
    model: Optional[str] = None,
    template_file: str = "morning_greeting.yaml"
) -> str:
    """生成早安问候"""
    print("=" * 50)
    print("  🌅 早安问候生成中...")
    print("=" * 50)

    # 拉取晨间轻量数据
    data = collect_morning_data(config)

    # 构建模板变量
    variables = _build_morning_variables(data, config)

    # 加载模板
    template_path = TEMPLATES_DIR / template_file
    with open(template_path, encoding="utf-8") as f:
        template = yaml.safe_load(f)

    system_role = template.get("system_role", "")
    model_name = model or config.get("llm", {}).get("default", "deepseek")

    # 只有一个板块，一次 LLM 调用
    section = template.get("sections", [{}])[0]
    prompt = _fill_template(section.get("prompt", ""), variables)
    full_prompt = f"{system_role}\n\n---\n\n{prompt}"

    print(f"  [AI] 正在生成早安问候...")
    greeting_text = llm.chat(full_prompt, config, model_name)

    # 拼装最终输出
    header = f"# 🌅 早安健康速报 · {variables['today']} {variables['weekday']}\n"
    full_greeting = f"{header}\n{greeting_text.strip()}"

    print("- 早安问候生成完成")
    return full_greeting
