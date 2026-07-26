# -*- coding: utf-8 -*-
"""天气数据获取模块 - Open-Meteo (Geocoding + Forecast API)"""

from __future__ import annotations

import logging
import re
from datetime import datetime
from typing import Any

import requests

log = logging.getLogger(__name__)

GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
AIR_QUALITY_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"

# European AQI 等级
AQI_LEVELS = [
    (20, "优", "🟢"),
    (40, "一般", "🟡"),
    (60, "中等", "🟠"),
    (80, "差", "🔴"),
    (100, "很差", "🟣"),
]

# 恶劣天气码
SEVERE_WEATHER_CODES = {95, 96, 99}

# ── WMO 天气码 → 中文描述 ──────────────────────────────────
WMO_CODES_CN = {
    0: "晴朗", 1: "晴朗", 2: "多云", 3: "阴天",
    45: "大雾", 48: "冻雾",
    51: "小毛毛雨", 53: "毛毛雨", 55: "大毛毛雨",
    56: "小冻雨", 57: "大冻雨",
    61: "小雨", 63: "中雨", 65: "大雨",
    66: "小冻雨", 67: "大冻雨",
    71: "小雪", 73: "中雪", 75: "大雪",
    77: "雪粒",
    80: "小阵雨", 81: "中阵雨", 82: "大阵雨",
    85: "小阵雪", 86: "大阵雪",
    95: "雷暴", 96: "雷暴伴冰雹", 99: "雷暴伴大冰雹",
}

WMO_ICONS = {
    0: "☀️", 1: "🌤️", 2: "🌤️", 3: "☁️",
    45: "🌫️", 48: "🌫️",
    51: "🌦️", 53: "🌦️", 55: "🌦️",
    56: "🌧️", 57: "🌧️",
    61: "🌦️", 63: "🌧️", 65: "🌧️",
    66: "🌧️", 67: "🌧️",
    71: "❄️", 73: "❄️", 75: "❄️",
    77: "❄️",
    80: "🌦️", 81: "🌧️", 82: "🌧️",
    85: "❄️", 86: "❄️",
    95: "⛈️", 96: "⛈️", 99: "⛈️",
}


def _is_coordinates(text: str) -> bool:
    """检测输入是否为坐标格式 (如 '30.07,118.57')"""
    return bool(re.match(r'^-?\d+\.?\d*,\s*-?\d+\.?\d*$', text.strip()))


def geocode_city(city_name: str) -> tuple[float, float, str, str]:
    """将城市名解析为坐标，返回 (lat, lon, geocoded_name, admin)

    如果 city_name 是坐标格式则直接解析。
    """
    text = city_name.strip()
    if _is_coordinates(text):
        parts = [p.strip() for p in text.split(",")]
        lat, lon = float(parts[0]), float(parts[1])
        log.info("Using direct coordinates: %s, %s", lat, lon)
        return lat, lon, text, ""

    params = {"name": text, "count": 5, "language": "zh", "format": "json"}
    log.info("Geocoding: %s", text)
    resp = requests.get(GEOCODING_URL, params=params, timeout=15)
    resp.raise_for_status()
    data = resp.json()
    results = data.get("results", [])
    if not results:
        raise ValueError(f"未找到城市：{text}，请尝试使用坐标（如 30.07,118.57）")

    best = results[0]
    lat = best["latitude"]
    lon = best["longitude"]
    name = best.get("name", text)
    admin = best.get("admin1", "")
    log.info("Geocoded %s -> %s, %s (%.4f, %.4f)", text, name, admin, lat, lon)
    return lat, lon, name, admin


def weather_code_to_cn(code: int) -> str:
    """WMO 天气码转中文"""
    return WMO_CODES_CN.get(int(code), "未知")


def weather_code_to_icon(code: int) -> str:
    """WMO 天气码转 emoji"""
    return WMO_ICONS.get(int(code), "🌅")


def aqi_to_level(european_aqi: float) -> tuple[str, str]:
    """AQI 数值转等级和图标"""
    for threshold, label, icon in AQI_LEVELS:
        if european_aqi <= threshold:
            return icon, label
    return "🟣", "极差"


def is_severe_weather(weather_code: int) -> bool:
    """是否为恶劣天气（雷暴/冰雹）"""
    return int(weather_code) in SEVERE_WEATHER_CODES


def fetch_air_quality(lat: float, lon: float) -> dict[str, Any] | None:
    """从 Open-Meteo Air Quality API 获取空气质量"""
    params = {
        "latitude": lat,
        "longitude": lon,
        "current": "european_aqi,pm2_5,pm10",
    }
    log.info("Fetching air quality for (%.4f, %.4f)", lat, lon)
    try:
        resp = requests.get(AIR_QUALITY_URL, params=params, timeout=15)
        resp.raise_for_status()
        raw = resp.json()
        cur = raw.get("current", {})
        aqi = cur.get("european_aqi")
        if aqi is None:
            log.info("Air quality data not available")
            return None
        icon, label = aqi_to_level(aqi)
        return {
            "aqi": round(aqi),
            "level": label,
            "icon": icon,
            "pm2_5": cur.get("pm2_5"),
            "pm10": cur.get("pm10"),
        }
    except Exception as exc:
        log.warning("Failed to fetch air quality: %s", exc)
        return None


def deg_to_wind_dir(deg: float) -> str:
    """角度转中文风向"""
    dirs = ["北", "东北偏北", "东北", "东北偏东",
            "东", "东南偏东", "东南", "东南偏南",
            "南", "西南偏南", "西南", "西南偏西",
            "西", "西北偏西", "西北", "西北偏北"]
    idx = round(int(deg) / 22.5) % 16
    return dirs[idx]


def fetch_weather(lat: float, lon: float, forecast_days: int = 7) -> dict[str, Any]:
    """从 Open-Meteo 获取天气数据，返回统一 dict"""
    params = {
        "latitude": lat,
        "longitude": lon,
        "current": "temperature_2m,relative_humidity_2m,apparent_temperature,weather_code,wind_speed_10m,wind_direction_10m,uv_index,visibility",
        "hourly": "temperature_2m,precipitation_probability,weather_code",
        "daily": "temperature_2m_max,temperature_2m_min,weather_code,precipitation_probability_max,sunrise,sunset,uv_index_max",
        "forecast_days": forecast_days,
        "timezone": "Asia/Shanghai",
    }
    log.info("Fetching weather for (%.4f, %.4f)", lat, lon)
    resp = requests.get(FORECAST_URL, params=params, timeout=30)
    resp.raise_for_status()
    raw = resp.json()

    cur = raw["current"]
    today = raw["daily"]["time"][0]

    # 解析 current
    current = {
        "temp_c": cur["temperature_2m"],
        "feels_like_c": cur["apparent_temperature"],
        "humidity": cur["relative_humidity_2m"],
        "weather_code": int(cur["weather_code"]),
        "wind_speed_kmh": cur["wind_speed_10m"],
        "wind_dir_degree": cur["wind_direction_10m"],
        "wind_dir_text": deg_to_wind_dir(cur["wind_direction_10m"]),
        "uv_index": cur["uv_index"],
        "visibility_km": round(cur["visibility"] / 1000, 1) if cur.get("visibility") else 0,
    }

    # 解析 hourly (仅今天)
    hourly = []
    for i, t in enumerate(raw["hourly"]["time"]):
        if not t.startswith(today):
            continue
        hourly.append({
            "time": t.split("T")[1][:5],
            "temp_c": raw["hourly"]["temperature_2m"][i],
            "weather_code": int(raw["hourly"]["weather_code"][i]),
            "precip_prob": raw["hourly"]["precipitation_probability"][i],
        })

    # 解析 daily
    weekdays_cn = {0: "周一", 1: "周二", 2: "周三", 3: "周四", 4: "周五", 5: "周六", 6: "周日"}
    daily = []
    for i, d in enumerate(raw["daily"]["time"]):
        dt = datetime.strptime(d, "%Y-%m-%d")
        wd = weekdays_cn[dt.weekday()]
        sunrise = raw["daily"]["sunrise"][i].split("T")[1][:5] if "T" in raw["daily"]["sunrise"][i] else raw["daily"]["sunrise"][i]
        sunset = raw["daily"]["sunset"][i].split("T")[1][:5] if "T" in raw["daily"]["sunset"][i] else raw["daily"]["sunset"][i]
        daily.append({
            "date": d,
            "date_label": f"{dt.month}月{dt.day}日 {wd}",
            "max_c": raw["daily"]["temperature_2m_max"][i],
            "min_c": raw["daily"]["temperature_2m_min"][i],
            "weather_code": int(raw["daily"]["weather_code"][i]),
            "precip_prob_max": raw["daily"]["precipitation_probability_max"][i],
            "sunrise": sunrise,
            "sunset": sunset,
            "uv_max": raw["daily"]["uv_index_max"][i],
        })

    return {
        "current": current,
        "hourly": hourly,
        "daily": daily,
    }


# ── 和风天气预警 API ─────────────────────────────────────
QWEATHER_ALERT_URL = "https://{api_host}/weatheralert/v1/current/{lat:.2f}/{lon:.2f}"

QWEATHER_SEVERITY = {
    "minor":    {"label": "蓝色预警", "css_color": "#1e50cd", "emoji": "🔵", "bg": "#e8f0fa"},
    "moderate": {"label": "黄色预警", "css_color": "#e0a800", "emoji": "🟡", "bg": "#fef9e7"},
    "severe":   {"label": "橙色预警", "css_color": "#e07b3a", "emoji": "🟠", "bg": "#fef3e8"},
    "extreme":  {"label": "红色预警", "css_color": "#d9423a", "emoji": "🔴", "bg": "#fdeaea"},
}


def fetch_qweather_alerts(lat: float, lon: float, api_host: str, api_key: str) -> list[dict[str, Any]] | None:
    """从和风天气获取实时预警。

    返回预警列表（无预警时为空列表），失败时返回 None。
    每项包含: id, sender, title, event_type, level, severity, description,
              instruction, effective_time, expire_time, css_color, emoji, bg
    """
    if not api_host or not api_key:
        return None

    url = QWEATHER_ALERT_URL.format(api_host=api_host, lat=lat, lon=lon)
    try:
        resp = requests.get(
            url,
            params={"lang": "zh"},
            headers={"X-QW-Api-Key": api_key},
            timeout=15,
        )
        resp.raise_for_status()
        data = resp.json()

        if data.get("metadata", {}).get("zeroResult", True):
            return []

        alerts = []
        for alert in data.get("alerts", []):
            severity = alert.get("severity", "minor")
            sev_info = QWEATHER_SEVERITY.get(severity, QWEATHER_SEVERITY["minor"])

            alerts.append({
                "id": alert.get("id", ""),
                "sender": alert.get("senderName", ""),
                "title": alert.get("headline", ""),
                "event_type": alert.get("eventType", {}).get("name", ""),
                "level": sev_info["label"],
                "severity": severity,
                "description": alert.get("description", ""),
                "instruction": alert.get("instruction", ""),
                "effective_time": alert.get("effectiveTime", ""),
                "expire_time": alert.get("expireTime", ""),
                "css_color": sev_info["css_color"],
                "emoji": sev_info["emoji"],
                "bg": sev_info["bg"],
            })

        return alerts

    except Exception:
        log.warning("获取和风天气预警失败", exc_info=True)
        return None


def build_suggestion(temp_c: float, weather_code: int, uv_index: float | None = None) -> list[dict[str, str]]:
    """根据温度和天气码生成生活建议，返回列表"""
    temp = int(temp_c)
    suggestions = []

    if temp >= 35:
        suggestions.append({"icon": "🔥", "text": "高温预警！注意防暑降温，多喝水，避免长时间户外活动。"})
    elif temp >= 30:
        suggestions.append({"icon": "☀️", "text": "天气较热，建议穿轻薄衣物，注意防晒。"})
    elif temp >= 20:
        suggestions.append({"icon": "😉", "text": "温度舒适，适合户外活动。"})
    elif temp >= 10:
        suggestions.append({"icon": "🍁", "text": "天气凉爽，建议穿薄外套。"})
    elif temp >= 0:
        suggestions.append({"icon": "❄️", "text": "天气寒冷，注意保暖。"})
    else:
        suggestions.append({"icon": "🧊", "text": "天气严寒，请穿厚外套，注意防冻。"})

    wc = int(weather_code)
    rainy_codes = {51, 53, 55, 61, 63, 65, 80, 81, 82, 95, 96, 99}
    if wc in rainy_codes:
        suggestions.append({"icon": "🌂", "text": "今天有雨，出门请带伞！"})

    if uv_index is not None and float(uv_index) >= 5:
        suggestions.append({"icon": "🧴", "text": "紫外线较强，建议涂抹防晒霜。"})

    return suggestions
