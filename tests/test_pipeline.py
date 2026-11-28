"""Тесты диалога уточнений и рекомендаций с подставной моделью."""

from core.pipeline import Conversation, TriagePipeline
from core.recommender import Recommendation
from core.schema import Extraction


class ScriptedClient:
    """Подставная модель: извлечение зависит от текста, рекомендация задана заранее."""

    def __init__(self, extract_fn, recommendation=None):
        self.extract_fn = extract_fn
        self.recommendation = recommendation or Recommendation(selected=[], summary="")

    def complete_json(self, system, user, schema):
        if schema is Extraction:
            return self.extract_fn(user)
        return self.recommendation


def pump_station_extraction(text: str) -> Extraction:
    return Extraction(
        request_type="malfunction", location="насосная станция",
        symptoms=["падение давления"], fault_category="hydraulic", equipment_state="degraded",
    )


def test_answer_resolves_clarification():
    pipeline = TriagePipeline(ScriptedClient(pump_station_extraction))
    conversation = Conversation("На насосной станции периодически падает давление.")

    first = pipeline.process(conversation)
    assert first.needs_clarification
    assert "Н-201" in first.clarification_questions[0]

    conversation.answers.append("Насос Н-202")
    second = pipeline.process(conversation)
    assert not second.needs_clarification
    assert [e.code for e in second.equipment] == ["Н-202"]


def test_clarification_stops_after_max_rounds():
    vague = lambda text: Extraction(request_type="malfunction", fault_category="unknown")
    pipeline = TriagePipeline(ScriptedClient(vague))
    conversation = Conversation("Сломалось", answers=["не знаю", "не знаю"])

    result = pipeline.process(conversation)
    assert not result.needs_clarification
    assert result.needs_review
    assert any(a.startswith("Уточнить на месте") for a in result.recommended_actions)


def test_skip_clarification():
    vague = lambda text: Extraction(request_type="malfunction", fault_category="unknown")
    result = TriagePipeline(ScriptedClient(vague)).process(Conversation("Сломалось"), skip_clarification=True)
    assert not result.needs_clarification
    assert "Заявитель не дал уточнений" in result.review_reasons


def test_recommender_keeps_only_valid_choices():
    extraction = lambda text: Extraction(
        request_type="malfunction", symptoms=["вибрация"], fault_category="mechanical", equipment_state="degraded",
    )
    rec = Recommendation(selected=[2, 99, 2, 1], summary="Проверить подшипники")
    result = TriagePipeline(ScriptedClient(extraction, rec)).process(Conversation("Насос Н-204 вибрирует"))

    chosen = result.recommended_actions[len(result.mandatory_actions):]
    assert chosen == [result.action_candidates[1], result.action_candidates[0]]  # 99 и повтор отброшены
    assert result.summary == "Проверить подшипники"
    assert "mandatory_actions" not in result.model_dump()  # служебные поля не попадают в JSON
