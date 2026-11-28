"""Движок правил: факты из заявки (Extraction) -> решения с объяснениями (TriageResult).

Без обращений к модели: результат детерминирован, логика задаётся в data/rules.yaml.
"""

from core.catalog import equipment_by_id, load_actions, load_departments, load_equipment, load_rules
from core.equipment import find_by_location, resolve_equipment
from core.safety import find_safety_signals
from core.schema import Decision, EquipmentRef, Extraction, RequestType, TriageResult


def _order() -> list[str]:
    return load_rules()["priority_order"]


def _rank(priority: str) -> int:
    return _order().index(priority)


def _label(priority: str) -> str:
    return load_rules()["priorities"][priority]["label"]


def build_facts(extraction: Extraction, equipment: list[EquipmentRef]) -> dict:
    """Признаки, на которые ссылаются правила: из ответа модели и из справочника."""
    facts = extraction.model_dump()

    known = [e for e in equipment if e.in_catalog]
    facts["equipment_known"] = bool(known)

    catalog = equipment_by_id()
    facts["equipment_department"] = catalog[known[0].code]["department"] if known else None

    # Самая высокая критичность; неизвестное оборудование считаем критичным.
    unknown_criticality = load_rules()["unknown_equipment_criticality"]
    levels = [e.criticality for e in known]
    if not known or len(known) < len(equipment):
        levels.append(unknown_criticality)
    facts["criticality"] = min(levels)  # "A" < "B" < "C"
    facts["criticality_is_assumed"] = not known or len(known) < len(equipment)
    return facts


def matches(when: dict, facts: dict) -> bool:
    """Все поля из when совпадают с фактами; список в условии означает «любое из»."""
    for field, expected in when.items():
        allowed = expected if isinstance(expected, list) else [expected]
        if facts.get(field) not in allowed:
            return False
    return True


def compute_priority(facts: dict) -> Decision:
    rules = load_rules()
    state_labels = rules["equipment_states"]
    state = facts["equipment_state"]
    criticality = facts["criticality"]

    # Базовый приоритет по матрице «состояние × критичность», затем корректирующие правила.
    priority = rules["base_priority"][state][criticality]
    criticality_note = " (предположена, т.к. оборудование не определено)" if facts["criticality_is_assumed"] else ""
    reasons = [
        f"Базовый приоритет «{_label(priority)}»: состояние «{state_labels[state]}», "
        f"критичность оборудования {criticality}{criticality_note}"
    ]

    for rule in rules["priority_rules"]:
        if not matches(rule["when"], facts):
            continue
        before = priority

        if "set_priority" in rule:
            priority = rule["set_priority"]
        if "min_priority" in rule and _rank(priority) < _rank(rule["min_priority"]):
            priority = rule["min_priority"]
        if "raise_by" in rule:
            raised = min(_rank(priority) + rule["raise_by"], len(_order()) - 1)
            cap = _rank(rule.get("max_priority", "critical"))
            priority = _order()[max(_rank(priority), min(raised, cap))]

        if priority != before:
            reasons.append(f"{rule['description']} → «{_label(priority)}» (правило {rule['id']})")

    return Decision(value=priority, reasons=reasons)


def route(facts: dict) -> Decision:
    """Служба по первому подходящему правилу маршрутизации."""
    rules = load_rules()
    names = load_departments()

    for rule in rules["routing_rules"]:
        if matches(rule["when"], facts):
            department = rule["department"]
            if department == "equipment_default":
                department = facts["equipment_department"]
            return Decision(
                value=department,
                reasons=[f"{rule['description']} → {names[department]['name']} (правило {rule['id']})"],
            )

    fallback = rules["routing_fallback"]
    return Decision(
        value=fallback,
        reasons=[f"Ни одно правило не подошло, нужен ручной разбор → {names[fallback]['name']}"],
    )


def find_missing_info(extraction: Extraction, equipment: list[EquipmentRef]) -> list[str]:
    """Вопросы к заявителю о недостающих данных."""
    templates = load_rules()["clarification"]["questions"]
    questions = []

    if extraction.request_type == RequestType.OTHER:
        return []

    if not equipment:
        candidates = find_by_location(extraction.location)
        if len(candidates) >= 2:
            questions.append(
                templates["equipment_ambiguous"].format(
                    site=extraction.location,
                    candidates=", ".join(c["name"] for c in candidates),
                )
            )
        else:
            questions.append(templates["equipment_missing"])
    for e in equipment:
        if not e.in_catalog:
            questions.append(templates["equipment_not_in_catalog"].format(code=e.code))

    # Симптомы и состояние нужны только для неисправностей.
    if extraction.request_type == RequestType.MALFUNCTION:
        if not extraction.symptoms:
            questions.append(templates["symptoms_missing"])
        if extraction.equipment_state == "unknown":
            questions.append(templates["state_unknown"])

    return questions


def collect_actions(extraction: Extraction, equipment: list[EquipmentRef], priority: str) -> tuple[list[str], list[str]]:
    """Обязательные действия (по приоритету и признакам) и кандидаты для выбора моделью."""
    actions_ref = load_actions()
    mandatory = list(actions_ref["by_priority"][priority])

    flags = {
        "safety_risk": extraction.safety_risk,
        "line_stopped": extraction.production_impact == "line_stopped",
        "after_maintenance": extraction.after_maintenance,
        "repeated_request": extraction.repeated_request,
        "equipment_stopped_by_operator": extraction.stopped_by_operator,
    }
    for flag, is_set in flags.items():
        if is_set:
            mandatory += actions_ref["by_flag"][flag]

    candidates = list(actions_ref["by_request_type"].get(extraction.request_type, []))
    if extraction.fault_category:
        candidates += actions_ref["by_fault_category"].get(extraction.fault_category, [])

    if extraction.request_type == RequestType.MALFUNCTION:
        types = load_equipment()["equipment_types"]
        catalog = equipment_by_id()
        for e in equipment:
            if e.in_catalog:
                eq_type = catalog[e.code]["type"]
                candidates += [f"{e.code}: {check}" for check in types[eq_type]["typical_checks"]]

    return list(dict.fromkeys(mandatory)), list(dict.fromkeys(candidates))


def close_clarification(result: TriageResult, reason: str) -> TriageResult:
    """Завершает заявку без ответов: вопросы уходят исполнителю как «уточнить на месте»."""
    if not result.needs_clarification:
        return result
    onsite = [f"Уточнить на месте: {q}" for q in result.clarification_questions]
    mandatory = result.mandatory_actions + onsite
    return result.model_copy(update={
        "needs_clarification": False,
        "clarification_questions": [],
        "mandatory_actions": mandatory,
        "recommended_actions": mandatory + result.action_candidates,
        "needs_review": True,
        "review_reasons": result.review_reasons + [reason],
    })


def decide(request_text: str, extraction: Extraction) -> TriageResult:
    """Факты из заявки -> итоговая карточка заявки."""
    # Признаки угрозы по ключевым словам дополняют ответ модели (вторая линия защиты).
    keyword_signals = find_safety_signals(request_text)
    safety_overridden = bool(keyword_signals) and not extraction.safety_risk
    if safety_overridden:
        extraction = extraction.model_copy(update={
            "safety_risk": True,
            "safety_signals": list(dict.fromkeys(extraction.safety_signals + keyword_signals)),
        })

    equipment = resolve_equipment(request_text, extraction.equipment_mentions)
    facts = build_facts(extraction, equipment)

    priority = compute_priority(facts)
    if safety_overridden:
        priority.reasons.append(
            f"Угроза безопасности определена по ключевым словам ({', '.join(keyword_signals)}), "
            "модель её не отметила"
        )
    department = route(facts)
    questions = find_missing_info(extraction, equipment)
    mandatory, candidates = collect_actions(extraction, equipment, priority.value)

    # Критические заявки не задерживаем вопросами.
    clarification_rules = load_rules()["clarification"]
    if questions and priority.value in clarification_rules["skip_for_priorities"]:
        mandatory += [f"Уточнить на месте: {q}" for q in questions]
        questions = []

    review_reasons = []
    if safety_overridden:
        review_reasons.append("Угроза безопасности найдена по ключевым словам — проверьте, не ложное ли срабатывание")
    if any(not e.in_catalog for e in equipment):
        review_reasons.append("Оборудование не найдено в справочнике")
    if extraction.request_type == RequestType.MALFUNCTION and extraction.fault_category in (None, "unknown"):
        review_reasons.append("Не удалось определить характер неисправности")
    if department.value == load_rules()["routing_fallback"] and extraction.request_type != RequestType.OTHER:
        review_reasons.append("Служба не определена автоматически — заявка передана диспетчеру")

    return TriageResult(
        request_text=request_text,
        extraction=extraction,
        equipment=equipment,
        priority=priority,
        department=department,
        needs_clarification=bool(questions),
        clarification_questions=questions,
        recommended_actions=mandatory + candidates,
        mandatory_actions=mandatory,
        action_candidates=candidates,
        needs_review=bool(review_reasons),
        review_reasons=review_reasons,
    )
