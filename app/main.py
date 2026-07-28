# -*- coding: utf-8 -*-
"""weather-email Web UI and multi-task scheduler."""

import logging
import os

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from flask import Flask, flash, jsonify, redirect, render_template, request, url_for
import pytz

from app.email_service import build_alert_html, build_html, send_email
from app.logging_config import setup_logging as _setup_logging
from app.models import (
    TASK_DEFAULTS,
    create_task,
    delete_task,
    get_task,
    init_db,
    list_enabled_tasks,
    list_send_logs,
    list_tasks,
    record_send_log,
    update_task,
)
from app.weather import (
    fetch_air_quality,
    fetch_qweather_alerts,
    fetch_weather,
    geocode_city,
    weather_code_to_cn,
    weather_code_to_icon,
)

TZ = pytz.timezone("Asia/Hong_Kong")

_setup_logging()
log = logging.getLogger(__name__)

app = Flask(__name__)
_SECRET_KEY = os.getenv("SECRET_KEY")
if not _SECRET_KEY:
    log.warning("SECRET_KEY 未设置，使用不安全的默认密钥（仅适用于开发环境）")
    _SECRET_KEY = "dev-secret-key-do-not-use-in-production"
app.secret_key = _SECRET_KEY

scheduler = BackgroundScheduler(timezone=TZ)

_sent_alert_ids: dict[int, set[str]] = {}


# ── Core jobs ─────────────────────────────────────────────

def send_weather_job(task_id):
    """Fetch weather and send the configured email for one task."""
    task = get_task(task_id)
    if not task:
        detail = f"任务 {task_id} 不存在"
        log.warning(detail)
        return False, detail

    city = task.get("city", "Wuxi")
    city_name = task.get("city_display_name", "无锡")
    task_name = task.get("name", f"任务 {task_id}")

    log.info("Start weather task %s for %s", task_name, city_name)
    try:
        lat, lon, _, _ = geocode_city(city)
        data = fetch_weather(lat, lon, forecast_days=7)
        aqi_data = fetch_air_quality(lat, lon)
        if aqi_data:
            data["air_quality"] = aqi_data
        cur = data["current"]
        weather_icon = weather_code_to_icon(cur["weather_code"])
        weather_desc = weather_code_to_cn(cur["weather_code"])
        temp_c = cur["temp_c"]

        html = build_html(data, task)
        send_email(
            task,
            html,
            subject_extra=f"· {weather_icon} {weather_desc} {temp_c:.0f}°C",
        )
        detail = f"{weather_desc} {temp_c:.0f}°C"
        record_send_log(task_id, "success", detail)
        log.info("Weather task sent successfully: %s - %s", task_name, detail)
        return True, detail
    except Exception as exc:
        record_send_log(task_id, "error", "", str(exc))
        log.error("Weather task failed: %s - %s", task_name, exc)
        return False, str(exc)


def check_alert_job(task_id):
    """Check for extreme weather alerts via QWeather and send if found."""
    task = get_task(task_id)
    if not task:
        return False, f"任务 {task_id} 不存在"

    if not int(task.get("alert_enabled", 0)):
        return False, "预警未启用"

    api_host = task.get("alert_api_host", "").strip()
    api_key = task.get("alert_api_key", "").strip()
    if not api_host or not api_key:
        return False, "未配置和风天气 API"

    city = task.get("city", "Wuxi")
    city_name = task.get("city_display_name", "无锡")
    task_name = task.get("name", f"任务 {task_id}")

    log.info("Start alert check for %s - %s", task_name, city_name)
    try:
        lat, lon, _, _ = geocode_city(city)
        alerts = fetch_qweather_alerts(lat, lon, api_host, api_key)

        if alerts is None:
            return False, "和风天气 API 获取失败"

        if not alerts:
            log.info("No active alerts for %s", task_name)
            return False, "无预警"

        # 去重: 检查是否已经发送过同样的预警
        alert_ids = {a["id"] for a in alerts if a.get("id")}
        if task_id in _sent_alert_ids and alert_ids == _sent_alert_ids[task_id]:
            log.info("Alerts unchanged for %s, skip sending", task_name)
            return False, "预警未变化，跳过发送"

        _sent_alert_ids[task_id] = alert_ids

        # 获取天气数据用于邮件
        data = fetch_weather(lat, lon, forecast_days=1)
        aqi_data = fetch_air_quality(lat, lon)
        if aqi_data:
            data["air_quality"] = aqi_data

        html = build_alert_html(data, alerts, task)
        send_email(
            task,
            html,
            subject_extra=f"· ⚠ {alerts[0].get('event_type', '极端天气')} {alerts[0].get('level', '')}",
        )
        detail = "、".join(
            f"{a.get('event_type', '')}{a.get('level', '')}"
            for a in alerts[:3]
        )
        record_send_log(task_id, "alert", detail)
        log.info("Alert sent for %s: %s", task_name, detail)
        return True, detail
    except Exception as exc:
        record_send_log(task_id, "error", "", str(exc))
        log.error("Alert check failed: %s - %s", task_name, exc)
        return False, str(exc)


def reschedule_jobs():
    """Rebuild all scheduler jobs from enabled tasks."""
    scheduler.remove_all_jobs()
    for task in list_enabled_tasks():
        hour = int(task.get("send_hour", 8))
        minute = int(task.get("send_minute", 0))
        scheduler.add_job(
            send_weather_job,
            CronTrigger(hour=hour, minute=minute, timezone=TZ),
            args=[task["id"]],
            id=_job_id(task["id"]),
            name=f"Weather Email - {task.get('name', task['id'])}",
            replace_existing=True,
        )
        log.info(
            "Scheduled task %s at %02d:%02d",
            task.get("name", task["id"]),
            hour,
            minute,
        )

    for task in list_tasks():
        if int(task.get("alert_enabled", 0)) and task.get("alert_api_host", "").strip():
            interval = int(task.get("alert_interval", 30))
            scheduler.add_job(
                check_alert_job,
                IntervalTrigger(minutes=interval, timezone=TZ),
                args=[task["id"]],
                id=f"weather_alert_{task['id']}",
                name=f"Weather Alert - {task.get('name', task['id'])}",
                replace_existing=True,
            )
            log.info(
                "Scheduled alert check for %s every %d min",
                task.get("name", task["id"]),
                interval,
            )


def _job_id(task_id):
    return f"weather_email_{task_id}"


# ── Flask routes ──────────────────────────────────────────

@app.route("/")
def index():
    """Task dashboard."""
    tasks = []
    next_runs = []
    for task in list_tasks():
        job = scheduler.get_job(_job_id(task["id"]))
        next_run = _format_next_run(job)
        task["next_run"] = next_run
        if next_run != "未设置":
            next_runs.append(next_run)
        tasks.append(task)

    logs = list_send_logs(limit=10)
    stats = {
        "total": len(tasks),
        "enabled": sum(1 for task in tasks if task["enabled"]),
        "next_run": min(next_runs) if next_runs else "未设置",
    }
    return render_template("index.html", tasks=tasks, stats=stats, logs=logs)


@app.route("/config")
def config_page():
    """Compatibility route for older bookmarks."""
    tasks = list_tasks()
    if tasks:
        return redirect(url_for("edit_task", task_id=tasks[0]["id"]))
    return redirect(url_for("new_task"))


@app.route("/tasks/new", methods=["GET", "POST"])
def new_task():
    """Create a task."""
    if request.method == "POST":
        task_id = create_task(_task_data_from_form(request.form))
        reschedule_jobs()
        flash("任务已创建", "success")
        return redirect(url_for("edit_task", task_id=task_id))

    task = dict(TASK_DEFAULTS)
    task["id"] = None
    task["enabled"] = 1
    return render_template("config.html", task=task, mode="new")


@app.route("/tasks/<int:task_id>/edit", methods=["GET", "POST"])
def edit_task(task_id):
    """Edit a task."""
    task = get_task(task_id)
    if not task:
        flash("任务不存在", "error")
        return redirect(url_for("index"))

    if request.method == "POST":
        update_task(task_id, _task_data_from_form(request.form, task_id=task_id))
        reschedule_jobs()
        flash("任务已保存", "success")
        return redirect(url_for("index"))

    return render_template("config.html", task=task, mode="edit")


@app.route("/tasks/<int:task_id>/delete", methods=["POST"])
def delete_task_route(task_id):
    """Delete a task."""
    task = get_task(task_id)
    if not task:
        flash("任务不存在", "error")
    else:
        delete_task(task_id)
        reschedule_jobs()
        flash(f"已删除任务：{task.get('name', task_id)}", "success")
    return redirect(url_for("index"))


@app.route("/tasks/<int:task_id>/send-now", methods=["POST"])
def send_now(task_id):
    """Send one task immediately."""
    success, detail = send_weather_job(task_id)
    if success:
        flash(f"邮件已发送：{detail}", "success")
    else:
        flash(f"发送失败：{detail}", "error")
    return redirect(url_for("index"))


@app.route("/health")
def health():
    """Docker 健康检查端点"""
    tasks = list_tasks()
    return {
        "status": "ok",
        "tasks": len(tasks),
        "enabled": sum(1 for t in tasks if t["enabled"]),
    }


@app.route("/send-now", methods=["POST"])
def legacy_send_now():
    """Compatibility route for the old single-task action."""
    tasks = list_tasks()
    if not tasks:
        flash("还没有可发送的任务", "error")
        return redirect(url_for("index"))
    return send_now(tasks[0]["id"])


@app.route("/tasks/<int:task_id>/test-email", methods=["POST"])
def test_email(task_id):
    """发送测试邮件验证配置（不保存）"""
    task_data = _task_data_from_form(request.form, task_id=task_id)
    task_data["id"] = task_id
    try:
        test_html = (
            "<html><body style='font-family:sans-serif;padding:20px;'>"
            "<h2>✅ 测试邮件发送成功</h2>"
            "<p>SMTP 配置验证通过，可以正常发送邮件。</p>"
            f"<p>收件人: {task_data.get('email_to', '未设置')}</p>"
            "<hr><p style='color:#999;font-size:12px;'>weather-email · 测试邮件</p>"
            "</body></html>"
        )
        send_email(task_data, test_html, subject_extra="· 配置测试")
        flash("测试邮件发送成功！请检查收件箱。", "success")
    except Exception as exc:
        flash(f"测试邮件发送失败：{exc}", "error")
    return redirect(url_for("edit_task", task_id=task_id))


@app.route("/tasks/<int:task_id>/check-alerts-now", methods=["POST"])
def check_alerts_now(task_id):
    """Check and send extreme weather alerts immediately."""
    success, detail = check_alert_job(task_id)
    if "预警未启用" in detail or "未配置" in detail or "跳过发送" in detail:
        flash(detail, "error")
    elif success:
        flash(f"预警已发送：{detail}", "success")
    else:
        flash(f"预警检测失败：{detail}", "error")
    return redirect(url_for("edit_task", task_id=task_id))


@app.route("/api/weather-preview")
def weather_preview():
    """Return weather preview HTML for the configured city."""
    city = request.args.get("city", "").strip()
    if not city:
        return '<div class="preview-error">请输入城市名称</div>'

    try:
        lat, lon, name, admin = geocode_city(city)
    except ValueError as exc:
        return f'<div class="preview-error">未找到城市: {city}</div>'
    except Exception as exc:
        log.warning("Geocoding failed for preview: %s", exc)
        return '<div class="preview-error">查询失败，请检查网络</div>'

    try:
        weather_data = fetch_weather(lat, lon, forecast_days=7)
        aqi_data = fetch_air_quality(lat, lon)
    except Exception as exc:
        log.warning("Weather fetch failed for preview: %s", exc)
        return '<div class="preview-error">获取天气数据失败</div>'

    cur = weather_data["current"]
    daily_list = weather_data.get("daily", [])
    daily_today = daily_list[0] if daily_list else {}
    hourly_list = weather_data.get("hourly", [])

    preview = {
        "current": {
            "weather_icon": weather_code_to_icon(cur["weather_code"]),
            "weather_desc": weather_code_to_cn(cur["weather_code"]),
            "temp_c": f"{cur['temp_c']:.0f}",
            "feels_like_c": f"{cur['feels_like_c']:.0f}",
            "humidity": cur["humidity"],
            "wind_dir_text": cur["wind_dir_text"],
            "wind_speed_kmh": f"{cur['wind_speed_kmh']:.0f}",
            "uv_index": cur["uv_index"],
            "visibility_km": f"{cur['visibility_km']:.1f}",
        },
        "daily_today": {
            "max_c": f"{daily_today.get('max_c', 0):.0f}",
            "min_c": f"{daily_today.get('min_c', 0):.0f}",
            "sunrise": daily_today.get("sunrise", "--:--"),
            "sunset": daily_today.get("sunset", "--:--"),
            "precip_prob_max": daily_today.get("precip_prob_max", 0),
        },
        "hourly": [
            {
                "time": h["time"],
                "weather_icon": weather_code_to_icon(h["weather_code"]),
                "temp_c": f"{h['temp_c']:.0f}",
            }
            for h in hourly_list[:8]
        ],
        "daily": [
            {
                "date_label": d["date_label"],
                "weather_icon": weather_code_to_icon(d["weather_code"]),
                "max_c": f"{d['max_c']:.0f}",
                "min_c": f"{d['min_c']:.0f}",
            }
            for d in daily_list[:4]
        ],
        "aqi": _make_aqi_info(aqi_data),
    }

    from datetime import datetime as dt_now
    now_str = dt_now.now(TZ).strftime("%m-%d %H:%M")

    city_name = name
    if admin:
        city_name = f"{name}, {admin}"

    return render_template(
        "_weather_preview.html",
        data=preview,
        city_name=city_name,
        now_str=now_str,
    )


def _make_aqi_info(aqi_data):
    if not aqi_data:
        return {"html": "无数据", "css_class": "aqi-unknown"}
    aqi_val = aqi_data["aqi"]
    if aqi_val <= 20:
        css_class = "aqi-good"
    elif aqi_val <= 40:
        css_class = "aqi-fair"
    elif aqi_val <= 60:
        css_class = "aqi-moderate"
    elif aqi_val <= 80:
        css_class = "aqi-poor"
    elif aqi_val <= 100:
        css_class = "aqi-bad"
    else:
        css_class = "aqi-very-bad"
    return {
        "html": f"{aqi_data['icon']} {aqi_data['level']} {aqi_data['aqi']}",
        "css_class": css_class,
    }


def _task_data_from_form(form, task_id=None):
    data = {
        "name": form.get("name", ""),
        "enabled": "1" if form.get("enabled") == "1" else "0",
        "smtp_server": form.get("smtp_server", ""),
        "smtp_port": form.get("smtp_port", "465"),
        "smtp_use_ssl": form.get("smtp_use_ssl", "true"),
        "smtp_username": form.get("smtp_username", ""),
        "smtp_password": form.get("smtp_password", ""),
        "smtp_from": form.get("smtp_from", ""),
        "smtp_from_name": form.get("smtp_from_name", "天气助手"),
        "email_to": form.get("email_to", ""),
        "subject_prefix": form.get("subject_prefix", "[天气日报]"),
        "send_hour": form.get("send_hour", "8"),
        "send_minute": form.get("send_minute", "0"),
        "city": form.get("city", "Wuxi"),
        "city_display_name": form.get("city_display_name", "无锡"),
        "alert_enabled": "1" if form.get("alert_enabled") == "1" else "0",
        "alert_api_host": form.get("alert_api_host", ""),
        "alert_api_key": form.get("alert_api_key", ""),
        "alert_interval": form.get("alert_interval", "30"),
    }
    if task_id is not None and not data["smtp_password"]:
        old = get_task(task_id)
        if old:
            data["smtp_password"] = old.get("smtp_password", "")
    if task_id is not None and not data["alert_api_key"]:
        old = get_task(task_id)
        if old:
            data["alert_api_key"] = old.get("alert_api_key", "")
    return data


def _format_next_run(job):
    if not job or not job.next_run_time:
        return "未设置"
    return job.next_run_time.astimezone(TZ).strftime("%Y-%m-%d %H:%M")


# ── Startup ───────────────────────────────────────────────

def _shutdown_handler(signum, frame):
    log.info("收到信号 %s，正在关闭调度器...", signum)
    scheduler.shutdown(wait=False)
    log.info("调度器已关闭")
    os._exit(0)


def main():
    import signal
    signal.signal(signal.SIGTERM, _shutdown_handler)
    signal.signal(signal.SIGINT, _shutdown_handler)

    log.info("weather-email service starting")
    init_db()
    reschedule_jobs()
    scheduler.start()
    log.info("Web UI: http://0.0.0.0:5000")
    app.run(host="0.0.0.0", port=5000, debug=False)


if __name__ == "__main__":
    main()
