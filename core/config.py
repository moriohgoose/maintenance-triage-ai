"""Настройки: ключ, каталог и модель из переменных окружения, .env или секретов Streamlit."""

import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()

YANDEX_BASE_URL = "https://llm.api.cloud.yandex.net/v1"

# Название для интерфейса -> идентификатор модели в Yandex AI Studio.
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


def get_setting(name: str) -> str | None:
    """Переменная окружения, а если её нет — секрет Streamlit."""
    value = os.getenv(name)
    if value:
        return value
    try:
        import streamlit as st

        return st.secrets.get(name)
    except Exception:
        return None


def get_settings(model: str | None = None) -> Settings:
    api_key = get_setting("YANDEX_API_KEY")
    folder_id = get_setting("YANDEX_FOLDER_ID")
    missing = [name for name, value in [("YANDEX_API_KEY", api_key), ("YANDEX_FOLDER_ID", folder_id)] if not value]
    if missing:
        raise RuntimeError(
            f"Не заданы настройки: {', '.join(missing)}. "
            "Скопируйте .env.example в .env и заполните значения."
        )
    return Settings(
        api_key=api_key,
        folder_id=folder_id,
        model=model or get_setting("YANDEX_MODEL") or DEFAULT_MODEL,
    )
