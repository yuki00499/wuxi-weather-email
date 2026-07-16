# -*- coding: utf-8 -*-
"""SMTP 密码加密解密 - Fernet 对称加密"""

import base64
import logging
import os
from hashlib import pbkdf2_hmac

from cryptography.fernet import Fernet, InvalidToken

log = logging.getLogger(__name__)

ENCRYPTED_PREFIX = "enc:"
_SALT = b"weather-email-v1"


def _derive_key() -> bytes:
    secret = os.getenv("SECRET_KEY", "dev-secret-key-do-not-use-in-production")
    derived = pbkdf2_hmac("sha256", secret.encode(), _SALT, 100000)
    return base64.urlsafe_b64encode(derived)


def encrypt_value(value: str) -> str:
    if not value:
        return value
    try:
        f = Fernet(_derive_key())
        token = f.encrypt(value.encode())
        return ENCRYPTED_PREFIX + token.decode()
    except Exception as exc:
        log.warning("加密失败: %s", exc)
        return value


def decrypt_value(value: str) -> str:
    if not value or not value.startswith(ENCRYPTED_PREFIX):
        return value
    try:
        f = Fernet(_derive_key())
        return f.decrypt(value[len(ENCRYPTED_PREFIX):].encode()).decode()
    except InvalidToken:
        log.warning("解密失败（SECRET_KEY 可能已更改），返回原值")
        return value[len(ENCRYPTED_PREFIX):]
    except Exception as exc:
        log.warning("解密失败: %s", exc)
        return value
