import os
import tempfile
from pathlib import Path

from app.models import (
    DB_PATH,
    _normalize_task_data,
    _row_to_task,
    _clamp_int,
    _mask_value,
)


def test_clamp_int():
    assert _clamp_int("5", 0, 23, 8) == 5
    assert _clamp_int("99", 0, 23, 8) == 23
    assert _clamp_int("-1", 0, 23, 8) == 0
    assert _clamp_int("abc", 0, 23, 8) == 8
    assert _clamp_int(None, 0, 23, 8) == 8


def test_mask_value():
    assert _mask_value("smtp_password", "secret") == "***"
    assert _mask_value("smtp_password", "") == "(empty)"
    assert _mask_value("smtp_server", "smtp.qq.com") == "smtp.qq.com"


def test_normalize_task_data_defaults():
    data = _normalize_task_data({})
    assert data["name"] == "默认天气日报"
    assert data["send_hour"] == 8
    assert data["send_minute"] == 0
    assert data["city"] == "Wuxi"
    assert data["city_display_name"] == "无锡"


def test_normalize_task_data_empty_name():
    data = _normalize_task_data({"name": ""})
    assert data["name"] == "未命名任务"


def test_normalize_task_data_enabled():
    data = _normalize_task_data({"enabled": "1"})
    assert data["enabled"] == 1
    data = _normalize_task_data({"enabled": "0"})
    assert data["enabled"] == 0


def test_normalize_task_data_password_preserved_if_encrypted():
    enc = "enc:gAAAAABmocked"
    data = _normalize_task_data({"smtp_password": enc})
    assert data["smtp_password"] == enc


def test_row_to_task_converts_types():
    class MockRow(dict):
        pass

    row = MockRow({
        "id": 1,
        "name": "test",
        "enabled": 1,
        "send_hour": 8,
        "send_minute": 30,
        "city": "Wuxi",
        "city_display_name": "无锡",
        "smtp_password": "",
        "smtp_server": "",
        "smtp_port": "465",
        "smtp_use_ssl": "true",
        "smtp_username": "",
        "smtp_from": "",
        "smtp_from_name": "",
        "email_to": "",
        "subject_prefix": "",
        "created_at": "",
        "updated_at": "",
    })
    task = _row_to_task(row)
    assert task["enabled"] == 1
    assert task["send_hour"] == 8
    assert task["send_minute"] == 30
