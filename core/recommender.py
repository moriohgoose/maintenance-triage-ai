"""Рекомендации: модель выбирает подходящие проверки из справочника.

Модель возвращает номера пунктов, а не текст. Поэтому она может выбрать
только действие из справочника и не может придумать своё.
"""

from pydantic import BaseModel, Field

from core.catalog import load_rules
from core.llm_client import LLMClient
from core.schema import RequestType, TriageResult

SYSTEM_PROMPT = """\
Ты — опытный мастер службы ремонта горно-обогатительного предприятия.
По карточке заявки выбери из списка типовых проверок те, что относятся к описанным
симптомам, и расставь их в порядке выполнения: сначала самые вероятные причины
и самые простые проверки. Обычно достаточно 2–5 пунктов. Не выбирай проверки,
не связанные с симптомами. Если подходящих нет — верни пустой список.

Также напиши summary: 1–2 предложения для исполнителя — суть проблемы и с чего начать.
Пиши по-русски, без воды, только на основе карточки.
"""


class Recommendation(BaseModel):
    selected: list[int] = Field(description="Номера выбранных проверок из списка, в порядке выполнения")
    summary: str = Field(description="1–2 предложения для исполнителя: суть проблемы и с чего начать")


def _card(result: TriageResult) -> str:
    rules = load_rules()
    ex = result.extraction
    equipment = ", ".join(e.name or e.code for e in result.equipment) or "не указано"
    lines = [
        f"Текст заявки: {result.request_text}",
        f"Оборудование: {equipment}",
        f"Симптомы: {', '.join(ex.symptoms) or 'не указаны'}",
        f"Суть: {ex.fault_summary or '—'}",
        f"Категория: {rules['fault_categories'].get(ex.fault_category, '—') if ex.fault_category else '—'}",
        f"Состояние: {rules['equipment_states'][ex.equipment_state]}",
        f"Приоритет: {rules['priorities'][result.priority.value]['label']}",
    ]
    if ex.after_maintenance:
        lines.append("Проблема появилась после ТО")
    return "\n".join(lines)


class Recommender:
    def __init__(self, client: LLMClient):
        self.client = client

    def recommend(self, result: TriageResult) -> TriageResult:
        if result.extraction.request_type == RequestType.OTHER:
            return result

        candidates = result.action_candidates
        numbered = "\n".join(f"{i}. {action}" for i, action in enumerate(candidates, start=1))
        user = f"{_card(result)}\n\nТиповые проверки:\n{numbered or '(список пуст)'}"
        try:
            rec = self.client.complete_json(SYSTEM_PROMPT, user, Recommendation)
        except Exception:
            return result  # без модели остаётся полный список из справочника

        # Номера вне списка и повторы отбрасываем.
        chosen = [candidates[i - 1] for i in dict.fromkeys(rec.selected) if 1 <= i <= len(candidates)]
        return result.model_copy(update={
            "recommended_actions": result.mandatory_actions + chosen,
            "summary": rec.summary,
        })
