"""Прогон эталонного набора из командной строки; подробности сохраняются в eval/results/.

    python -m eval.run_eval [--set holdout] [--model yandexgpt-lite/latest] [--ids 8 11 19]
"""

import argparse
import json
from datetime import datetime

from core.catalog import EVAL_DIR, EVAL_SETS, load_eval_set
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
    parser.add_argument("--set", default="golden", choices=list(EVAL_SETS), help="Набор заявок")
    parser.add_argument("--model", help="Модель, например yandexgpt-5.1/latest")
    parser.add_argument("--ids", type=int, nargs="*", help="Номера заявок (по умолчанию — все)")
    args = parser.parse_args()

    settings = get_settings(args.model)
    extractor = Extractor(LLMClient(settings))
    cases = load_eval_set(args.set)
    if args.ids:
        cases = [c for c in cases if c["id"] in args.ids]

    print(f"Модель: {settings.model}, набор: {args.set}, заявок: {len(cases)}\n")
    results = run_evaluation(extractor, cases)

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

    summary = summarize(results)
    print("\nТочность по полям:")
    for key, item in summary.items():
        if isinstance(item, dict) and item["accuracy"] is not None:
            print(f"  {item['label']:<42} {item['correct']:>2}/{item['total']:<2}  {item['accuracy']:.0%}")
    print(f"\nСреднее время обработки заявки: {summary['avg_latency']:.1f} с")

    out_dir = EVAL_DIR / "results"
    out_dir.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_file = out_dir / f"{args.set}_{settings.model.replace('/', '_')}_{stamp}.json"
    payload = {
        "model": settings.model,
        "set": args.set,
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
