"""Полный цикл обработки заявки, включая диалог уточнений.

Ответы сотрудника дописываются к исходному тексту, и заявка обрабатывается
заново целиком. Так модель видит всю картину, а правила пересчитывают
приоритет и службу с учётом новых данных.
"""

from dataclasses import dataclass, field

from core.catalog import load_rules
from core.extractor import Extractor
from core.llm_client import LLMClient
from core.recommender import Recommender
from core.rules import close_clarification, decide
from core.schema import TriageResult


@dataclass
class Conversation:
    original_text: str
    answers: list[str] = field(default_factory=list)

    def full_text(self) -> str:
        parts = [self.original_text]
        parts += [f"Уточнение: {answer}" for answer in self.answers]
        return "\n".join(parts)


class TriagePipeline:
    def __init__(self, client: LLMClient | None = None):
        client = client or LLMClient()
        self.extractor = Extractor(client)
        self.recommender = Recommender(client)

    def process(self, conversation: Conversation, skip_clarification: bool = False) -> TriageResult:
        text = conversation.full_text()
        result = decide(text, self.extractor.extract(text))

        max_rounds = load_rules()["clarification"]["max_rounds"]
        if result.needs_clarification:
            if skip_clarification:
                result = close_clarification(result, "Заявитель не дал уточнений")
            elif len(conversation.answers) >= max_rounds:
                result = close_clarification(result, f"Данных не хватает после {max_rounds} уточнений")

        if not result.needs_clarification:
            result = self.recommender.recommend(result)
        return result
