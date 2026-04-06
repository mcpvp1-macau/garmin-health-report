"""
Garmin 数据拉取模块
支持中国区（garmin.cn）和国际区（garmin.com）
"""
import json
from datetime import date, datetime, timedelta
from typing import Optional
import garth


def init_garmin(email: str, password: str, is_cn: bool = True):
    """初始化 Garmin 连接，优先使用已保存的 Token"""
    try:
        # 尝试使用已保存的 Token
        garth.resume("~/.garminconnect")
        print("- 使用已保存的 Token 登录佳明")
    except Exception:
        # Token 不存在或过期，重新登录
        domain = "garmin.cn" if is_cn else "garmin.com"
        garth.configure(domain=domain)
        garth.login(email, password)
        garth.save("~/.garminconnect")
        print("- 佳明账号登录成功")

    if is_cn:
        garth.configure(domain="garmin.cn")


def _garmin_get(path: str, params: dict = None, quiet: bool = False) -> dict:
    """统一 GET 请求封装"""
    try:
        resp = garth.connectapi(path, params=params)
        return resp if resp else {}
    except Exception as e:
        if not quiet:
            print(f"  [警告] 请求失败 {path}: {e}")
        return {}


def _garmin_get_first(candidates):
    for path, params in candidates:
        data = _garmin_get(path, params=params, quiet=True)
        if data:
            return data
    return {}


def _sum_by_key(items, key: str):
    total = 0
    for item in items or []:
        value = item.get(key)
        if isinstance(value, (int, float)):
            total += value
    return total


def _safe_round(value, digits=1):
    if value is None:
        return None
    return round(value, digits)


def _extract_latest_weight_entry(data: dict, date_str: str) -> dict:
    latest = None

    if "dateWeightList" in data:
        entries = data["dateWeightList"] or []
        latest = entries[-1] if entries else None
    elif "dailyWeightSummaries" in data:
        summaries = data.get("dailyWeightSummaries") or []
        for summary in summaries:
            if summary.get("summaryDate") == date_str and summary.get("latestWeight"):
                latest = summary.get("latestWeight")
                break

    return latest or {}


def get_sleep(target_date: date) -> dict:
    date_str = target_date.strftime("%Y-%m-%d")
    data = _garmin_get_first([
        (f"/wellness-service/wellness/dailySleepData/{garth.client.username}", {"date": date_str, "nonSleepBufferMinutes": 60}),
        ("/wellness-service/wellness/dailySleepData", {"date": date_str, "nonSleepBufferMinutes": 60}),
    ])
    if not data or "dailySleepDTO" not in data:
        return {}

    dto = data["dailySleepDTO"]
    return {
        "score": dto.get("sleepScores", {}).get("overall", {}).get("value"),
        "duration_seconds": dto.get("sleepTimeSeconds"),
        "deep_seconds": dto.get("deepSleepSeconds"),
        "rem_seconds": dto.get("remSleepSeconds"),
        "light_seconds": dto.get("lightSleepSeconds"),
        "awake_seconds": dto.get("awakeSleepSeconds"),
        "avg_spo2": dto.get("averageSpO2Value"),
        "avg_respiration": dto.get("averageRespirationValue"),
        "sleep_start_gmt": dto.get("sleepStartTimestampGMT"),
        "sleep_end_gmt": dto.get("sleepEndTimestampGMT"),
        "sleep_need_seconds": dto.get("sleepScores", {}).get("sleepNeed", {}).get("value"),
        "sleep_debt_seconds": dto.get("sleepScores", {}).get("sleepDebt", {}).get("value"),
        "restless_moments_count": dto.get("restlessMomentsCount"),
        "awake_count": dto.get("awakeCount"),
    }


def get_body_battery(target_date: date) -> dict:
    date_str = target_date.strftime("%Y-%m-%d")
    data = _garmin_get(f"/wellness-service/wellness/bodyBattery/reports/daily",
                       params={"startDate": date_str, "endDate": date_str})
    if not data:
        return {}
    try:
        day = data[0] if isinstance(data, list) else data
        charged = day.get("charged", 0)
        drained = day.get("drained", 0)
        stats = day.get("bodyBatteryStatList") or []
        levels = [item.get("bodyBatteryLevel") for item in stats if item.get("bodyBatteryLevel") is not None]
        return {
            "high": max(levels) if levels else None,
            "low": min(levels) if levels else None,
            "charged": charged,
            "drained": drained,
            "start_level": levels[0] if levels else None,
            "end_level": levels[-1] if levels else None,
            "samples": len(levels),
        }
    except Exception:
        return {}


def get_heart_rate(target_date: date) -> dict:
    date_str = target_date.strftime("%Y-%m-%d")
    data = _garmin_get_first([
        (f"/wellness-service/wellness/dailyHeartRate/{garth.client.username}", {"date": date_str}),
        ("/wellness-service/wellness/dailyHeartRate", {"date": date_str}),
    ])
    if not data:
        return {}
    return {
        "resting": data.get("restingHeartRate"),
        "max": data.get("maxHeartRate"),
        "min": data.get("minHeartRate"),
        "avg": data.get("averageHeartRate"),
        "all_day_samples": len(data.get("heartRateValues", []) or []),
    }


def get_hrv(target_date: date) -> dict:
    date_str = target_date.strftime("%Y-%m-%d")
    data = _garmin_get(f"/hrv-service/hrv/{date_str}")
    if not data:
        return {}
    summary = data.get("hrvSummary", {})
    return {
        "weekly_avg": summary.get("weeklyAvg"),
        "last_night": summary.get("lastNight"),
        "last_night_5min_high": summary.get("lastNight5MinHigh"),
        "status": summary.get("status"),
        "feedback": summary.get("feedbackPhrase"),
    }


def get_stress(target_date: date) -> dict:
    date_str = target_date.strftime("%Y-%m-%d")
    data = _garmin_get(f"/wellness-service/wellness/dailyStress/{date_str}")
    if not data:
        return {}
    return {
        "avg": data.get("avgStressLevel"),
        "max": data.get("maxStressLevel"),
        "stress_duration": data.get("stressDuration"),
        "rest_duration": data.get("restDuration"),
        "low_stress_duration": data.get("lowStressDuration"),
        "medium_stress_duration": data.get("mediumStressDuration"),
        "high_stress_duration": data.get("highStressDuration"),
        "stress_qualifier": data.get("stressQualifier"),
    }


def get_steps(target_date: date) -> dict:
    date_str = target_date.strftime("%Y-%m-%d")
    data = _garmin_get_first([
        (f"/wellness-service/wellness/dailySummaryChart/{garth.client.username}", {"date": date_str}),
        ("/wellness-service/wellness/dailySummaryChart", {"date": date_str}),
    ])
    total_steps = 0
    if isinstance(data, list):
        for entry in data:
            total_steps += entry.get("steps", 0)
    return {"steps": total_steps}


def get_respiration(target_date: date) -> dict:
    date_str = target_date.strftime("%Y-%m-%d")
    data = _garmin_get(f"/wellness-service/wellness/daily/respiration/{date_str}")
    if not data:
        return {}
    return {
        "lowest": data.get("lowestRespirationValue"),
        "highest": data.get("highestRespirationValue"),
        "avg_waking": data.get("avgWakingRespirationValue"),
        "avg_sleep": data.get("avgSleepRespirationValue"),
        "samples": len(data.get("respirationValuesArray") or []),
    }


def get_pulse_ox(target_date: date) -> dict:
    date_str = target_date.strftime("%Y-%m-%d")
    data = _garmin_get(f"/wellness-service/wellness/daily/spo2/{date_str}")
    if not data:
        return {}
    return {
        "average": data.get("averageSpO2"),
        "lowest": data.get("lowestSpO2"),
        "last_seven_days_average": data.get("lastSevenDaysAvgSpO2"),
        "latest": data.get("latestSpO2"),
        "avg_sleep": data.get("avgSleepSpO2"),
        "samples": len(data.get("spO2SingleValues") or []),
        "continuous_samples": len(data.get("continuousReadingDTOList") or []),
    }


def get_intensity_minutes(target_date: date) -> dict:
    date_str = target_date.strftime("%Y-%m-%d")
    data = _garmin_get(f"/wellness-service/wellness/daily/im/{date_str}")
    if not data:
        return {}
    return {
        "moderate": data.get("moderateMinutes"),
        "vigorous": data.get("vigorousMinutes"),
        "daily_total": _sum_by_key([data], "moderateMinutes") + (_sum_by_key([data], "vigorousMinutes") * 2),
        "weekly_moderate": data.get("weeklyModerate"),
        "weekly_vigorous": data.get("weeklyVigorous"),
        "weekly_total": data.get("weeklyTotal"),
        "goal": data.get("weekGoal"),
        "goal_met_day": data.get("dayOfGoalMet"),
    }


def get_floors(target_date: date) -> dict:
    date_str = target_date.strftime("%Y-%m-%d")
    data = _garmin_get(f"/wellness-service/wellness/floorsChartData/daily/{date_str}")
    if not data:
        return {}
    items = data if isinstance(data, list) else data.get("allMetrics", []) or []
    return {
        "floors_ascended": _sum_by_key(items, "floorsAscended"),
        "floors_descended": _sum_by_key(items, "floorsDescended"),
        "samples": len(items),
    }


def get_stats(target_date: date) -> dict:
    date_str = target_date.strftime("%Y-%m-%d")
    data = _garmin_get_first([
        (f"/usersummary-service/usersummary/daily/{garth.client.username}", {"calendarDate": date_str}),
        ("/usersummary-service/usersummary/daily", {"calendarDate": date_str}),
    ])
    if not data:
        return {}
    return {
        "steps": data.get("totalSteps"),
        "active_calories": data.get("activeKilocalories"),
        "total_calories": data.get("totalKilocalories"),
        "floors_climbed": data.get("floorsAscended"),
        "moderate_intensity_minutes": data.get("moderateIntensityMinutes"),
        "vigorous_intensity_minutes": data.get("vigorousIntensityMinutes"),
        "body_battery_charged": data.get("bodyBatteryChargedValue"),
        "body_battery_drained": data.get("bodyBatteryDrainedValue"),
        "sedentary_seconds": data.get("sedentarySeconds"),
        "active_seconds": data.get("activeSeconds"),
        "highly_active_seconds": data.get("highlyActiveSeconds"),
        "floors_descended": data.get("floorsDescended"),
    }


def get_weight(target_date: date) -> dict:
    date_str = target_date.strftime("%Y-%m-%d")
    data = _garmin_get(f"/weight-service/weight/range/{date_str}/{date_str}",
                       params={"includeAll": True})
    if not data:
        return {}

    latest = _extract_latest_weight_entry(data, date_str)
    if not latest:
        return {}

    return {
        "weight_kg": round(latest.get("weight", 0) / 1000, 1) if latest.get("weight") else None,
        "bmi": latest.get("bmi"),
        "body_fat_percent": latest.get("bodyFatPercent") if latest.get("bodyFatPercent") is not None else latest.get("bodyFat"),
        "muscle_mass_kg": round(latest.get("muscleMass", 0) / 1000, 1) if latest.get("muscleMass") else None,
        "body_water_percent": latest.get("bodyWater"),
        "bone_mass_kg": round(latest.get("boneMass", 0) / 1000, 1) if latest.get("boneMass") else None,
        "visceral_fat": latest.get("visceralFat"),
        "metabolic_age": latest.get("metabolicAge"),
        "physique_rating": latest.get("physiqueRating"),
        "weight_delta_kg": round(latest.get("weightDelta", 0) / 1000, 1) if latest.get("weightDelta") is not None else None,
        "source_type": latest.get("sourceType"),
    }


def get_weight_trend(target_date: date, days: int = 14) -> list:
    start_date = target_date - timedelta(days=days - 1)
    start_str = start_date.strftime("%Y-%m-%d")
    end_str = target_date.strftime("%Y-%m-%d")
    data = _garmin_get(f"/weight-service/weight/range/{start_str}/{end_str}", params={"includeAll": True})
    if not data:
        return []

    points = []
    if "dailyWeightSummaries" in data:
        for summary in data.get("dailyWeightSummaries") or []:
            latest = summary.get("latestWeight") or {}
            weight_value = latest.get("weight")
            if weight_value:
                points.append({
                    "date": summary.get("summaryDate"),
                    "weight_kg": round(weight_value / 1000, 1),
                })
    elif "dateWeightList" in data:
        for item in data.get("dateWeightList") or []:
            weight_value = item.get("weight")
            timestamp = item.get("samplePk") or item.get("calendarDate")
            if weight_value and timestamp:
                points.append({
                    "date": str(timestamp)[:10],
                    "weight_kg": round(weight_value / 1000, 1),
                })

    unique = {}
    for point in points:
        if point.get("date"):
            unique[point["date"]] = point["weight_kg"]
    return [{"date": d, "weight_kg": unique[d]} for d in sorted(unique.keys())]


def get_hydration(target_date: date) -> dict:
    date_str = target_date.strftime("%Y-%m-%d")
    data = _garmin_get(f"/usersummary-service/usersummary/hydration/daily/{date_str}")
    if not data:
        return {}
    return {
        "value_ml": data.get("valueInML"),
        "goal_ml": data.get("goalInML"),
        "average_ml": data.get("dailyAverageinML"),
        "sweat_loss_ml": data.get("sweatLossInML"),
        "activity_intake_ml": data.get("activityIntakeInML"),
    }


def get_training_readiness(target_date: date) -> dict:
    date_str = target_date.strftime("%Y-%m-%d")
    data = _garmin_get(f"/metrics-service/metrics/trainingreadiness/{date_str}")
    if not data:
        return {}
    item = data[0] if isinstance(data, list) and data else data
    return {
        "score": item.get("score"),
        "level": item.get("level"),
        "feedback": item.get("feedbackShort"),
    }


def get_training_status(target_date: date) -> dict:
    date_str = target_date.strftime("%Y-%m-%d")
    data = _garmin_get(f"/metrics-service/metrics/trainingstatus/aggregated/{date_str}")
    if not data:
        return {}
    vo2 = data.get("mostRecentVO2Max") or {}
    balance = data.get("mostRecentTrainingLoadBalance") or {}
    status = data.get("mostRecentTrainingStatus") or {}
    heat = data.get("heatAltitudeAcclimationDTO") or {}
    return {
        "vo2max_running": vo2.get("generic"),
        "vo2max_cycling": vo2.get("cycling"),
        "load_balance": balance.get("loadBalance"),
        "low_aerobic_short": balance.get("lowAerobicShortTerm"),
        "high_aerobic_short": balance.get("highAerobicShortTerm"),
        "anaerobic_short": balance.get("anaerobicShortTerm"),
        "status": status.get("trainingStatus"),
        "status_feedback": status.get("feedbackPhrase"),
        "acwr": status.get("acwr"),
        "heat_acclimation": heat.get("heatAcclimationPercentage"),
        "altitude_acclimation": heat.get("altitudeAcclimationPercentage"),
    }


def get_race_predictions() -> dict:
    data = _garmin_get(f"/metrics-service/metrics/racepredictions/latest/{garth.client.username}")
    if not data:
        return {}
    return {
        "5k": data.get("racePredictions", {}).get("5K"),
        "10k": data.get("racePredictions", {}).get("10K"),
        "half_marathon": data.get("racePredictions", {}).get("HALF_MARATHON"),
        "marathon": data.get("racePredictions", {}).get("MARATHON"),
    }


def get_user_profile() -> dict:
    data = _garmin_get("/userprofile-service/userprofile/settings")
    if not data:
        return {}
    return {
        "display_name": data.get("displayName"),
        "measurement_system": data.get("measurementSystem"),
        "preferred_locale": data.get("preferredLocale"),
        "time_zone": data.get("timeZone"),
        "first_day_of_week": data.get("firstDayOfWeek"),
        "hydration_unit": data.get("hydrationMeasurementUnit"),
        "available_training_days": data.get("availableTrainingDays"),
        "preferred_long_training_days": data.get("preferredLongTrainingDays"),
    }


def _get_activity_enrichment(activity_id: str) -> dict:
    overview = _garmin_get(f"/activity-service/activity/{activity_id}")
    details = _garmin_get(f"/activity-service/activity/{activity_id}/details")
    splits = _garmin_get(f"/activity-service/activity/{activity_id}/splits")
    weather = _garmin_get(f"/activity-service/activity/{activity_id}/weather")

    summary = overview.get("summaryDTO", {}) if isinstance(overview, dict) else {}
    metadata = overview.get("metadataDTO", {}) if isinstance(overview, dict) else {}
    return {
        "overview": overview,
        "details": details,
        "splits": splits,
        "weather": weather,
        "summary": summary,
        "metadata": metadata,
    }


def get_activities(target_date: date, days: int = 1) -> list:
    start = (target_date - timedelta(days=days - 1)).strftime("%Y-%m-%d")
    end = target_date.strftime("%Y-%m-%d")
    data = _garmin_get("/activitylist-service/activities/search/activities",
                       params={"startDate": start, "endDate": end, "start": 0, "limit": 20})
    activities = []
    if not isinstance(data, list):
        return activities
    for act in data:
        duration_sec = act.get("duration", 0)
        distance_m = act.get("distance", 0)
        activity_id = str(act.get("activityId"))
        enrichment = _get_activity_enrichment(activity_id)
        summary = enrichment.get("summary", {})
        metadata = enrichment.get("metadata", {})
        raw_payload = {**act, "_detail": enrichment.get("details"), "_splits": enrichment.get("splits"), "_weather": enrichment.get("weather")}
        activities.append({
            "id": activity_id,
            "date": act.get("startTimeLocal", "")[:10],
            "name": act.get("activityName", ""),
            "type": act.get("activityType", {}).get("typeKey", ""),
            "duration_minutes": round(duration_sec / 60, 1) if duration_sec else None,
            "distance_km": round(distance_m / 1000, 2) if distance_m else None,
            "avg_hr": act.get("averageHR"),
            "max_hr": act.get("maxHR"),
            "calories": act.get("calories"),
            "training_effect": act.get("aerobicTrainingEffect"),
            "training_load": act.get("activityTrainingLoad"),
            "avg_pace": _pace_str(act.get("averageSpeed")),
            "lap_count": metadata.get("lapCount"),
            "avg_power": summary.get("averagePower"),
            "max_power": summary.get("maxPower"),
            "avg_run_cadence": summary.get("averageRunCadence"),
            "max_run_cadence": summary.get("maxRunCadence"),
            "avg_bike_cadence": summary.get("averageBikeCadence"),
            "max_bike_cadence": summary.get("maxBikeCadence"),
            "avg_swim_cadence": summary.get("averageSwimCadence"),
            "avg_swolf": summary.get("averageSWOLF"),
            "pool_length": summary.get("poolLength"),
            "raw_json": json.dumps(raw_payload, ensure_ascii=False),
        })
    return activities


def _pace_str(speed_mps: Optional[float]) -> Optional[str]:
    if not speed_mps or speed_mps == 0:
        return None
    sec_per_km = 1000 / speed_mps
    mins = int(sec_per_km // 60)
    secs = int(sec_per_km % 60)
    return f"{mins}'{secs:02d}\""


def collect_all(target_date: date, config: dict) -> dict:
    """收集指定日期所有健康数据"""
    print(f"\n[同步] 正在拉取 {target_date} 的佳明数据...")

    result = {}

    print("  - 睡眠数据")
    result["sleep"] = get_sleep(target_date)

    print("  - 每日统计")
    result["stats"] = get_stats(target_date)

    print("  - 身体电量")
    result["body_battery"] = get_body_battery(target_date)

    print("  - 呼吸频率")
    result["respiration"] = get_respiration(target_date)

    print("  - 脉搏血氧")
    result["pulse_ox"] = get_pulse_ox(target_date)

    print("  - 心率数据")
    result["heart_rate"] = get_heart_rate(target_date)

    print("  - HRV 数据")
    result["hrv"] = get_hrv(target_date)

    print("  - 压力数据")
    result["stress"] = get_stress(target_date)

    print("  - 体重数据")
    result["weight"] = get_weight(target_date)
    result["weight_trend"] = get_weight_trend(target_date)

    print("  - 饮水与补水")
    result["hydration"] = get_hydration(target_date)

    print("  - 训练准备度")
    result["readiness"] = get_training_readiness(target_date)

    print("  - 训练状态")
    result["training_status"] = get_training_status(target_date)

    print("  - 强度分钟")
    result["intensity_minutes"] = get_intensity_minutes(target_date)

    print("  - 楼层数据")
    result["floors"] = get_floors(target_date)

    print("  - 用户资料")
    result["profile"] = get_user_profile()

    print("  - 比赛预测")
    result["race_predictions"] = get_race_predictions()

    print("  - 运动记录")
    result["activities"] = get_activities(target_date)

    print(f"- 数据拉取完成\n")
    return result
