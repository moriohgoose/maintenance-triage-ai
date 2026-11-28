"""Тесты модулей, работающих с языковой моделью, — без обращения к модели.

Вместо настоящего клиента используем «подставной» (FakeClient), который
возвращает заранее заданный ответ. Так проверяем свой код, а не модель:
тесты бесплатные, быстрые и работают без ключа и интернета.
"""

from core.evaluation import evaluate_case, is_match, priority_distance
from core.extractor import Extractor, build_system_prompt
from core.llm_client import strict_json_schema
from core.schema import Extraction


class FakeClient:
    def __init__(self, extraction: Extraction):
        self.extraction = extraction
        self.calls = []

    def complete_json(self, system, user, schema):
        self.calls.append((system, user))
        return self.extraction


def test_strict_schema_makes_all_fields_required():
    schema = strict_json_schema(Extraction.model_json_schema())
    assert set(schema["required"]) == set(schema["properties"])
    assert schema["additionalProperties"] is False
    assert "default" not in str(schema)


def test_system_prompt_contains_reference_data():
    prompt = build_system_prompt()
    assert "Н-204" in prompt                 # справочник оборудования
    assert "instrumentation" in prompt       # категории из rules.yaml
    assert "{" not in prompt                 # все подстановки выполнены


def test_extractor_passes_request_text_to_model():
    client = FakeClient(Extraction(request_type="malfunction"))
    Extractor(client).extract("Насос Н-204 шумит")
    assert "Насос Н-204 шумит" in client.calls[0][1]


def test_evaluate_case_compares_with_expected():
    case = {
        "id": 1,
        "text": "На участке №3 насос Н-204 сильно вибрирует и шумит. Пока работает.",
        "expected": {
            "request_type": "malfunction", "equipment_ids": ["Н-204"], "equipment_state": "degraded",
            "fault_category": "mechanical", "safety_risk": False, "priority": "high",
            "department": "mechanical_service", "needs_clarification": False,
        },
    }
    good = Extraction(request_type="malfunction", symptoms=["вибрация"], fault_category="mechanical",
                      equipment_state="degraded")
    assert evaluate_case(Extractor(FakeClient(good)), case).errors == []

    bad = Extraction(**{**good.model_dump(), "fault_category": "electrical"})
    assert set(evaluate_case(Extractor(FakeClient(bad)), case).errors) == {"fault_category", "department"}


def test_is_match_rules():
    assert is_match("priority", "high", ["high", "medium"])
    assert not is_match("priority", "low", "high")
    assert is_match("safety_risk", True, None) is None      # null — не проверяем
    assert is_match("equipment_ids", ["ДР-06", "КЛ-03"], ["КЛ-03", "ДР-06"])


def test_priority_distance():
    assert priority_distance("high", "high") == 0
    assert priority_distance("critical", "medium") == 2
