"""
数据库模块 - 使用 SQLite 存储历史健康数据
"""
import sqlite3
import json
import os
from pathlib import Path

# 获取用户主目录下的应用数据文件夹 (macOS 商业级规范路径)
import platform
if platform.system() == "Darwin":
    USER_DATA_DIR = Path(os.path.expanduser("~")) / "Library" / "Application Support" / "GarminHealthReport"
else:
    USER_DATA_DIR = Path(os.path.expanduser("~")) / ".garmin-health-report"

USER_DATA_DIR.mkdir(exist_ok=True, parents=True)
DB_PATH = USER_DATA_DIR / "health.db"


def get_conn():
    DB_PATH.parent.mkdir(exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_conn() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS daily_data (
            date TEXT PRIMARY KEY,
            sleep_score REAL,
            sleep_duration REAL,
            deep_sleep REAL,
            rem_sleep REAL,
            light_sleep REAL,
            body_battery_high REAL,
            body_battery_low REAL,
            resting_hr REAL,
            avg_hr REAL,
            hrv_weekly_avg REAL,
            hrv_last_night REAL,
            avg_stress REAL,
            steps INTEGER,
            active_calories REAL,
            total_calories REAL,
            weight REAL,
            body_fat REAL,
            spo2_avg REAL,
            respiration_avg REAL,
            training_readiness REAL,
            raw_json TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS activities (
            id TEXT PRIMARY KEY,
            date TEXT,
            name TEXT,
            type TEXT,
            duration_minutes REAL,
            distance_km REAL,
            avg_hr REAL,
            max_hr REAL,
            calories REAL,
            training_effect REAL,
            training_load REAL,
            avg_pace TEXT,
            raw_json TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TEXT,
            type TEXT,
            content TEXT,
            model TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE INDEX IF NOT EXISTS idx_daily_data_date ON daily_data(date);
        CREATE INDEX IF NOT EXISTS idx_activities_date ON activities(date);
        CREATE INDEX IF NOT EXISTS idx_reports_date ON reports(date);
        """)
    print("- 数据库初始化完成")


def save_daily_data(date_str: str, data: dict):
    with get_conn() as conn:
        conn.execute("""
        INSERT OR REPLACE INTO daily_data (
            date, sleep_score, sleep_duration, deep_sleep, rem_sleep, light_sleep,
            body_battery_high, body_battery_low, resting_hr, avg_hr,
            hrv_weekly_avg, hrv_last_night, avg_stress, steps,
            active_calories, total_calories, weight, body_fat,
            spo2_avg, respiration_avg, training_readiness, raw_json
        ) VALUES (
            :date, :sleep_score, :sleep_duration, :deep_sleep, :rem_sleep, :light_sleep,
            :body_battery_high, :body_battery_low, :resting_hr, :avg_hr,
            :hrv_weekly_avg, :hrv_last_night, :avg_stress, :steps,
            :active_calories, :total_calories, :weight, :body_fat,
            :spo2_avg, :respiration_avg, :training_readiness, :raw_json
        )
        """, {"date": date_str, **data})


def save_activity(activity: dict):
    with get_conn() as conn:
        conn.execute("""
        INSERT OR REPLACE INTO activities (
            id, date, name, type, duration_minutes, distance_km,
            avg_hr, max_hr, calories, training_effect, training_load,
            avg_pace, raw_json
        ) VALUES (
            :id, :date, :name, :type, :duration_minutes, :distance_km,
            :avg_hr, :max_hr, :calories, :training_effect, :training_load,
            :avg_pace, :raw_json
        )
        """, activity)


def save_report(date_str: str, report_type: str, content: str, model: str):
    with get_conn() as conn:
        conn.execute("""
        INSERT INTO reports (date, type, content, model)
        VALUES (?, ?, ?, ?)
        """, (date_str, report_type, content, model))


def get_daily_data(date_str: str) -> dict:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM daily_data WHERE date = ?", (date_str,)
        ).fetchone()
        return dict(row) if row else {}


def get_trend_data(days: int = 30) -> list:
    with get_conn() as conn:
        rows = conn.execute("""
        SELECT date, sleep_score, sleep_duration, deep_sleep, rem_sleep, light_sleep,
               body_battery_high, body_battery_low, resting_hr, avg_hr,
               hrv_weekly_avg, hrv_last_night, avg_stress, steps,
               active_calories, total_calories, weight, body_fat,
               spo2_avg, respiration_avg, training_readiness, raw_json
        FROM daily_data
        ORDER BY date DESC
        LIMIT ?
        """, (days,)).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            raw_json = item.pop("raw_json", None)
            raw = {}
            if raw_json:
                try:
                    raw = json.loads(raw_json)
                except Exception:
                    raw = {}

            body_battery = raw.get("body_battery", {})
            hydration = raw.get("hydration", {})
            pulse_ox = raw.get("pulse_ox", {})
            respiration = raw.get("respiration", {})
            intensity = raw.get("intensity_minutes", {})
            training_status = raw.get("training_status", {})
            stats = raw.get("stats", {})
            weight = raw.get("weight", {})

            item["body_battery_high"] = item.get("body_battery_high") if item.get("body_battery_high") is not None else body_battery.get("high")
            item["body_battery_low"] = item.get("body_battery_low") if item.get("body_battery_low") is not None else body_battery.get("low")
            item["body_battery_charged"] = body_battery.get("charged") if body_battery.get("charged") is not None else stats.get("body_battery_charged")
            item["body_battery_drained"] = body_battery.get("drained") if body_battery.get("drained") is not None else stats.get("body_battery_drained")
            item["spo2_avg"] = item.get("spo2_avg") if item.get("spo2_avg") is not None else pulse_ox.get("average")
            item["respiration_avg"] = item.get("respiration_avg") if item.get("respiration_avg") is not None else respiration.get("avg_sleep") or respiration.get("avg_waking")
            item["hydration_value"] = hydration.get("value_ml")
            item["hydration_goal"] = hydration.get("goal_ml")
            item["hydration_sweat_loss"] = hydration.get("sweat_loss_ml")
            item["daily_intensity_total"] = intensity.get("daily_total")
            item["weekly_intensity_total"] = intensity.get("weekly_total")
            item["floors_up"] = raw.get("floors", {}).get("floors_ascended") or stats.get("floors_climbed")
            item["floors_down"] = raw.get("floors", {}).get("floors_descended") or stats.get("floors_descended")
            item["vo2max_running"] = (training_status.get("vo2max_running") or {}).get("vo2MaxValue")
            item["training_status"] = training_status.get("status")
            item["weight_source"] = weight.get("source_type")
            result.append(item)
        return result


def get_recent_activities(days: int = 30) -> list:
    with get_conn() as conn:
        rows = conn.execute("""
        SELECT * FROM activities
        WHERE date >= date('now', '-' || ? || ' days')
        ORDER BY date DESC
        """, (days,)).fetchall()
        return [dict(r) for r in rows]


def get_reports(limit: int = 30) -> list:
    with get_conn() as conn:
        rows = conn.execute("""
        SELECT id, date, type, model, created_at,
               substr(content, 1, 200) as preview
        FROM reports
        ORDER BY created_at DESC
        LIMIT ?
        """, (limit,)).fetchall()
        return [dict(r) for r in rows]


def get_report_by_id(report_id: int) -> dict:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM reports WHERE id = ?", (report_id,)
        ).fetchone()
        return dict(row) if row else {}
