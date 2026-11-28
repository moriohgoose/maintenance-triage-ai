"""Прогон эталонного набора из командной строки.

Примеры:
    python -m eval.run_eval                                  # модель по умолчанию
    python -m eval.run_eval --model yandexgpt-lite/latest    # другая модель
    python -m eval.run_eval --ids 8 11 19                    # только указанные заявки

Результаты сохраняются в eval/results/ (JSON) — их можно сравнивать между
моделями и версиями промпта.
"""

import argparse
import json
from datetime import datetime

from core.catalog import EVAL_DIR, load_golden_set
from core.config import get_settings
from core.evaluation import FIELDS, run_evaluation, summarize
from core.extractor import Extractor
from core.llm_client import LLMClient


def _fmt(value) -> str:
    if isinstance(value, list):
        return "/".join(str(v) for v in value) or "—"
    return "—" if value is None else str(value)


def main():
    parser = argparse.ArgumentParser(description="Оценка качества на эталонном наборе")
    parser.add_argument("--model", help="Модель, например yandexgpt-5.1/latest")
    parser.add_argument("--ids", type=int, nargs="*", help="Номера заявок (по умолчанию — все)")
    args = parser.parse_args()

    settings = get_settings(args.model)
    extractor = Extractor(LLMClient(settings))
    cases = load_golden_set()
    if args.ids:
        cases = [c for c in cases if c["id"] in args.ids]

    print(f"Модель: {settings.model}, заявок: {len(cases)}\n")
    results = run_evaluation(extractor, cases)

    # --- Ошибки по заявкам ---
    for r in results:
        if r.error:
            print(f"❌ #{r.case['id']}: сбой запроса — {r.error}")
        elif r.errors:
            details = "; ".join(
                f"{FIELDS[f]}: {_fmt(r.actual[f])} (ожидалось {_fmt(r.case['expected'][f])})" for f in r.errors
            )
            print(f"⚠️  #{r.case['id']}: {details}")
        else:
            print(f"✅ #{r.case['id']}")

    # --- Сводка ---
    summary = summarize(results)
    print("\nТочность по полям:")
    for key, item in summary.items():
        if isinstance(item, dict) and item["accuracy"] is not None:
            print(f"  {item['label']:<42} {item['correct']:>2}/{item['total']:<2}  {item['accuracy']:.0%}")
    print(f"\nСреднее время обработки заявки: {summary['avg_latency']:.1f} с")

    # --- Сохранение ---
    out_dir = EVAL_DIR / "results"
    out_dir.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_file = out_dir / f"{settings.model.replace('/', '_')}_{stamp}.json"
    payload = {
        "model": settings.model,
        "timestamp": stamp,
        "summary": summary,
        "cases": [
            {
                "id": r.case["id"],
                "error": r.error,
                "checks": r.checks,
                "actual": r.actual,
                "expected": r.case["expected"],
                "result": r.result.model_dump(mode="json") if r.result else None,
            }
            for r in results
        ],
    }
    out_file.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Подробности сохранены в {out_file.relative_to(EVAL_DIR.parent)}")


if __name__ == "__main__":
    main()
