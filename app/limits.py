"""Лимиты использования для публичного демо: на сессию и общий суточный лимит запросов к модели.

Лимит сессии сбрасывается перезагрузкой страницы, поэтому есть и общий суточный —
он защищает бюджет. Значения можно переопределить в .env или секретах Streamlit.
"""

import threading
from datetime import date

import streamlit as st

from core.config import get_setting

SESSION_REQUESTS = int(get_setting("LIMIT_SESSION_REQUESTS") or 20)   # сообщений в чате за сессию
SESSION_EVAL_RUNS = int(get_setting("LIMIT_SESSION_EVAL_RUNS") or 2)  # прогонов оценки за сессию
DAILY_LLM_CALLS = int(get_setting("LIMIT_DAILY_LLM_CALLS") or 1000)   # запросов к модели в сутки на всё приложение

CALLS_PER_REQUEST = 2  # извлечение фактов + рекомендации


@st.cache_resource
def _daily_counter() -> dict:
    # cache_resource: один объект на весь процесс, общий для всех посетителей.
    return {"date": date.today(), "calls": 0, "lock": threading.Lock()}


def _usage() -> dict:
    return st.session_state.setdefault("usage", {"requests": 0, "eval_runs": 0})


def _consume_daily(calls: int) -> bool:
    counter = _daily_counter()
    with counter["lock"]:
        if counter["date"] != date.today():
            counter["date"], counter["calls"] = date.today(), 0
        if counter["calls"] + calls > DAILY_LLM_CALLS:
            return False
        counter["calls"] += calls
        return True


def try_request() -> str | None:
    """Учитывает сообщение в чате. Возвращает текст ошибки, если лимит исчерпан."""
    usage = _usage()
    if usage["requests"] >= SESSION_REQUESTS:
        return f"Лимит демо-версии: не больше {SESSION_REQUESTS} сообщений за сессию."
    if not _consume_daily(CALLS_PER_REQUEST):
        return "Суточный лимит запросов демо-версии исчерпан. Попробуйте завтра."
    usage["requests"] += 1
    return None


def try_eval_run(cases: int) -> str | None:
    """Учитывает прогон оценки на cases заявках."""
    usage = _usage()
    if usage["eval_runs"] >= SESSION_EVAL_RUNS:
        return f"Лимит демо-версии: не больше {SESSION_EVAL_RUNS} прогонов оценки за сессию."
    if not _consume_daily(cases):
        return "Суточный лимит запросов демо-версии исчерпан. Попробуйте завтра."
    usage["eval_runs"] += 1
    return None


def remaining_caption() -> str:
    usage = _usage()
    return (f"Демо-версия: осталось сообщений — {SESSION_REQUESTS - usage['requests']}, "
            f"прогонов оценки — {SESSION_EVAL_RUNS - usage['eval_runs']}")
