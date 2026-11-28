"""Загрузка справочников (data/) и эталонных наборов (eval/)."""

from functools import cache
from pathlib import Path

import yaml

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
EVAL_DIR = PROJECT_ROOT / "eval"


def _load_yaml(path: Path) -> dict:
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f)


@cache
def load_equipment() -> dict:
    return _load_yaml(DATA_DIR / "equipment.yaml")


@cache
def load_departments() -> dict:
    return _load_yaml(DATA_DIR / "departments.yaml")["departments"]


@cache
def load_rules() -> dict:
    return _load_yaml(DATA_DIR / "rules.yaml")


@cache
def load_actions() -> dict:
    return _load_yaml(DATA_DIR / "actions.yaml")


EVAL_SETS = {
    "golden": "golden_set.yaml",    # основной эталон, на нём настраивался промпт
    "holdout": "holdout_set.yaml",  # отложенный набор, при настройке не использовался
}


def load_eval_set(name: str) -> list[dict]:
    return _load_yaml(EVAL_DIR / EVAL_SETS[name])["cases"]


def load_golden_set() -> list[dict]:
    return load_eval_set("golden")


def equipment_by_id() -> dict[str, dict]:
    """Код -> карточка оборудования."""
    return {item["id"]: item for item in load_equipment()["equipment"]}
