"""Общие элементы интерфейса: выбор модели, карточка заявки."""

import json

import streamlit as st

from core.catalog import load_departments, load_rules
from core.config import AVAILABLE_MODELS, DEFAULT_MODEL, get_settings
from core.llm_client import LLMClient
from core.pipeline import TriagePipeline
from core.schema import TriageResult

PRIORITY_ICONS = {"critical": "🔴", "high": "🟠", "medium": "🟡", "low": "🟢"}


def model_selector() -> str:
    names = list(AVAILABLE_MODELS)
    default = next(i for i, name in enumerate(names) if AVAILABLE_MODELS[name] == DEFAULT_MODEL)
    name = st.sidebar.selectbox("Модель", names, index=default, key="model_name")
    return AVAILABLE_MODELS[name]


@st.cache_resource(show_spinner=False)
def get_pipeline(model: str) -> TriagePipeline:
    return TriagePipeline(LLMClient(get_settings(model)))


def check_settings() -> None:
    try:
        get_settings()
    except RuntimeError as error:
        st.error(str(error))
        st.stop()


def priority_label(priority: str) -> str:
    info = load_rules()["priorities"][priority]
    return f"{PRIORITY_ICONS[priority]} {info['label']}"


def render_result(result: TriageResult) -> None:
    rules = load_rules()
    ex = result.extraction
    priority = rules["priorities"][result.priority.value]

    col1, col2, col3 = st.columns(3)
    col1.markdown(f"**Приоритет**  \n{priority_label(result.priority.value)}  \n"
                  f"<small>реакция: {priority['response_time']}</small>", unsafe_allow_html=True)
    col2.markdown(f"**Ответственный**  \n{load_departments()[result.department.value]['name']}")
    equipment = "  \n".join(
        f"{e.code} — {e.name}" if e.in_catalog else f"{e.code} — ⚠️ нет в справочнике" for e in result.equipment
    ) or "не определено"
    col3.markdown(f"**Оборудование**  \n{equipment}")

    if result.summary:
        st.info(result.summary)
    if result.needs_review:
        st.warning("Требуется проверка диспетчером: " + "; ".join(result.review_reasons))

    if result.recommended_actions:
        st.markdown("**Рекомендуемые действия**")
        st.markdown("\n".join(f"{i}. {a}" for i, a in enumerate(result.recommended_actions, start=1)))

    with st.expander("Что извлечено из текста"):
        rows = {
            "Тип обращения": rules["request_types"][ex.request_type],
            "Место": ex.location or "—",
            "Симптомы": ", ".join(ex.symptoms) or "—",
            "Суть": ex.fault_summary or "—",
            "Характер неисправности": rules["fault_categories"][ex.fault_category] if ex.fault_category else "—",
            "Состояние": rules["equipment_states"][ex.equipment_state],
            "Влияние на производство": rules["production_impacts"][ex.production_impact],
            "Угроза безопасности": ("да: " + ", ".join(ex.safety_signals)) if ex.safety_risk else "нет",
            "Повторное обращение": "да" if ex.repeated_request else "нет",
            "После ТО": "да" if ex.after_maintenance else "нет",
        }
        st.table({"Поле": list(rows), "Значение": list(rows.values())})

    with st.expander("Почему так решено"):
        st.markdown("**Приоритет**")
        st.markdown("\n".join(f"- {r}" for r in result.priority.reasons))
        st.markdown("**Служба**")
        st.markdown("\n".join(f"- {r}" for r in result.department.reasons))

    with st.expander("JSON"):
        data = result.model_dump(mode="json")
        st.json(data)
        st.download_button("Скачать JSON", json.dumps(data, ensure_ascii=False, indent=2),
                           file_name="request.json", mime="application/json")
