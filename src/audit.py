from __future__ import annotations

import os
import re
from typing import Any

from dotenv import load_dotenv

load_dotenv()

REDACTED_TOKEN = "[REDACTED_SECRET]"

SECRET_ENV_VARS = (
    "GEMINI_API_KEY",
    "GEMINI_API_KEYS",
    "FIT_API_KEY",
    "FIT_API_KEYS",
)

SECRET_PATTERNS = (
    re.compile(r"AIza[0-9A-Za-z_-]{20,}"),
    re.compile(r"sk-[0-9A-Za-z_-]{16,}"),
)

def _get_env_secrets() -> list[str]:
    """Lấy danh sách các API key thật từ biến môi trường (hỗ trợ nhiều key cách nhau bằng dấu phẩy)."""
    secrets: set[str] = set()
    for var_name in SECRET_ENV_VARS:
        raw = os.getenv(var_name, "")
        for part in raw.split(","):
            token = part.strip()
            if len(token) >= 6:
                secrets.add(token)

    return sorted(secrets, key=len, reverse=True)


def _redact_string(text: str, env_secrets: list[str]) -> str:
    """Che toàn bộ API key trong 1 chuỗi (cả giá trị từ env lẫn các mẫu Regex)."""
    result = text

    for secret in env_secrets:
        if secret in result:
            result = result.replace(secret, REDACTED_TOKEN)
    for pattern in SECRET_PATTERNS:
        result = pattern.sub(REDACTED_TOKEN, result)
    return result


def redact_secrets(obj: Any) -> Any:
    """Đệ quy quét và che API key trong str, dict, list, tuple thành [REDACTED_SECRET]."""
    env_secrets = _get_env_secrets()

    def _walk(value: Any) -> Any:
        if isinstance(value, str):
            return _redact_string(value, env_secrets)
        if isinstance(value, dict):
            return {
                (_walk(k) if isinstance(k, str) else k): _walk(v)
                for k, v in value.items()
            }
        if isinstance(value, list):
            return [_walk(item) for item in value]
        if isinstance(value, tuple):
            return tuple(_walk(item) for item in value)
        return value

    return _walk(obj)
