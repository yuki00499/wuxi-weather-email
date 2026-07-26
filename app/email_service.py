# -*- coding: utf-8 -*-
"""邮件服务模块 - HTML 模板构建 + SMTP 发送"""

from __future__ import annotations

import smtplib
import logging
from datetime import datetime
from email.header import Header
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.utils import formataddr
from typing import Any

import pytz

from app.weather import (
    weather_code_to_cn,
    weather_code_to_icon,
    build_suggestion,
    is_severe_weather,
)
from app.chart import build_temperature_chart, build_forecast_chart

log = logging.getLogger(__name__)

TZ = pytz.timezone("Asia/Hong_Kong")

WEEKDAY_CN = {0: "周一", 1: "周二", 2: "周三", 3: "周四", 4: "周五", 5: "周六", 6: "周日"}


def _build_highlights(current: dict[str, Any], daily_today: dict[str, Any] | None) -> list[str]:
    """根据今日天气生成 1-2 条要点"""
    highlights = []
    temp = current["temp_c"]
    wc = current["weather_code"]
    uv = current["uv_index"]
    wind = current["wind_speed_kmh"]
    rain_prob = daily_today.get("precip_prob_max", 0) if daily_today else 0

    if temp >= 35:
        highlights.append("🔥 高温预警，今日最高可达 " + str(round(temp)) + "°C，注意防暑")
    elif temp >= 33:
        highlights.append("☀️ 今天较热，最高 " + str(round(temp)) + "°C，注意补水")
    elif temp <= 5:
        highlights.append("❄️ 天气寒冷，注意保暖")

    rainy_codes = {51, 53, 55, 61, 63, 65, 80, 81, 82, 95, 96, 99}
    if wc in rainy_codes or rain_prob >= 50:
        highlights.append("☔ 今天有雨，降雨概率 " + str(rain_prob) + "%，出门请带伞")
    elif rain_prob >= 30:
        highlights.append("🌂 降雨概率 " + str(rain_prob) + "%，建议随身带伞")

    if uv >= 5:
        highlights.append("🧴 紫外线指数 " + str(uv) + "，出门注意防晒")

    if wind >= 30:
        highlights.append("🌬️ 风力较大（" + str(wind) + " km/h），注意防风")

    return highlights[:2]


def _build_daily_cards(daily_list: list[dict[str, Any]]) -> str:
    """生成未来几日卡片 + CSS 趋势条的 HTML"""
    if not daily_list:
        return ""

    global_min = min(d["min_c"] for d in daily_list)
    global_max = max(d["max_c"] for d in daily_list)
    span = global_max - global_min
    if span < 1:
        span = 1

    def pct(val):
        return round((val - global_min) / span * 100, 1)

    cards = ""
    for d in daily_list:
        left_pct = pct(d["min_c"])
        width_pct = pct(d["max_c"]) - left_pct
        icon = weather_code_to_icon(d["weather_code"])
        cards += f"""<tr>
<td style="padding:10px 8px;font-size:13px;color:#708090;white-space:nowrap;border-bottom:1px solid #e8e8e8;">{d['date_label']}</td>
<td style="padding:10px 8px;font-size:15px;text-align:center;border-bottom:1px solid #e8e8e8;">{icon}</td>
<td style="padding:10px 8px;border-bottom:1px solid #e8e8e8;">
<div style="position:relative;height:16px;background:#f0f0f0;border-radius:8px;overflow:hidden;min-width:100px;">
<div style="position:absolute;left:{left_pct}%;width:{width_pct}%;height:100%;background:linear-gradient(90deg,#708090,#36454f);border-radius:8px;"></div>
</div>
</td>
<td style="padding:10px 8px;font-size:13px;text-align:right;white-space:nowrap;border-bottom:1px solid #e8e8e8;"><span style="color:#c96f5d;font-weight:700;">{d['max_c']:.0f}°</span> <span style="color:#708090;">{d['min_c']:.0f}°</span></td>
</tr>"""
    return f"""<table style="width:100%;border-collapse:collapse;">
<tr><th style="padding:10px 8px;font-size:12px;color:#708090;text-align:left;border-bottom:1px solid #d3d3d3;">日期</th><th style="padding:10px 8px;font-size:12px;color:#708090;text-align:center;border-bottom:1px solid #d3d3d3;">天气</th><th style="padding:10px 8px;font-size:12px;color:#708090;text-align:left;border-bottom:1px solid #d3d3d3;">温度范围</th><th style="padding:10px 8px;font-size:12px;color:#708090;text-align:right;border-bottom:1px solid #d3d3d3;">最高 / 最低</th></tr>
{cards}</table>"""


def _aqi_html(aqi_data: dict[str, Any] | None) -> str:
    if not aqi_data:
        return "无数据"
    return f"{aqi_data['icon']} {aqi_data['level']} {aqi_data['aqi']}"


def build_html(data: dict[str, Any], config: dict[str, Any]) -> str:
    """构建天气 HTML 邮件"""
    city_name = config.get("city_display_name", "")
    if not city_name and data.get("location"):
        city_name = data["location"].get("name", "")
    if not city_name:
        city_name = "无锡"

    send_hour = int(config.get("send_hour", 8))
    send_minute = int(config.get("send_minute", 0))

    current = data["current"]
    daily_list = data.get("daily", [])
    hourly = data.get("hourly", [])
    if daily_list:
        daily_today = daily_list[0]
    else:
        daily_today = {"max_c": 0, "min_c": 0, "precip_prob_max": 0, "sunrise": "--:--", "sunset": "--:--"}

    weather_code = current["weather_code"]
    weather_icon = weather_code_to_icon(weather_code)
    weather_desc = weather_code_to_cn(weather_code)
    temp_c = current["temp_c"]
    feels = current["feels_like_c"]
    humidity = current["humidity"]
    wind_cn = current["wind_dir_text"]
    wind_speed = current["wind_speed_kmh"]
    visibility = current["visibility_km"]
    uv = current["uv_index"]

    now = datetime.now(TZ)
    wd = WEEKDAY_CN.get(now.weekday(), "")
    today_str = now.strftime("%Y-%m-%d") + " " + wd

    # AQI
    aqi_data = data.get("air_quality")

    # Severe weather warning
    severe_warning_html = ""
    if is_severe_weather(weather_code):
        severe_warning_html = (
            '<div style="padding:14px 20px;margin:0 32px 6px;background:#fff3cd;'
            'border:1px solid #ffc107;border-radius:8px;font-size:14px;font-weight:700;color:#856404;">'
            '⚠️ 今日有雷暴/冰雹等恶劣天气，请注意安全！</div>'
        )

    # Highlights
    highlights = _build_highlights(current, daily_today)
    highlights_html = ""
    if highlights:
        items = "".join(f'<div style="font-size:14px;line-height:1.6;color:#36454f;">{h}</div>' for h in highlights)
        highlights_html = f'<div style="padding:16px 20px;margin:0 32px 6px;background:#f5f5f5;border:1px solid #d3d3d3;border-radius:8px;">{items}</div>'

    # Chart
    chart_html = ""
    try:
        chart_b64 = build_temperature_chart(data)
        if chart_b64:
            chart_html = (
                '<div class="chart-section">'
                '<img src="data:image/png;base64,' + chart_b64 + '" '
                'style="width:100%;max-width:576px;display:block;margin:0 auto;border-radius:8px;border:1px solid #d3d3d3;" '
                'alt="气温趋势图">'
                '</div>'
            )
        else:
            log.warning("Chart generation returned no data, skipping")
    except Exception as exc:
        log.warning("Failed to generate temperature chart: %s", exc)

    # Hourly table
    hourly_rows = ""
    current_hour = now.hour
    for h in hourly:
        h_icon = weather_code_to_icon(h["weather_code"])
        h_desc = weather_code_to_cn(h["weather_code"])
        h_temp = h["temp_c"]
        h_rain = h["precip_prob"]
        is_now = int(h["time"].split(":")[0]) == current_hour
        bg = 'background:#f0f4f8;' if is_now else ''
        hourly_rows += (
            f"<tr style=\"{bg}\">"
            f"<td style=\"padding:10px 8px;font-size:13px;color:#708090;white-space:nowrap;border-bottom:1px solid #e8e8e8;\">{h['time']}</td>"
            f"<td style=\"padding:10px 8px;font-size:13px;text-align:center;border-bottom:1px solid #e8e8e8;\">{h_icon} {h_desc}</td>"
            f"<td style=\"padding:10px 8px;font-size:13px;text-align:right;white-space:nowrap;border-bottom:1px solid #e8e8e8;\">{h_temp:.0f}°C</td>"
            f"<td style=\"padding:10px 8px;font-size:13px;text-align:right;white-space:nowrap;border-bottom:1px solid #e8e8e8;\">{h_rain}%</td>"
            f"</tr>"
        )

    # Suggestion
    suggestion_items = build_suggestion(temp_c, weather_code, uv)
    suggestion_html = ""
    if suggestion_items:
        items = "".join(
            f'<div style="font-size:13px;line-height:1.8;color:#36454f;">{s["icon"]} {s["text"]}</div>'
            for s in suggestion_items
        )
        suggestion_html = f'<div class="suggestion">{items}</div>'

    # Forecast chart
    forecast_chart_html = ""
    try:
        fc_b64 = build_forecast_chart(data)
        if fc_b64:
            forecast_chart_html = (
                '<div class="chart-section">'
                '<img src="data:image/png;base64,' + fc_b64 + '" '
                'style="width:100%;max-width:576px;display:block;margin:0 auto;border-radius:8px;border:1px solid #d3d3d3;" '
                'alt="多日气温趋势图">'
                '</div>'
            )
    except Exception as exc:
        log.warning("Failed to generate forecast chart: %s", exc)

    # Multi-day forecast cards
    daily_cards_html = _build_daily_cards(daily_list) if daily_list else ""

    html = f"""<!DOCTYPE html>
<html lang=zh-CN>
<head>
<meta charset=utf-8>
<meta name=viewport content='width=device-width,initial-scale=1'>
<title>{city_name}天气日报</title>
<style>
    body {{ margin:0; padding:0; background:#f5f5f5; font-family:'DejaVu Sans','Microsoft YaHei','PingFang SC','Segoe UI',Arial,sans-serif; color:#36454f; }}
    .shell {{ width:100%; background:#f5f5f5; padding:28px 0; }}
    .container {{ max-width:640px; margin:0 auto; background:#ffffff; border:1px solid #d3d3d3; border-radius:8px; overflow:hidden; }}
    .header {{ padding:28px 32px 22px; border-bottom:1px solid #e8e8e8; }}
    .kicker {{ margin:0 0 8px; font-size:12px; letter-spacing:1.6px; color:#708090; font-weight:700; text-transform:uppercase; }}
    .title {{ margin:0; font-size:24px; line-height:1.25; color:#36454f; font-weight:700; }}
    .date {{ margin-top:8px; font-size:13px; color:#708090; }}
    .hero {{ padding:30px 32px 24px; }}
    .hero-table {{ width:100%; border-collapse:collapse; }}
    .hero-icon {{ width:96px; font-size:58px; line-height:1; vertical-align:middle; }}
    .temperature {{ margin:0; font-size:58px; line-height:1; color:#36454f; font-weight:300; letter-spacing:0; }}
    .weather-desc {{ margin-top:8px; font-size:15px; color:#708090; }}
    .pill {{ display:inline-block; margin-top:12px; padding:6px 10px; border-radius:999px; background:#f0f0f0; color:#36454f; font-size:12px; font-weight:700; }}
    .details {{ width:calc(100% - 64px); margin:0 32px 8px; border-collapse:separate; border-spacing:0 10px; }}
    .detail-item {{ width:50%; padding:14px 16px; background:#fafafa; border-top:1px solid #e8e8e8; border-bottom:1px solid #e8e8e8; }}
    .detail-left {{ border-left:1px solid #e8e8e8; border-radius:8px 0 0 8px; }}
    .detail-right {{ border-right:1px solid #e8e8e8; border-radius:0 8px 8px 0; }}
    .detail-label {{ font-size:12px; color:#9aa3ad; margin-bottom:4px; }}
    .detail-value {{ font-size:15px; color:#36454f; font-weight:700; }}
    .chart-section {{ padding:18px 32px 8px; }}
    .section {{ padding:18px 32px 4px; }}
    .section-title {{ margin:0 0 10px; font-size:15px; color:#36454f; font-weight:700; }}

    .suggestion {{ margin:22px 32px 26px; padding:16px 18px; background:#f5f5f5; border:1px solid #d3d3d3; border-left:4px solid #36454f; border-radius:8px; }}
    .footer {{ padding:18px 32px 24px; text-align:center; font-size:12px; color:#9aa3ad; border-top:1px solid #e8e8e8; }}
    @media only screen and (max-width:680px) {{
        .shell {{ padding:0; }}
        .container {{ width:100%; border-radius:0; border-left:none; border-right:none; }}
        .header, .hero, .section, .chart-section, .footer {{ padding-left:20px; padding-right:20px; }}
        .details {{ width:calc(100% - 40px); margin-left:20px; margin-right:20px; }}
        .temperature {{ font-size:48px; }}
        .hero-icon {{ width:72px; font-size:46px; }}
        .suggestion {{ margin-left:20px; margin-right:20px; }}
    }}
</style>
</head>
<body>
<div class=shell>
<div class=container>
    <div class=header>
        <div class=kicker>Daily Weather Brief</div>
        <h1 class=title>{city_name}天气日报</h1>
        <div class=date>{today_str}</div>
    </div>
    {highlights_html}
    <div class=hero>
        <table class=hero-table role=presentation>
            <tr>
                <td class=hero-icon>{weather_icon}</td>
                <td>
                    <div class=temperature>{temp_c:.0f}°C</div>
                    <div class=weather-desc>{weather_desc} · 体感 {feels:.0f}°C</div>
                    <div class=pill>每天 {send_hour:02d}:{send_minute:02d} 自动发送</div>
                </td>
            </tr>
        </table>
    </div>
    <table class=details role=presentation>
        <tr>
            <td class='detail-item detail-left'><div class=detail-label>最高 / 最低</div><div class=detail-value>{daily_today['max_c']:.0f}°C / {daily_today['min_c']:.0f}°C</div></td>
            <td class='detail-item detail-right'><div class=detail-label>湿度</div><div class=detail-value>{humidity}%</div></td>
        </tr>
        <tr>
            <td class='detail-item detail-left'><div class=detail-label>风向 / 风速</div><div class=detail-value>{wind_cn} · {wind_speed:.0f} km/h</div></td>
            <td class='detail-item detail-right'><div class=detail-label>降雨概率</div><div class=detail-value>{daily_today['precip_prob_max']}%</div></td>
        </tr>
        <tr>
            <td class='detail-item detail-left'><div class=detail-label>紫外线指数</div><div class=detail-value>{uv}</div></td>
            <td class='detail-item detail-right'><div class=detail-label>能见度</div><div class=detail-value>{visibility} km</div></td>
        </tr>
        <tr>
            <td class='detail-item detail-left'><div class=detail-label>日出 / 日落</div><div class=detail-value>{daily_today['sunrise']} / {daily_today['sunset']}</div></td>
            <td class='detail-item detail-right'><div class=detail-label>空气质量</div><div class=detail-value>{_aqi_html(aqi_data)}</div></td>
        </tr>
    </table>
    {severe_warning_html}
    {chart_html}
    {forecast_chart_html}
    <div class=section>
        <h2 class=section-title>逐小时预报</h2>
        <table style="width:100%;border-collapse:collapse;">
            <tr><th style="padding:10px 8px;font-size:12px;color:#708090;text-align:left;border-bottom:1px solid #d3d3d3;">时间</th><th style="padding:10px 8px;font-size:12px;color:#708090;text-align:center;border-bottom:1px solid #d3d3d3;">天气</th><th style="padding:10px 8px;font-size:12px;color:#708090;text-align:right;border-bottom:1px solid #d3d3d3;">温度</th><th style="padding:10px 8px;font-size:12px;color:#708090;text-align:right;border-bottom:1px solid #d3d3d3;">降雨</th></tr>
            {hourly_rows}
        </table>
    </div>
    <div class=section>
        <h2 class=section-title>未来几日天气</h2>
        {daily_cards_html}
    </div>
    {suggestion_html}
    <div class=footer>数据来源: Open-Meteo · weather-email</div>
</div>
</div>
</body>
</html>"""
    return html


def send_email(config: dict[str, Any], html_body: str, subject_extra: str = "") -> None:
    """发送 HTML 邮件"""
    today_str = datetime.now(TZ).strftime("%Y-%m-%d")
    subject_prefix = config.get("subject_prefix", "[天气日报]")

    smtp_from = config["smtp_from"]
    smtp_from_name = config.get("smtp_from_name", "天气助手")
    email_to = config["email_to"]
    recipients = [addr.strip() for addr in email_to.split(",") if addr.strip()]

    msg = MIMEMultipart("alternative")
    msg["Subject"] = Header(f"{subject_prefix} {today_str} {subject_extra}", "utf-8")
    msg["From"] = formataddr((smtp_from_name, smtp_from))
    msg["To"] = email_to
    msg.attach(MIMEText(html_body, "html", "utf-8"))

    use_ssl = config.get("smtp_use_ssl", "true").lower() == "true"
    smtp_server = config["smtp_server"]
    smtp_port = int(config["smtp_port"])

    if use_ssl:
        server = smtplib.SMTP_SSL(smtp_server, smtp_port, timeout=30)
    else:
        server = smtplib.SMTP(smtp_server, smtp_port, timeout=30)
        server.starttls()

    server.login(config["smtp_username"], config["smtp_password"])
    server.sendmail(smtp_from, recipients, msg.as_string())
    server.quit()


def build_alert_html(data: dict[str, Any], alerts: list[dict[str, Any]], config: dict[str, Any]) -> str:
    """构建极端天气预警 HTML 邮件"""
    city_name = config.get("city_display_name", "")
    if not city_name:
        city_name = "无锡"

    now = datetime.now(TZ)
    wd = WEEKDAY_CN.get(now.weekday(), "")
    today_str = now.strftime("%Y-%m-%d") + " " + wd

    current = data.get("current", {})
    weather_code = current.get("weather_code", 0)
    weather_icon = weather_code_to_icon(weather_code)
    weather_desc = weather_code_to_cn(weather_code)
    temp_c = current.get("temp_c", 0)
    wind_cn = current.get("wind_dir_text", "不明")
    wind_speed = current.get("wind_speed_kmh", 0)
    humidity = current.get("humidity", 0)
    visibility = current.get("visibility_km", 0)

    daily_list = data.get("daily", [])
    if daily_list:
        dt = daily_list[0]
    else:
        dt = {"max_c": 0, "min_c": 0}

    # 取最高严重度颜色
    sev_order = {"extreme": 4, "severe": 3, "moderate": 2, "minor": 1}
    max_sev = max(alerts, key=lambda a: sev_order.get(a.get("severity", "minor"), 0))
    accent = max_sev.get("css_color", "#d9423a")

    # 预警卡片
    alert_cards = ""
    for a in alerts:
        eff = a.get("effective_time", "")
        exp = a.get("expire_time", "")
        eff_display = _format_alert_time(eff) if eff else ""
        exp_display = _format_alert_time(exp) if exp else ""
        inst_html = ""
        if a.get("instruction"):
            inst_items = "".join(
                f'<li style="margin-bottom:4px;font-size:13px;color:#36454f;">{inst.strip()}</li>'
                for inst in a["instruction"].split("\n") if inst.strip()
            )
            inst_html = f'<div style="margin-top:12px;padding:12px 14px;background:{a["bg"]};border-radius:6px;"><div style="font-size:12px;font-weight:700;color:{a["css_color"]};margin-bottom:6px;">📋 防御指南</div><ul style="margin:0;padding-left:18px;">{inst_items}</ul></div>'

        alert_cards += f"""<div style="padding:18px 20px;margin-bottom:10px;background:#ffffff;border:1px solid #e8e8e8;border-left:4px solid {a['css_color']};border-radius:6px;">
<div style="display:flex;align-items:center;gap:8px;margin-bottom:10px;">
<span style="display:inline-block;padding:4px 10px;background:{a['css_color']};color:#fff;border-radius:999px;font-size:12px;font-weight:700;">{a['level']}</span>
<span style="font-size:15px;font-weight:700;color:#36454f;">{a['emoji']} {a['title']}</span>
</div>
<div style="font-size:14px;color:#36454f;line-height:1.6;margin-bottom:10px;">{a.get('description', '')}</div>
<div style="font-size:12px;color:#9aa3ad;">发布机构: {a.get('sender', '未知')} &nbsp;|&nbsp; 生效: {eff_display} &nbsp;|&nbsp; 失效: {exp_display}</div>
{inst_html}
</div>"""

    # 当前天气速览
    weather_overview = f"""<div style="padding:16px 20px;margin-bottom:6px;background:#f5f5f5;border:1px solid #d3d3d3;border-radius:6px;">
<div style="font-size:13px;font-weight:700;color:#708090;margin-bottom:8px;">当前天气</div>
<div style="display:flex;align-items:center;gap:16px;flex-wrap:wrap;">
<span style="font-size:28px;">{weather_icon}</span>
<span style="font-size:22px;font-weight:700;color:#36454f;">{temp_c:.0f}°C</span>
<span style="font-size:14px;color:#708090;">{weather_desc}</span>
</div>
<div style="display:flex;gap:18px;margin-top:10px;flex-wrap:wrap;font-size:13px;color:#36454f;">
<span>🌡 {dt['max_c']:.0f}° / {dt['min_c']:.0f}°</span>
<span>💧 湿度 {humidity}%</span>
<span>🌬 {wind_cn} {wind_speed:.0f} km/h</span>
<span>👁 能见度 {visibility} km</span>
</div>
</div>"""

    html = f"""<!DOCTYPE html>
<html lang=zh-CN>
<head>
<meta charset=utf-8>
<meta name=viewport content='width=device-width,initial-scale=1'>
<title>{city_name}极端天气预警</title>
<style>
    body {{ margin:0; padding:0; background:#f5f5f5; font-family:'DejaVu Sans','Microsoft YaHei','PingFang SC','Segoe UI',Arial,sans-serif; color:#36454f; }}
    .shell {{ width:100%; background:#f5f5f5; padding:28px 0; }}
    .container {{ max-width:640px; margin:0 auto; background:#ffffff; border:1px solid #d3d3d3; border-radius:8px; overflow:hidden; }}
    .header {{ padding:28px 32px 22px; border-bottom:3px solid {accent}; }}
    .kicker {{ margin:0 0 8px; font-size:12px; letter-spacing:1.6px; color:{accent}; font-weight:700; text-transform:uppercase; }}
    .title {{ margin:0; font-size:22px; line-height:1.25; color:#36454f; font-weight:700; }}
    .date {{ margin-top:8px; font-size:13px; color:#708090; }}
    .section {{ padding:18px 32px 4px; }}
    .footer {{ padding:18px 32px 24px; text-align:center; font-size:12px; color:#9aa3ad; border-top:1px solid #e8e8e8; }}
    @media only screen and (max-width:680px) {{
        .shell {{ padding:0; }}
        .container {{ width:100%; border-radius:0; border-left:none; border-right:none; }}
        .header, .section, .footer {{ padding-left:20px; padding-right:20px; }}
    }}
</style>
</head>
<body>
<div class=shell>
<div class=container>
    <div class=header>
        <div class=kicker>⚠ Extreme Weather Alert</div>
        <h1 class=title>{city_name} · 极端天气预警</h1>
        <div class=date>共 {len(alerts)} 条预警生效中 &nbsp;·&nbsp; {today_str}</div>
    </div>
    <div class=section>
        {alert_cards}
    </div>
    <div class=section>
        {weather_overview}
    </div>
    <div class=footer>数据来源: 和风天气 · weather-email</div>
</div>
</div>
</body>
</html>"""
    return html


def _format_alert_time(iso_str: str) -> str:
    """将 ISO 时间字符串格式化为简洁中文格式"""
    try:
        ts = iso_str.replace("T", " ").split("+")[0].split("-")[0]
        dt = datetime.strptime(ts.strip(), "%Y-%m-%d %H:%M")
        import pytz as _pytz
        local_tz = _pytz.timezone("Asia/Hong_Kong")
        return dt.strftime("%m月%d日 %H:%M")
    except Exception:
        return iso_str.split("+")[0] if "+" in iso_str else iso_str
