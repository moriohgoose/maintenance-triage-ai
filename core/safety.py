"""Вторая линия защиты: признаки угрозы безопасности по ключевым словам (data/rules.yaml).

Безопасность нельзя доверять только модели: на отложенном наборе YandexGPT 5.1 не признала
угрозой «течёт масло из гидроцилиндра», и приоритет получился средним вместо критического.
"""

import re
from functools import cache

from core.catalog import load_rules

NEGATION_BEFORE = re.compile(r"\b(без|нет|не)\s+$", re.IGNORECASE)
NEGATION_AFTER = re.compile(r"^[\s,]*(\w+\s+)?(нет|не\s+было|отсутству)", re.IGNORECASE)


@cache
def _patterns() -> list[re.Pattern]:
    return [re.compile(item["pattern"], re.IGNORECASE) for item in load_rules()["safety_keywords"]]


def find_safety_signals(text: str) -> list[str]:
    """Фразы из текста, указывающие на угрозу безопасности (без отрицаний)."""
    signals = []
    for pattern in _patterns():
        for match in pattern.finditer(text):
            before = text[max(0, match.start() - 15):match.start()]
            after = text[match.end():match.end() + 15]
            if NEGATION_BEFORE.search(before) or NEGATION_AFTER.search(after):
                continue
            if match.group(0) not in signals:
                signals.append(match.group(0))
    return signals
