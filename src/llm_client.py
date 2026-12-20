import os

from dotenv import load_dotenv
from openai import APIStatusError, OpenAI

load_dotenv()

ROTATE_STATUS_CODES = {401, 402, 403, 429}  # HTTP status codes to trigger key rotation


def _load_config() -> tuple[list[str], str, str]:
    provider = os.getenv("LLM_PROVIDER", "").strip().lower()

    if not provider:
        provider = (
            "fit"
            if (os.getenv("FIT_API_KEYS", "").strip() or os.getenv("FIT_API_KEY", "").strip())
            else "gemini"
        )

    if provider == "fit":
        raw_keys = os.getenv("FIT_API_KEYS", "").strip() or os.getenv("FIT_API_KEY", "").strip()
        base_url = os.getenv("FIT_BASE_URL", "").strip()
        model = os.getenv("FIT_MODEL", "").strip() or os.getenv("MODEL_NAME", "").strip()
    elif provider == "gemini":
        raw_keys = os.getenv("GEMINI_API_KEYS", "").strip() or os.getenv("GEMINI_API_KEY", "").strip()
        base_url = os.getenv(
            "GEMINI_BASE_URL",
            "https://generativelanguage.googleapis.com/v1beta/openai/",
        ).strip()
        model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
    else:
        raise ValueError(f"LLM Provider khong hop le: {provider!r}")

    keys = [k.strip() for k in raw_keys.split(",") if k.strip()]
    if not keys or not base_url or not model:
        raise ValueError(f"Thieu API key / BASE_URL / MODEL cho provider {provider} trong .env!")

    return keys, base_url, model


class RotatingLLMClient:
    def __init__(self, keys: list[str], base_url: str, model: str) -> None:
        self.model = model
        self._clients = [
            OpenAI(api_key=k, base_url=base_url, max_retries=0) for k in keys
        ]

        self._idx = 0

    def chat_completion(self, *, messages: list[dict], **kwargs):
        total = len(self._clients)
        last_err: Exception | None = None

        for _ in range(total):
            cur = self._idx
            try:
                return self._clients[cur].chat.completions.create(
                    model=self.model,
                    messages=messages,
                    **kwargs,
                )
            except APIStatusError as err:
                if err.status_code not in ROTATE_STATUS_CODES:
                    raise
                last_err = err
                self._idx = (cur + 1) % total

                print(
                    f"[LLM] Key #{cur + 1} gặp lỗi HTTP {err.status_code}, "
                    f"chuyển sang Key #{self._idx + 1}..."
                    )

        raise RuntimeError(
            f"Ca {total} API key deu het quota hoac khong hop le."
        ) from last_err

_llm: RotatingLLMClient | None = None

def get_llm() -> RotatingLLMClient:
    global _llm
    if _llm is None:
        keys, base_url, model = _load_config()
        _llm = RotatingLLMClient(keys, base_url, model)
    return _llm
