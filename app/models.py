# -*- coding: utf-8 -*-
"""SQLite persistence for weather-email configuration and tasks."""

from __future__ import annotations

import logging
import os
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

import pytz

_ENCRYPT_AVAILABLE = False
try:
    from app.crypto import decrypt_value as _decrypt, encrypt_value as _encrypt
    _ENCRYPT_AVAILABLE = True
except ImportError:
    _encrypt = _decrypt = lambda x: x

log = logging.getLogger(__name__)

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "weather-email.db"

DEFAULTS = {
    "smtp_server": "smtp.qq.com",
    "smtp_port": "465",
    "smtp_use_ssl": "true",
    "smtp_username": "",
    "smtp_password": "",
    "smtp_from": "",
    "smtp_from_name": "天气助手",
    "email_to": "",
    "subject_prefix": "[天气日报]",
    "send_hour": "8",
    "send_minute": "0",
    "city": "Wuxi",
    "city_display_name": "无锡",
}

TASK_DEFAULTS = {
    "name": "默认天气日报",
    "enabled": "1",
    **DEFAULTS,
    "alert_enabled": "0",
    "alert_api_host": "",
    "alert_api_key": "",
    "alert_interval": "30",
}

TASK_FIELDS = (
    "name",
    "enabled",
    "smtp_server",
    "smtp_port",
    "smtp_use_ssl",
    "smtp_username",
    "smtp_password",
    "smtp_from",
    "smtp_from_name",
    "email_to",
    "subject_prefix",
    "send_hour",
    "send_minute",
    "city",
    "city_display_name",
    "alert_enabled",
    "alert_api_host",
    "alert_api_key",
    "alert_interval",
)

ALERT_FIELDS = ("alert_enabled", "alert_api_host", "alert_api_key", "alert_interval")

ENV_MAP = {
    "smtp_server": "SMTP_SERVER",
    "smtp_port": "SMTP_PORT",
    "smtp_use_ssl": "SMTP_USE_SSL",
    "smtp_username": "SMTP_USERNAME",
    "smtp_password": "SMTP_PASSWORD",
    "smtp_from": "SMTP_FROM",
    "smtp_from_name": "SMTP_FROM_NAME",
    "email_to": "EMAIL_TO",
    "subject_prefix": "SUBJECT_PREFIX",
    "send_hour": "SEND_HOUR",
    "send_minute": "SEND_MINUTE",
}


def _get_conn() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    """Initialize tables and migrate the old single config to a default task."""
    conn = _get_conn()
    conn.execute(
        "CREATE TABLE IF NOT EXISTS config (key TEXT PRIMARY KEY, value TEXT)"
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            enabled INTEGER NOT NULL DEFAULT 1,
            smtp_server TEXT NOT NULL DEFAULT '',
            smtp_port TEXT NOT NULL DEFAULT '465',
            smtp_use_ssl TEXT NOT NULL DEFAULT 'true',
            smtp_username TEXT NOT NULL DEFAULT '',
            smtp_password TEXT NOT NULL DEFAULT '',
            smtp_from TEXT NOT NULL DEFAULT '',
            smtp_from_name TEXT NOT NULL DEFAULT '天气助手',
            email_to TEXT NOT NULL DEFAULT '',
            subject_prefix TEXT NOT NULL DEFAULT '[天气日报]',
            send_hour INTEGER NOT NULL DEFAULT 8,
            send_minute INTEGER NOT NULL DEFAULT 0,
            city TEXT NOT NULL DEFAULT 'Wuxi',
            city_display_name TEXT NOT NULL DEFAULT '无锡',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS send_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_id INTEGER NOT NULL,
            status TEXT NOT NULL,
            weather_summary TEXT NOT NULL DEFAULT '',
            error_message TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    _ensure_legacy_config(conn)
    _migrate_config_to_default_task(conn)
    _migrate_passwords(conn)
    _ensure_alert_columns(conn)
    conn.commit()
    conn.close()


def _ensure_legacy_config(conn: sqlite3.Connection) -> None:
    existing = {row["key"] for row in conn.execute("SELECT key FROM config")}
    for key, default_val in DEFAULTS.items():
        if key not in existing:
            env_key = ENV_MAP.get(key)
            env_val = os.getenv(env_key, "") if env_key else ""
            value = env_val if env_val else default_val
            conn.execute("INSERT INTO config (key, value) VALUES (?, ?)", (key, value))
            log.info(
                "config init: %s = %s (source: %s)",
                key,
                _mask_value(key, value),
                "env" if env_val else "default",
            )


def _migrate_config_to_default_task(conn: sqlite3.Connection) -> None:
    count = conn.execute("SELECT COUNT(*) AS count FROM tasks").fetchone()["count"]
    if count:
        return

    config = _get_all_configs_from_conn(conn)
    task = dict(TASK_DEFAULTS)
    task.update(config)
    task["name"] = TASK_DEFAULTS["name"]
    task["enabled"] = "1"
    if task.get("smtp_password") and not task["smtp_password"].startswith("enc:"):
        task["smtp_password"] = _encrypt(task["smtp_password"])
    _insert_task(conn, task)
    log.info("legacy config migrated to default task")


def _migrate_passwords(conn: sqlite3.Connection) -> None:
    """Encrypt existing plaintext passwords in tasks table."""
    rows = conn.execute("SELECT id, smtp_password FROM tasks").fetchall()
    for row in rows:
        pwd = row["smtp_password"]
        if pwd and not pwd.startswith("enc:"):
            encrypted = _encrypt(pwd)
            conn.execute("UPDATE tasks SET smtp_password = ? WHERE id = ?", (encrypted, row["id"]))
            log.info("Migrated password for task %s", row["id"])

    rows2 = conn.execute("SELECT key, value FROM config WHERE key = 'smtp_password'").fetchall()
    for row in rows2:
        pwd = row["value"]
        if pwd and not pwd.startswith("enc:"):
            encrypted = _encrypt(pwd)
            conn.execute("INSERT OR REPLACE INTO config (key, value) VALUES ('smtp_password', ?)", (encrypted,))
            log.info("Migrated smtp_password in legacy config")


def _ensure_alert_columns(conn: sqlite3.Connection) -> None:
    """Add alert-related columns to tasks table if they don't exist."""
    existing = {row["name"] for row in conn.execute("PRAGMA table_info(tasks)")}
    alert_cols = [
        ("alert_enabled", "INTEGER NOT NULL DEFAULT 0"),
        ("alert_api_host", "TEXT NOT NULL DEFAULT ''"),
        ("alert_api_key", "TEXT NOT NULL DEFAULT ''"),
        ("alert_interval", "INTEGER NOT NULL DEFAULT 30"),
    ]
    for col_name, col_def in alert_cols:
        if col_name not in existing:
            conn.execute(f"ALTER TABLE tasks ADD COLUMN {col_name} {col_def}")
            log.info("Added column %s to tasks table", col_name)


def get_config(key: str) -> str:
    """Get a legacy config value."""
    conn = _get_conn()
    row = conn.execute("SELECT value FROM config WHERE key = ?", (key,)).fetchone()
    conn.close()
    if row:
        return row["value"]
    return DEFAULTS.get(key, "")


def get_all_configs() -> dict[str, str]:
    """Get all legacy config values."""
    conn = _get_conn()
    result = _get_all_configs_from_conn(conn)
    conn.close()
    return result


def _get_all_configs_from_conn(conn: sqlite3.Connection) -> dict[str, str]:
    rows = conn.execute("SELECT key, value FROM config").fetchall()
    result = dict(DEFAULTS)
    for row in rows:
        result[row["key"]] = row["value"]
    return result


def set_config(key: str, value: str) -> None:
    """Set a legacy config value."""
    conn = _get_conn()
    conn.execute(
        "INSERT OR REPLACE INTO config (key, value) VALUES (?, ?)",
        (key, str(value)),
    )
    conn.commit()
    conn.close()


def save_configs(data: dict[str, str]) -> None:
    """Save legacy config values."""
    conn = _get_conn()
    for key, value in data.items():
        if key in DEFAULTS:
            conn.execute(
                "INSERT OR REPLACE INTO config (key, value) VALUES (?, ?)",
                (key, str(value)),
            )
    conn.commit()
    conn.close()


def list_tasks() -> list[dict[str, Any]]:
    """Return all tasks ordered by creation."""
    conn = _get_conn()
    rows = conn.execute("SELECT * FROM tasks ORDER BY id ASC").fetchall()
    conn.close()
    return [_row_to_task(row) for row in rows]


def list_enabled_tasks() -> list[dict[str, Any]]:
    """Return enabled tasks ordered by creation."""
    conn = _get_conn()
    rows = conn.execute(
        "SELECT * FROM tasks WHERE enabled = 1 ORDER BY id ASC"
    ).fetchall()
    conn.close()
    return [_row_to_task(row) for row in rows]


def get_task(task_id: int) -> dict[str, Any] | None:
    """Return one task or None."""
    conn = _get_conn()
    row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    conn.close()
    return _row_to_task(row) if row else None


def create_task(data: dict[str, Any]) -> int:
    """Create a task and return its id."""
    conn = _get_conn()
    task_id = _insert_task(conn, _normalize_task_data(data))
    conn.commit()
    conn.close()
    return task_id


def update_task(task_id: int, data: dict[str, Any]) -> None:
    """Update an existing task."""
    values = _normalize_task_data(data)
    assignments = ", ".join(f"{field} = ?" for field in TASK_FIELDS)
    params = [values[field] for field in TASK_FIELDS]
    params.append(task_id)

    conn = _get_conn()
    conn.execute(
        f"UPDATE tasks SET {assignments}, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
        params,
    )
    conn.commit()
    conn.close()


def delete_task(task_id: int) -> None:
    """Delete a task."""
    conn = _get_conn()
    conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
    conn.commit()
    conn.close()


_LOG_CLEANUP_LIMIT = 500
_LOG_CLEANUP_KEEP = 200
_TZ = pytz.timezone("Asia/Hong_Kong")


def record_send_log(task_id: int, status: str, weather_summary: str = "", error_message: str = "") -> None:
    conn = _get_conn()
    now_str = datetime.now(_TZ).strftime("%Y-%m-%d %H:%M:%S")
    conn.execute(
        "INSERT INTO send_logs (task_id, status, weather_summary, error_message, created_at) VALUES (?, ?, ?, ?, ?)",
        (task_id, status, weather_summary, error_message, now_str),
    )
    _cleanup_send_logs(conn)
    conn.commit()
    conn.close()


def list_send_logs(task_id: int | None = None, limit: int = 20) -> list[dict[str, Any]]:
    conn = _get_conn()
    if task_id:
        rows = conn.execute(
            "SELECT * FROM send_logs WHERE task_id = ? ORDER BY id DESC LIMIT ?",
            (task_id, limit),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM send_logs ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def _cleanup_send_logs(conn: sqlite3.Connection) -> None:
    count = conn.execute("SELECT COUNT(*) AS c FROM send_logs").fetchone()["c"]
    if count > _LOG_CLEANUP_LIMIT:
        keep_ids = conn.execute(
            "SELECT id FROM send_logs ORDER BY id DESC LIMIT ?",
            (_LOG_CLEANUP_KEEP,),
        ).fetchall()
        if keep_ids:
            ids = [r["id"] for r in keep_ids]
            placeholders = ",".join("?" for _ in ids)
            conn.execute(
                f"DELETE FROM send_logs WHERE id NOT IN ({placeholders})",
                ids,
            )
            log.info("Cleaned up send_logs: kept %s records", len(ids))


def _insert_task(conn: sqlite3.Connection, data: dict[str, Any]) -> int:
    values = _normalize_task_data(data)
    fields = ", ".join(TASK_FIELDS)
    placeholders = ", ".join("?" for _ in TASK_FIELDS)
    cursor = conn.execute(
        f"INSERT INTO tasks ({fields}) VALUES ({placeholders})",
        [values[field] for field in TASK_FIELDS],
    )
    return cursor.lastrowid


def _normalize_task_data(data: dict[str, Any]) -> dict[str, Any]:
    normalized = dict(TASK_DEFAULTS)
    normalized.update({key: value for key, value in data.items() if key in TASK_FIELDS})

    normalized["name"] = str(normalized.get("name") or "").strip() or "未命名任务"
    normalized["enabled"] = 1 if str(normalized.get("enabled", "0")).lower() in (
        "1",
        "true",
        "on",
        "yes",
    ) else 0
    normalized["smtp_use_ssl"] = (
        "true"
        if str(normalized.get("smtp_use_ssl", "true")).lower() in ("1", "true", "on", "yes")
        else "false"
    )
    normalized["send_hour"] = _clamp_int(normalized.get("send_hour"), 0, 23, 8)
    normalized["send_minute"] = _clamp_int(normalized.get("send_minute"), 0, 59, 0)
    normalized["alert_interval"] = _clamp_int(normalized.get("alert_interval"), 5, 360, 30)
    normalized["alert_enabled"] = 1 if str(normalized.get("alert_enabled", "0")).lower() in (
        "1",
        "true",
        "on",
        "yes",
    ) else 0

    for key in TASK_FIELDS:
        if key not in ("enabled", "send_hour", "send_minute"):
            normalized[key] = str(normalized.get(key, "")).strip()

    if normalized["smtp_password"] and not normalized["smtp_password"].startswith("enc:"):
        normalized["smtp_password"] = _encrypt(normalized["smtp_password"])

    if normalized.get("alert_api_key") and not normalized["alert_api_key"].startswith("enc:"):
        normalized["alert_api_key"] = _encrypt(normalized["alert_api_key"])

    return normalized


def _row_to_task(row: sqlite3.Row) -> dict[str, Any]:
    task = dict(row)
    task["enabled"] = int(task.get("enabled") or 0)
    task["send_hour"] = int(task.get("send_hour") or 0)
    task["send_minute"] = int(task.get("send_minute") or 0)
    task["alert_enabled"] = int(task.get("alert_enabled") or 0)
    task["alert_interval"] = int(task.get("alert_interval") or 30)
    if task.get("smtp_password"):
        task["smtp_password"] = _decrypt(task["smtp_password"])
    if task.get("alert_api_key"):
        task["alert_api_key"] = _decrypt(task["alert_api_key"])
    return task


def _clamp_int(value: Any, min_value: int, max_value: int, default: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return max(min_value, min(max_value, number))


def _mask_value(key: str, value: str) -> str:
    """Mask sensitive values for logs."""
    if key in ("smtp_password", "alert_api_key"):
        return "***" if value else "(empty)"
    return value
