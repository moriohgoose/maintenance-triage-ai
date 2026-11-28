"""Признаки угрозы безопасности по ключевым словам."""

import pytest

from core.rules import decide
from core.safety import find_safety_signals
from core.schema import Extraction


@pytest.mark.parametrize("text", [
    "У погрузчика ПГ-08 течёт масло из гидроцилиндра",
    "течь масла из редуктора",
    "подтекает дизельное топливо из бака",
    "В шкафу искрит и пахнет гарью",
    "из-под кожуха идёт дым",
    "чувствуется запах газа",
    "пахнет газом",
    "есть пострадавший",
])
def test_detects_safety_signals(text):
    assert find_safety_signals(text)


@pytest.mark.parametrize("text", [
    "утечка охлаждающей жидкости",
    "уровень масла низкий",
    "горит индикатор аварии",
    "дымосос вибрирует",
    "Дыма нет, искр тоже нет",
    "Без искр, просто шумит",
    "не искрит, но гудит",
])
def test_ignores_non_signals_and_negations(text):
    assert find_safety_signals(text) == []


def test_keywords_override_model_answer():
    # Реальная ошибка YandexGPT 5.1 на отложенном наборе (заявка №102).
    text = "У погрузчика ПГ-08 течёт масло из гидроцилиндра ковша. Работать продолжаем."
    extraction = Extraction(request_type="malfunction", symptoms=["течь масла"], fault_category="hydraulic",
                            equipment_state="degraded", safety_risk=False)
    result = decide(text, extraction)
    assert result.priority.value == "critical"
    assert result.extraction.safety_risk
    assert any("ключевым словам" in r for r in result.priority.reasons)
    assert result.needs_review
