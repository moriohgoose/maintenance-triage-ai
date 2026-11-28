"""Настройки приложения: ключи и выбор модели.

Секреты (API-ключ) никогда не пишутся в код. Они читаются:
  * локально — из файла .env (его читает библиотека python-dotenv);
  * на Streamlit Cloud — из настроек приложения (Secrets), см. README;
  * в любом окружении — из обычных переменных окружения.
"""

import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()  # подхватывает .env, если он есть; если нет — ничего не делает

YANDEX_BASE_URL = "https://llm.api.cloud.yandex.net/v1"

# Модели, которые имеет смысл сравнивать. Ключ — короткое имя для интерфейса,
# значение — идентификатор модели в Yandex AI Studio.
AVAILABLE_MODELS = {
    "YandexGPT 5.1 Pro": "yandexgpt-5.1/latest",
    "YandexGPT 5 Pro": "yandexgpt-5-pro/latest",
    "YandexGPT 5 Lite": "yandexgpt-lite/latest",
    "Alice AI LLM": "aliceai-llm/latest",
    "Qwen 3.6 35B": "qwen3.6-35b-a3b/latest",
}
DEFAULT_MODEL = "yandexgpt-5.1/latest"


@dataclass
class Settings:
    api_key: str
    folder_id: str
    model: str


def _get(name: str) -> str | None:
    """Ищет настройку в переменных окружения, а затем в секретах Streamlit."""
    value = os.getenv(name)
    if value:
        return value
    try:
        import streamlit as st  # импорт внутри функции: Streamlit нужен не всегда

        return st.secrets.get(name)
    except Exception:
        return None


def get_settings(model: str | None = None) -> Settings:
    api_key = _get("YANDEX_API_KEY")
    folder_id = _get("YANDEX_FOLDER_ID")
    missing = [name for name, value in [("YANDEX_API_KEY", api_key), ("YANDEX_FOLDER_ID", folder_id)] if not value]
    if missing:
        raise RuntimeError(
            f"Не заданы настройки: {', '.join(missing)}. "
            "Скопируйте .env.example в .env и заполните значения."
        )
    return Settings(
        api_key=api_key,
        folder_id=folder_id,
        model=model or _get("YANDEX_MODEL") or DEFAULT_MODEL,
    )
