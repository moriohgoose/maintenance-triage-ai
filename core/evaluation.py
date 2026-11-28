"""Оценка качества: прогон эталонного набора и сравнение с разметкой.

Используется и из командной строки (eval/run_eval.py), и из интерфейса
(страница «Оценка качества»).
"""

import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from core.catalog import load_golden_set, load_rules
from core.extractor import Extractor
from core.rules import decide
from core.schema import TriageResult

# Поля, которые сравниваем с эталоном, и их названия для отчёта.
FIELDS = {
    "request_type": "Тип обращения",
    "equipment_ids": "Оборудование",
    "equipment_state": "Состояние",
    "fault_category": "Категория неисправности",
    "safety_risk": "Угроза безопасности",
    "priority": "Приоритет",
    "department": "Служба",
    "needs_clarification": "Нужно уточнение",
}


def actual_values(result: TriageResult) -> dict:
    """Достаёт из результата программы значения полей, которые сравниваем."""
    ex = result.extraction
    return {
        "request_type": ex.request_type.value,
        "equipment_ids": sorted(e.code for e in result.equipment),
        "equipment_state": ex.equipment_state.value,
        "fault_category": ex.fault_category.value if ex.fault_category else None,
        "safety_risk": ex.safety_risk,
        "priority": result.priority.value,
        "department": result.department.value,
        "needs_clarification": result.needs_clarification,
    }


def is_match(field_name: str, actual, expected) -> bool | None:
    """True/False — совпало ли значение; None — поле в этой заявке не проверяется."""
    if field_name == "equipment_ids":
        return actual == sorted(expected)
    if expected is None:
        return None
    allowed = expected if isinstance(expected, list) else [expected]
    return actual in allowed


def priority_distance(actual: str, expected) -> int | None:
    """На сколько ступеней ошиблись в приоритете (0 — точно)."""
    if expected is None:
        return None
    order = load_rules()["priority_order"]
    allowed = expected if isinstance(expected, list) else [expected]
    return min(abs(order.index(actual) - order.index(e)) for e in allowed)


@dataclass
class CaseResult:
    case: dict
    result: TriageResult | None = None
    error: str | None = None
    latency: float = 0.0
    checks: dict = field(default_factory=dict)  # поле -> True/False/None
    actual: dict = field(default_factory=dict)

    @property
    def errors(self) -> list[str]:
        return [name for name, ok in self.checks.items() if ok is False]


def evaluate_case(extractor: Extractor, case: dict) -> CaseResult:
    started = time.perf_counter()
    try:
        extraction = extractor.extract(case["text"])
        result = decide(case["text"], extraction)
    except Exception as error:  # сбой одной заявки не должен ронять весь прогон
        return CaseResult(case=case, error=str(error), latency=time.perf_counter() - started)

    actual = actual_values(result)
    checks = {name: is_match(name, actual[name], case["expected"][name]) for name in FIELDS}
    return CaseResult(case=case, result=result, latency=time.perf_counter() - started,
                      checks=checks, actual=actual)


def run_evaluation(extractor: Extractor, cases: list[dict] | None = None, workers: int = 4,
                   on_progress=None) -> list[CaseResult]:
    """Прогоняет заявки параллельно (несколько запросов к модели одновременно)."""
    cases = cases if cases is not None else load_golden_set()
    results = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for case_result in pool.map(lambda c: evaluate_case(extractor, c), cases):
            results.append(case_result)
            if on_progress:
                on_progress(len(results), len(cases))
    return results


def summarize(results: list[CaseResult]) -> dict:
    """Сводные метрики: доля верных ответов по каждому полю и общие показатели."""
    summary = {}
    for name, label in FIELDS.items():
        checked = [r.checks[name] for r in results if r.checks.get(name) is not None]
        summary[name] = {
            "label": label,
            "correct": sum(checked),
            "total": len(checked),
            "accuracy": sum(checked) / len(checked) if checked else None,
        }

    distances = [
        d for r in results if r.result
        if (d := priority_distance(r.actual["priority"], r.case["expected"]["priority"])) is not None
    ]
    within_one = sum(d <= 1 for d in distances)
    summary["priority_within_one"] = {
        "label": "Приоритет (ошибка не больше 1 ступени)",
        "correct": within_one,
        "total": len(distances),
        "accuracy": within_one / len(distances) if distances else None,
    }

    ok = [r for r in results if r.result]
    summary["fully_correct"] = {
        "label": "Заявки без единой ошибки",
        "correct": sum(not r.errors for r in ok),
        "total": len(results),
        "accuracy": sum(not r.errors for r in ok) / len(results) if results else None,
    }
    summary["failed_requests"] = len(results) - len(ok)
    summary["avg_latency"] = sum(r.latency for r in results) / len(results) if results else 0
    return summary
