"""
报告生成引擎 - 模板驱动，结构一致
核心设计：报告结构由 YAML 模板定义，LLM 只负责每个板块的分析文本
不论用哪个模型，输出的报告结构都完全相同
"""
import sys
import yaml
import json
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional
from . import llm, db

if getattr(sys, 'frozen', False):
    BASE_DIR = Path(sys._MEIPASS)
else:
    BASE_DIR = Path(__file__).parent.parent

TEMPLATES_DIR = BASE_DIR / "templates"


# ── 辅助函数 ──────────────────────────────────────────────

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


def _pct(part, total):
    if not part or not total:
        return "—"
    return f"{part / total * 100:.0f}%"


def _fmt_speed(speed_mps):
    if not speed_mps or speed_mps == 0:
        return "—"
    return f"{speed_mps * 3.6:.1f}km/h"


def _fmt_optional_number(val, unit="", decimals=1):
    if val is None:
        return "—"
    return f"{val:.{decimals}f}{unit}" if isinstance(val, float) else f"{val}{unit}"


def _format_pool_length(pool_length, unit_info) -> str:
    if pool_length is None:
        return "—"
    if isinstance(unit_info, dict):
        unit_key = unit_info.get("unitKey")
        if unit_key == "meter":
            return f"{pool_length / 100:.0f}m"
    return str(pool_length)


def _format_activity_details(activities: list) -> str:
    if not activities:
        return "  今日无运动记录"

    blocks = []
    for index, activity in enumerate(activities, 1):
        raw = activity.get("raw_data", {}) or {}
        activity_type = activity.get("type", "")
        lines = [
            f"{index}. {activity.get('name', '运动')} ({activity_type or 'unknown'})",
            f"   - 时长: {_fmt(activity.get('duration_minutes'), '分钟', 0)}",
            f"   - 距离: {_fmt(activity.get('distance_km'), 'km')}",
            f"   - 平均心率: {_fmt(activity.get('avg_hr'), 'bpm', 0)}",
            f"   - 最大心率: {_fmt(activity.get('max_hr'), 'bpm', 0)}",
            f"   - 卡路里: {_fmt(activity.get('calories'), 'kcal', 0)}",
            f"   - 训练负荷: {_fmt(activity.get('training_load'), '', 1)}",
            f"   - 有氧训练效应: {_fmt(activity.get('training_effect'), '', 1)}",
            f"   - 无氧训练效应: {_fmt_optional_number(raw.get('anaerobicTrainingEffect'), '', 1)}",
            f"   - 平均速度: {_fmt_speed(raw.get('averageSpeed'))}",
            f"   - 最大速度: {_fmt_speed(raw.get('maxSpeed'))}",
            f"   - 身体电量变化: {_fmt_optional_number(raw.get('differenceBodyBattery'), '', 0)}",
        ]

        if activity_type == "running":
            lines.extend([
                f"   - 配速: {activity.get('avg_pace') or '—'}",
                f"   - 步数: {_fmt_optional_number(raw.get('steps'), '', 0)}",
                f"   - 平均步频: {_fmt_optional_number(raw.get('averageRunningCadenceInStepsPerMinute'), '步/分', 0)}",
                f"   - 最大步频: {_fmt_optional_number(raw.get('maxRunningCadenceInStepsPerMinute'), '步/分', 0)}",
                f"   - 平均步幅: {_fmt_optional_number(raw.get('avgStrideLength'), 'cm', 2)}",
                f"   - 平均触地时间: {_fmt_optional_number(raw.get('avgGroundContactTime'), 'ms', 0)}",
                f"   - 平均垂直振幅: {_fmt_optional_number(raw.get('avgVerticalOscillation'), 'cm', 1)}",
                f"   - 平均垂直比: {_fmt_optional_number(raw.get('avgVerticalRatio'), '%', 1)}",
                f"   - 平均功率: {_fmt_optional_number(raw.get('avgPower'), 'W', 0)}",
                f"   - 最大功率: {_fmt_optional_number(raw.get('maxPower'), 'W', 0)}",
                f"   - VO2max: {_fmt_optional_number(raw.get('vO2MaxValue'), '', 0)}",
                f"   - 圈数: {_fmt_optional_number(raw.get('lapCount'), '', 0)}",
            ])
        elif activity_type == "lap_swimming":
            pool_length = raw.get("poolLength")
            pool_unit = raw.get("unitOfPoolLength") or ""
            lines.extend([
                f"   - 平均划频: {_fmt_optional_number(raw.get('averageSwimCadenceInStrokesPerMinute'), '次/分', 0)}",
                f"   - 平均 SWOLF: {_fmt_optional_number(raw.get('averageSwolf'), '', 0)}",
                f"   - 平均每划距离: {_fmt_optional_number(raw.get('avgStrokeDistance'), 'm', 2)}",
                f"   - 平均划水次数: {_fmt_optional_number(raw.get('avgStrokes'), '次', 0)}",
                f"   - 总划水次数: {_fmt_optional_number(raw.get('strokes'), '次', 0)}",
                f"   - 泳池长度: {_format_pool_length(pool_length, pool_unit)}",
                f"   - 圈数: {_fmt_optional_number(raw.get('lapCount'), '', 0)}",
            ])
        elif activity_type == "indoor_cycling":
            lines.extend([
                f"   - 平均骑频: {_fmt_optional_number(raw.get('averageBikingCadence'), 'rpm', 0)}",
                f"   - 最大骑频: {_fmt_optional_number(raw.get('maxBikingCadence'), 'rpm', 0)}",
                f"   - 平均功率: {_fmt_optional_number(raw.get('avgPower'), 'W', 0)}",
                f"   - 最大功率: {_fmt_optional_number(raw.get('maxPower'), 'W', 0)}",
                f"   - 标准化功率: {_fmt_optional_number(raw.get('normPower'), 'W', 0)}",
                f"   - 圈数: {_fmt_optional_number(raw.get('lapCount'), '', 0)}",
            ])

        blocks.append("\n".join(lines))

    return "\n\n".join(blocks)


def _build_trend_activity_details(activities: list) -> str:
    if not activities:
        return "本周无运动记录。"

    lines = []
    for activity in activities:
        lines.append(
            f"- {activity.get('date', '—')} {activity.get('name', '运动')} ({activity.get('type', '—')}) "
            f"时长{_fmt(activity.get('duration_minutes'), '分钟', 0)} "
            f"距离{_fmt(activity.get('distance_km'), 'km')} "
            f"均心率{_fmt(activity.get('avg_hr'), 'bpm', 0)} "
            f"最大心率{_fmt(activity.get('max_hr'), 'bpm', 0)} "
            f"训练负荷{_fmt(activity.get('training_load'), '', 1)} "
            f"有氧效应{_fmt(activity.get('training_effect'), '', 1)} "
            f"配速{activity.get('avg_pace') or '—'}"
        )
    return "\n".join(lines)


# ── 数据变量填充 ─────────────────────────────────────────

def _find_previous_weight(target_date: date) -> Optional[float]:
    for days_back in range(1, 31):
        previous_date = target_date - timedelta(days=days_back)
        previous = db.get_daily_data(previous_date.strftime("%Y-%m-%d"))
        value = previous.get("weight")
        if value is not None:
            return float(value)
    return None


def _get_recent_weight_points(target_date: date, days: int = 14) -> list:
    points = []
    for days_back in range(days - 1, -1, -1):
        current_date = target_date - timedelta(days=days_back)
        row = db.get_daily_data(current_date.strftime("%Y-%m-%d"))
        value = row.get("weight")
        if value is not None:
            points.append((current_date, float(value)))
    return points


def _build_variables(target_date: date, data: dict, config: dict) -> dict:
    """将原始数据转为模板变量"""
    s = data.get("sleep", {})
    stats = data.get("stats", {})
    hr = data.get("heart_rate", {})
    hrv = data.get("hrv", {})
    stress = data.get("stress", {})
    weight = data.get("weight", {})
    readiness = data.get("readiness", {})
    respiration = data.get("respiration", {})
    pulse_ox = data.get("pulse_ox", {})
    hydration = data.get("hydration", {})
    training_status = data.get("training_status", {})
    intensity_minutes = data.get("intensity_minutes", {})
    floors = data.get("floors", {})
    profile = data.get("profile", {})
    race_predictions = data.get("race_predictions", {})
    activities = data.get("activities", [])
    current_weight = weight.get("weight_kg")
    previous_weight = _find_previous_weight(target_date)
    recent_weight_points = _get_recent_weight_points(target_date, 14)
    garmin_weight_trend = data.get("weight_trend") or []
    if garmin_weight_trend:
        recent_weight_points = [
            (date.fromisoformat(item["date"]), float(item["weight_kg"]))
            for item in garmin_weight_trend
            if item.get("date") and item.get("weight_kg") is not None
        ]
        if previous_weight is None and len(recent_weight_points) >= 2:
            previous_weight = recent_weight_points[-2][1]
    if current_weight is not None:
        if recent_weight_points and recent_weight_points[-1][0] == target_date:
            recent_weight_points[-1] = (target_date, float(current_weight))
        else:
            recent_weight_points.append((target_date, float(current_weight)))
    weight_delta = None
    if current_weight is not None and previous_weight is not None:
        weight_delta = current_weight - previous_weight

    sleep_total = s.get("duration_seconds") or 0

    # 运动记录文本
    activities_enriched = []
    for activity in activities:
        raw_data = {}
        raw_json = activity.get("raw_json")
        if raw_json:
            try:
                raw_data = json.loads(raw_json)
            except Exception:
                raw_data = {}
        activities_enriched.append({**activity, "raw_data": raw_data})

    acts_text = _format_activity_details(activities_enriched)

    # 数据摘要（传给需要全局视角的板块）
    summary = (
        f"睡眠评分{_fmt(s.get('score'),'分',0)} 时长{_duration(sleep_total)} | "
        f"静息心率{_fmt(hr.get('resting'),'bpm',0)} HRV{_fmt(hrv.get('last_night'),'ms',0)} | "
        f"压力{_fmt(stress.get('avg'),'',0)} | "
        f"步数{_fmt(stats.get('steps'),'',0)} | "
        f"身体电量充{_fmt(stats.get('body_battery_charged'),'',0)}/耗{_fmt(stats.get('body_battery_drained'),'',0)} | "
        f"训练准备度{_fmt(readiness.get('score'),'分',0)}({readiness.get('level','—')}) | "
        f"周内强度分钟{_fmt(intensity_minutes.get('weekly_total'),'',0)} | "
        f"VO2max{_fmt((training_status.get('vo2max_running') or {}).get('vo2MaxValue'),'',0)}"
    )
    if current_weight is not None:
        summary += f" | 体重{_fmt(current_weight,'kg')}"
    if weight_delta is not None:
        summary += f"(较上次{'+' if weight_delta >= 0 else ''}{weight_delta:.1f}kg)"

    if current_weight is None:
        weight_change_text = "今日无体重数据，无法评估体重变化。"
    elif previous_weight is None:
        weight_change_text = f"今日体重为{current_weight:.1f}kg，但暂无历史体重记录可用于比较。"
    elif abs(weight_delta) < 0.1:
        weight_change_text = f"今日体重{current_weight:.1f}kg，较上一条记录{previous_weight:.1f}kg基本持平。"
    elif weight_delta > 0:
        weight_change_text = f"今日体重{current_weight:.1f}kg，较上一条记录{previous_weight:.1f}kg上升{abs(weight_delta):.1f}kg。"
    else:
        weight_change_text = f"今日体重{current_weight:.1f}kg，较上一条记录{previous_weight:.1f}kg下降{abs(weight_delta):.1f}kg。"

    if current_weight is None:
        weight_trend_text = "近两周缺少可用体重记录，无法判断体重趋势。"
    elif len(recent_weight_points) < 2:
        weight_trend_text = f"目前仅记录到 {current_weight:.1f}kg，体重趋势样本不足。"
    else:
        start_weight = recent_weight_points[0][1]
        end_weight = recent_weight_points[-1][1]
        trend_delta = end_weight - start_weight
        if abs(trend_delta) < 0.3:
            direction = "整体持平"
        elif trend_delta > 0:
            direction = "整体上升"
        else:
            direction = "整体下降"
        weight_trend_text = (
            f"近{(recent_weight_points[-1][0] - recent_weight_points[0][0]).days + 1}天体重由"
            f"{start_weight:.1f}kg 变化到 {end_weight:.1f}kg，{direction}"
            f"{abs(trend_delta):.1f}kg。"
        )

    return {
        # 睡眠
        "sleep_score": _fmt(s.get("score"), "分", 0),
        "sleep_duration": _duration(sleep_total),
        "deep_sleep": _duration(s.get("deep_seconds")),
        "rem_sleep": _duration(s.get("rem_seconds")),
        "light_sleep": _duration(s.get("light_seconds")),
        "deep_pct": _pct(s.get("deep_seconds"), sleep_total),
        "rem_pct": _pct(s.get("rem_seconds"), sleep_total),
        "spo2": _fmt(s.get("avg_spo2"), "%"),
        "respiration": _fmt(s.get("avg_respiration"), "次/分"),
        "respiration_low": _fmt(respiration.get("lowest"), "次/分"),
        "respiration_high": _fmt(respiration.get("highest"), "次/分"),
        "respiration_sleep": _fmt(respiration.get("avg_sleep"), "次/分"),
        # 身体电量
        "bb_charged": _fmt(stats.get("body_battery_charged"), "", 0),
        "bb_drained": _fmt(stats.get("body_battery_drained"), "", 0),
        "bb_high": _fmt(data.get("body_battery", {}).get("high"), "", 0),
        "bb_low": _fmt(data.get("body_battery", {}).get("low"), "", 0),
        # 心率 & HRV
        "resting_hr": _fmt(hr.get("resting"), "", 0),
        "hrv_last_night": _fmt(hrv.get("last_night"), "", 0),
        "hrv_weekly": _fmt(hrv.get("weekly_avg"), "", 0),
        "hrv_status": hrv.get("status", "—"),
        "pulse_ox_avg": _fmt(pulse_ox.get("average"), "%"),
        "pulse_ox_latest": _fmt(pulse_ox.get("latest"), "%"),
        # 压力
        "avg_stress": _fmt(stress.get("avg"), "", 0),
        "max_stress": _fmt(stress.get("max"), "", 0),
        "stress_duration": _fmt(stress.get("stress_duration"), "", 0),
        "rest_duration": _fmt(stress.get("rest_duration"), "", 0),
        # 训练准备度
        "readiness_score": _fmt(readiness.get("score"), "", 0),
        "readiness_level": readiness.get("level", "—"),
        # 活动
        "steps": _fmt(stats.get("steps"), "", 0),
        "active_cal": _fmt(stats.get("active_calories"), "", 0),
        "moderate_min": _fmt(stats.get("moderate_intensity_minutes"), "", 0),
        "vigorous_min": _fmt(stats.get("vigorous_intensity_minutes"), "", 0),
        "daily_intensity_total": _fmt(intensity_minutes.get("daily_total"), "", 0),
        "weekly_intensity_total": _fmt(intensity_minutes.get("weekly_total"), "", 0),
        "floors_up": _fmt(floors.get("floors_ascended") or stats.get("floors_climbed"), "", 0),
        "floors_down": _fmt(floors.get("floors_descended") or stats.get("floors_descended"), "", 0),
        "activities_text": acts_text,
        "hydration_value": _fmt(hydration.get("value_ml"), "ml", 0),
        "hydration_goal": _fmt(hydration.get("goal_ml"), "ml", 0),
        "hydration_sweat_loss": _fmt(hydration.get("sweat_loss_ml"), "ml", 0),
        "training_status_label": training_status.get("status") or "—",
        "training_status_feedback": training_status.get("status_feedback") or "—",
        "vo2max_running": _fmt((training_status.get("vo2max_running") or {}).get("vo2MaxValue"), "", 0),
        "vo2max_cycling": _fmt((training_status.get("vo2max_cycling") or {}).get("vo2MaxValue"), "", 0),
        "race_5k": race_predictions.get("5k") or "—",
        "race_10k": race_predictions.get("10k") or "—",
        "profile_timezone": profile.get("time_zone") or "—",
        # 体重
        "weight": _fmt(current_weight, ""),
        "bmi": _fmt(weight.get("bmi")),
        "body_fat": _fmt(weight.get("body_fat_percent"), ""),
        "has_weight": bool(current_weight),
        "previous_weight": _fmt(previous_weight, "kg") if previous_weight is not None else "—",
        "weight_change_value": (
            f"{weight_delta:+.1f}kg" if weight_delta is not None else "—"
        ),
        "weight_change_text": weight_change_text,
        "weight_trend_text": weight_trend_text,
        "has_weight_change": weight_delta is not None,
        # 全局
        "data_summary": summary,
        "user_focus": config.get("report", {}).get("focus", "综合分析，给出训练和恢复建议"),
    }


def _fill_template(text: str, variables: dict) -> str:
    """将模板中的 {{变量}} 替换为实际值"""
    for key, val in variables.items():
        text = text.replace("{{" + key + "}}", str(val))
    return text


# ── 模板加载 ─────────────────────────────────────────────

def list_templates() -> list:
    """列出所有可用模板"""
    templates = []
    for f in sorted(TEMPLATES_DIR.glob("*.yaml")):
        try:
            with open(f, encoding="utf-8") as fp:
                t = yaml.safe_load(fp)
                kind = "trend" if f.name.startswith("trend_") else "daily"
                templates.append({
                    "file": f.name,
                    "name": t.get("name", f.stem),
                    "description": t.get("description", ""),
                    "kind": kind,
                })
        except Exception:
            pass
    return templates


def load_template(filename: str) -> dict:
    path = TEMPLATES_DIR / filename
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


# ── 报告生成核心 ─────────────────────────────────────────

def generate_daily_report(
    target_date: date,
    config: dict,
    model: Optional[str] = None,
    template_file: str = "daily_default.yaml"
) -> str:
    """生成结构化日报"""
    from .garmin import collect_all, init_garmin

    # 初始化 Garmin
    g_cfg = config.get("garmin", {})
    init_garmin(g_cfg.get("email", ""), g_cfg.get("password", ""), g_cfg.get("is_cn", True))

    # 拉取数据
    data = collect_all(target_date, config)

    # 存入数据库
    _save_to_db(target_date, data)

    # 构建模板变量
    variables = _build_variables(target_date, data, config)

    # 加载模板
    template = load_template(template_file)
    system_role = template.get("system_role", "")

    # 逐板块生成
    model_name = model or config.get("llm", {}).get("default", "deepseek")
    report_date = target_date.strftime("%Y-%m-%d")
    weekday = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"][target_date.weekday()]

    sections_md = []
    sections_md.append(f"# {template.get('name', '健康日报')} · {report_date} {weekday}\n")
    sections_md.append(
        f"> 生成时间：{datetime.now().strftime('%H:%M')}　"
        f"模型：{model_name}　"
        f"模板：{template.get('name', template_file)}\n"
    )
    sections_md.append("---\n")

    current_group = None
    for section in template.get("sections", []):
        sid = section.get("id", "")
        title = section.get("title", "")
        icon = section.get("icon", "")
        group = section.get("group")
        group_title = section.get("group_title")

        # 条件渲染
        condition = section.get("condition")
        if condition and not variables.get(condition):
            continue

        if group and group != current_group:
            current_group = group
            if group_title:
                sections_md.append(f"## {group_title}\n")

        print(f"\n[AI] 正在生成 {title} ({sid})...")

        prompt = _fill_template(section.get("prompt", ""), variables)
        full_prompt = f"{system_role}\n\n---\n\n{prompt}\n\n请直接输出分析内容，不要重复标题，不要使用一级标题（#），用段落或短列表呈现。"

        analysis = llm.chat(full_prompt, config, model_name)

        heading_level = "###" if group else "##"
        sections_md.append(f"{heading_level} {icon} {title}\n")
        sections_md.append(analysis.strip())
        sections_md.append("")

    full_report = "\n\n".join(sections_md)

    # 保存报告
    db.save_report(report_date, "daily", full_report, model_name)
    print("- 日报生成完成")
    return full_report


def generate_trend_report(
    days: int,
    config: dict,
    model: Optional[str] = None,
    template_file: str = "trend_weekly.yaml"
) -> str:
    """生成趋势报告"""
    print(f"\n📊 生成最近 {days} 天趋势报告...")

    trend_data = db.get_trend_data(days)
    activities = db.get_recent_activities(days)

    if not trend_data:
        return "# 趋势报告\n\n暂无足够数据。请先生成几天的日报来积累数据。"

    detailed_days = []
    for item in reversed(trend_data):
        detailed = db.get_daily_data(item["date"])
        if detailed:
            detailed_days.append(detailed)

    rows = []
    for d in detailed_days:
        rows.append(
            f"| {d['date']} | {_fmt(d.get('sleep_score'),'',0)} | "
            f"{_fmt(d.get('sleep_duration'),'h',1)} | "
            f"{_fmt(d.get('resting_hr'),'',0)} | "
            f"{_fmt(d.get('avg_hr'),'',0)} | "
            f"{_fmt(d.get('hrv_last_night'),'',0)} | "
            f"{_fmt(d.get('avg_stress'),'',0)} | "
            f"{_fmt(d.get('steps'),'',0)} | "
            f"{_fmt(d.get('active_calories'),'',0)} | "
            f"{_fmt(d.get('weight'),'')} | "
            f"{_fmt(d.get('body_fat'),'')} | "
            f"{_fmt(d.get('training_readiness'),'',0)} |"
        )
    trend_table = (
        "| 日期 | 睡眠分 | 睡眠时长 | 静息心率 | 平均心率 | HRV | 压力 | 步数 | 活跃卡路里 | 体重 | 体脂率 | 训练准备度 |\n"
        "|------|--------|----------|----------|----------|-----|------|------|------------|------|--------|--------------|\n" +
        "\n".join(rows)
    )

    sleep_scores = [d.get("sleep_score") for d in detailed_days if d.get("sleep_score") is not None]
    sleep_hours = [d.get("sleep_duration") for d in detailed_days if d.get("sleep_duration") is not None]
    resting_hrs = [d.get("resting_hr") for d in detailed_days if d.get("resting_hr") is not None]
    hrv_values = [d.get("hrv_last_night") for d in detailed_days if d.get("hrv_last_night") is not None]
    stress_values = [d.get("avg_stress") for d in detailed_days if d.get("avg_stress") is not None]
    step_values = [d.get("steps") for d in detailed_days if d.get("steps") is not None]
    weight_values = [d.get("weight") for d in detailed_days if d.get("weight") is not None]
    readiness_values = [d.get("training_readiness") for d in detailed_days if d.get("training_readiness") is not None]

    weekly_stats = (
        f"周均睡眠评分 {_fmt(sum(sleep_scores) / len(sleep_scores), '', 1) if sleep_scores else '—'} | "
        f"周均睡眠时长 {_fmt(sum(sleep_hours) / len(sleep_hours), 'h', 1) if sleep_hours else '—'} | "
        f"周均静息心率 {_fmt(sum(resting_hrs) / len(resting_hrs), '', 1) if resting_hrs else '—'} | "
        f"周均 HRV {_fmt(sum(hrv_values) / len(hrv_values), '', 1) if hrv_values else '—'} | "
        f"周均压力 {_fmt(sum(stress_values) / len(stress_values), '', 1) if stress_values else '—'} | "
        f"周均步数 {_fmt(sum(step_values) / len(step_values), '', 0) if step_values else '—'} | "
        f"周均训练准备度 {_fmt(sum(readiness_values) / len(readiness_values), '', 1) if readiness_values else '—'}"
    )

    acts_summary = (
        f"共 {len(activities)} 次运动, "
        f"总距离 {sum(a.get('distance_km') or 0 for a in activities):.1f}km, "
        f"总时长 {sum(a.get('duration_minutes') or 0 for a in activities):.0f}分钟, "
        f"总训练负荷 {sum(a.get('training_load') or 0 for a in activities):.1f}"
    )

    variables = {
        "trend_table": trend_table,
        "weekly_stats": weekly_stats,
        "activities_summary": acts_summary,
        "activities_detail": _build_trend_activity_details(activities),
        "weight_trend_note": (
            f"本周体重从 {weight_values[0]:.1f}kg 变为 {weight_values[-1]:.1f}kg。"
            if len(weight_values) >= 2 else "本周体重数据不足以判断趋势。"
        ),
        "days": str(days),
    }

    # 加载模板
    template = load_template(template_file)
    system_role = template.get("system_role", "")
    model_name = model or config.get("llm", {}).get("default", "deepseek")

    sections_md = [
        f"# {template.get('name', '趋势报告')} · {date.today()}\n",
        f"> 数据范围：最近 {days} 天　模型：{model_name}\n",
        "---\n",
    ]

    for section in template.get("sections", []):
        title = section.get("title", "")
        icon = section.get("icon", "")
        print(f"  → 生成: {icon} {title}")

        prompt = _fill_template(section.get("prompt", ""), variables)
        full_prompt = f"{system_role}\n\n---\n\n{prompt}\n\n请直接输出分析内容，不要重复标题，不要使用一级标题（#），用段落或短列表呈现。"
        analysis = llm.chat(full_prompt, config, model_name)

        sections_md.append(f"## {icon} {title}\n")
        sections_md.append(analysis.strip())
        sections_md.append("")

    full_report = "\n\n".join(sections_md)
    db.save_report(date.today().strftime("%Y-%m-%d"), f"trend_{days}d", full_report, model_name)
    print("- 趋势报告生成完成")
    return full_report


# ── 数据持久化 ──────────────────────────────────────────

def _save_to_db(target_date: date, data: dict):
    s = data.get("sleep", {})
    stats = data.get("stats", {})
    hr = data.get("heart_rate", {})
    hrv = data.get("hrv", {})
    stress = data.get("stress", {})
    w = data.get("weight", {})
    r = data.get("readiness", {})

    db.save_daily_data(target_date.strftime("%Y-%m-%d"), {
        "sleep_score": s.get("score"),
        "sleep_duration": (s.get("duration_seconds") or 0) / 3600,
        "deep_sleep": (s.get("deep_seconds") or 0) / 3600,
        "rem_sleep": (s.get("rem_seconds") or 0) / 3600,
        "light_sleep": (s.get("light_seconds") or 0) / 3600,
        "body_battery_high": data.get("body_battery", {}).get("high"),
        "body_battery_low": data.get("body_battery", {}).get("low"),
        "resting_hr": hr.get("resting"),
        "avg_hr": hr.get("avg"),
        "hrv_weekly_avg": hrv.get("weekly_avg"),
        "hrv_last_night": hrv.get("last_night"),
        "avg_stress": stress.get("avg"),
        "steps": stats.get("steps"),
        "active_calories": stats.get("active_calories"),
        "total_calories": stats.get("total_calories"),
        "weight": w.get("weight_kg"),
        "body_fat": w.get("body_fat_percent"),
        "spo2_avg": s.get("avg_spo2"),
        "respiration_avg": s.get("avg_respiration"),
        "training_readiness": r.get("score"),
        "raw_json": json.dumps(data, ensure_ascii=False),
    })

    for act in data.get("activities", []):
        db.save_activity(act)
