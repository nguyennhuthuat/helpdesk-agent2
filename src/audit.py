from __future__ import annotations

import json
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

load_dotenv()

REDACTED_TOKEN = "[REDACTED_SECRET]"
PROJECT_ROOT: Path = Path(__file__).resolve().parent.parent
DEFAULT_AUDIT_PATH: Path = PROJECT_ROOT / "logs" / "audit_log.jsonl"
DEFAULT_TRACE_DIR: Path = PROJECT_ROOT / "logs" / "traces"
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



class AuditLogger:
    """Ghi nhật ký gọi Tool (audit_log.jsonl) và trace từng lượt chạy (traces/<run_id>.jsonl)."""
    def __init__(
        self,
        audit_path: str | Path | None = DEFAULT_AUDIT_PATH,
        trace_dir: str | Path | None = DEFAULT_TRACE_DIR,
    ) -> None:
        raw_audit = str(audit_path).strip() if audit_path is not None else ""
        raw_trace = str(trace_dir).strip() if trace_dir is not None else ""

        self.audit_path = Path(raw_audit) if raw_audit else DEFAULT_AUDIT_PATH
        self.trace_dir = Path(raw_trace) if raw_trace else DEFAULT_TRACE_DIR

    def _append_jsonl(self, path: Path, record: dict[str, Any]) -> dict[str, Any]:
        """Che secret rồi nối đúng 1 dòng JSON hợp lệ vào cuối file .jsonl."""
        safe_record = redact_secrets(record)
        path.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps(safe_record, ensure_ascii=False, default=str)
        with open(path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
        return safe_record

    def log_tool_call(
        self,
        run_id: str,
        session_id: str,
        tool_name: str,
        risk_level: int,
        args: dict[str, Any] | None,
        ok: bool,
        transport: str = "local",
        approved: bool | None = None,
    ) -> dict[str, Any]:
        """Ghi 1 dòng audit cho mỗi lần gọi Tool vào audit_log.jsonl."""
        record = {
            "timestamp": datetime.now().isoformat(timespec="seconds"),
            "run_id": (run_id or "").strip() or "unknown",
            "session_id": (session_id or "").strip() or "unknown",
            "tool_name": (tool_name or "").strip() or "unknown",
            "risk_level": int(risk_level),
            "args": args if args is not None else {},
            "ok": bool(ok),
            "transport": (transport or "").strip() or "local",
            "approved": approved,
        }

        return self._append_jsonl(self.audit_path, record)

    def log_trace_event(
        self,
        run_id: str,
        event_type: str,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Ghi 1 sự kiện vào file trace riêng traces/<run_id>.jsonl."""
        safe_run_id = re.sub(r"[^0-9A-Za-z_-]", "_", (run_id or "unknown").strip()) or "unknown"
        record = {
            "timestamp": datetime.now().isoformat(timespec="seconds"),
            "run_id": (run_id or "").strip() or "unknown",
            "event_type": (event_type or "").strip() or "unknown",
            "payload": payload if payload is not None else {},
        }
        trace_path = self.trace_dir / f"{safe_run_id}.jsonl"
        return self._append_jsonl(trace_path, record)
