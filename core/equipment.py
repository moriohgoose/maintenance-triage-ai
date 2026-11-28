"""Поиск кодов оборудования в тексте заявки и сопоставление со справочником.

Варианты записи ("КМ-07", "км7", "КМ 07", "KM-07" латиницей) приводятся к одному виду.
"""

import re

from core.catalog import equipment_by_id
from core.schema import EquipmentRef

# Латинские буквы, похожие на русские (набор на английской раскладке).
LATIN_TO_CYRILLIC = str.maketrans("ABCEHKMOPTXY", "АВСЕНКМОРТХУ")

# 1–3 буквы, необязательный пробел или дефис, 1–3 цифры; не внутри слова или числа.
CODE_PATTERN = re.compile(
    r"(?<![А-ЯЁA-Z])([А-ЯЁA-Z]{1,3})(\s?-\s?|\s)?(\d{1,3})(?!\d)",
    re.IGNORECASE,
)


def _split_code(prefix: str, number: str) -> tuple[str, int]:
    """("км", "7") -> ("КМ", 7)."""
    return prefix.upper().translate(LATIN_TO_CYRILLIC), int(number)


def _catalog_index() -> dict[tuple[str, int], str]:
    """("КМ", 7) -> "КМ-07"."""
    index = {}
    for code in equipment_by_id():
        prefix, number = code.split("-")
        index[_split_code(prefix, number)] = code
    return index


def _known_prefixes() -> set[str]:
    return {prefix for prefix, _ in _catalog_index()}


def find_codes(text: str) -> list[str]:
    """Коды оборудования из текста в нормализованном виде, без повторов.

    Коды не из справочника тоже возвращаются ("Н-999"), но только если префикс
    известен или код записан заглавными через дефис — иначе «до 30 минут» стало бы кодом.
    """
    index = _catalog_index()
    known_prefixes = _known_prefixes()
    found: list[str] = []

    for match in CODE_PATTERN.finditer(text):
        raw_prefix, separator, number = match.groups()
        key = _split_code(raw_prefix, number)

        if key in index:
            code = index[key]
        elif key[0] in known_prefixes or (raw_prefix.isupper() and separator and "-" in separator):
            code = f"{key[0]}-{number}"
        else:
            continue

        if code not in found:
            found.append(code)
    return found


def resolve_equipment(text: str, mentions: list[str] | None = None) -> list[EquipmentRef]:
    """Оборудование из текста заявки и из упоминаний, найденных моделью.

    Защита от галлюцинаций: упоминание от модели принимается, только если оно есть
    в тексте. Иначе модели подставляют коды из справочника (Н-201, Н-202, Н-203
    в ответ на «на насосной станции падает давление»), и уточняющий вопрос не задаётся.
    """
    codes = find_codes(text)
    normalized_text = " ".join(text.lower().split())
    for mention in mentions or []:
        if " ".join(mention.lower().split()) not in normalized_text:
            continue
        for code in find_codes(mention):
            if code not in codes:
                codes.append(code)

    catalog = equipment_by_id()
    result = []
    for code in codes:
        item = catalog.get(code)
        if item:
            result.append(EquipmentRef(code=code, in_catalog=True, name=item["name"],
                                       site=item["site"], criticality=item["criticality"]))
        else:
            result.append(EquipmentRef(code=code, in_catalog=False))
    return result


def _site_tokens(text: str) -> set[str]:
    """Основы слов названия места: первые 4 буквы (грубая замена лемматизации) и номера."""
    tokens = set()
    for word in re.findall(r"[а-яёa-z]+|\d+", text.lower()):
        if word.isdigit():
            tokens.add(word)
        elif len(word) >= 3:
            tokens.add(word[:4])
    return tokens


def find_by_location(location: str | None) -> list[dict]:
    """Оборудование, установленное в указанном месте («насосная станция» -> Н-201, Н-202, Н-203)."""
    if not location:
        return []
    wanted = _site_tokens(location)
    if not wanted:
        return []
    return [item for item in equipment_by_id().values() if wanted <= _site_tokens(item["site"])]
