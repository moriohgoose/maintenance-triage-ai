"""Страница оценки качества: прогон эталонного набора и разбор ошибок."""

import streamlit as st

from app.common import check_settings, get_pipeline, model_selector, priority_label
from app.limits import remaining_caption, try_eval_run
from core.catalog import load_eval_set
from core.evaluation import FIELDS, run_evaluation, summarize

st.title("Оценка качества")
st.caption("Заявки обрабатываются заново, результат сравнивается с ручной разметкой. "
           "Основной эталон использовался при настройке промпта, отложенный набор — нет.")

check_settings()
model = model_selector()

SETS = {
    "Основной эталон (21)": lambda: load_eval_set("golden"),
    "Только заявки из задания (15)": lambda: [c for c in load_eval_set("golden") if c["source"] == "case"],
    "Отложенный набор (15)": lambda: load_eval_set("holdout"),
}
cases = SETS[st.radio("Набор", list(SETS), horizontal=True)]()

st.sidebar.caption(remaining_caption())

if st.button(f"Запустить проверку ({len(cases)} заявок)", type="primary"):
    if error := try_eval_run(len(cases)):
        st.error(error)
        st.stop()
    progress = st.progress(0.0, text="Обработка...")
    results = run_evaluation(
        get_pipeline(model).extractor, cases,
        on_progress=lambda done, total: progress.progress(done / total, text=f"Обработано {done} из {total}"),
    )
    progress.empty()
    st.session_state.eval_results = (model, results)

if "eval_results" not in st.session_state:
    st.stop()

run_model, results = st.session_state.eval_results
summary = summarize(results)
st.subheader(f"Результаты: {run_model}")

c1, c2, c3 = st.columns(3)
full = summary["fully_correct"]
c1.metric("Заявки без ошибок", f"{full['correct']} из {full['total']}", f"{full['accuracy']:.0%}", delta_color="off")
c2.metric("Сбои запросов", summary["failed_requests"])
c3.metric("Среднее время", f"{summary['avg_latency']:.1f} с")

rows = [item for key, item in summary.items() if isinstance(item, dict) and key != "fully_correct"]
st.dataframe(
    [{"Поле": r["label"], "Верно": f"{r['correct']} из {r['total']}", "Точность": r["accuracy"]} for r in rows],
    column_config={"Точность": st.column_config.ProgressColumn(format="percent", min_value=0, max_value=1)},
    hide_index=True, use_container_width=True,
)

st.subheader("По заявкам")
marks = {True: "✅", False: "❌", None: "—"}
table = []
for r in results:
    row = {"№": r.case["id"], "Заявка": r.case["text"]}
    if r.error:
        row.update({label: "⚠️" for label in FIELDS.values()})
    else:
        row.update({label: marks[r.checks[name]] for name, label in FIELDS.items()})
    table.append(row)
st.dataframe(table, hide_index=True, use_container_width=True)

failed = [r for r in results if r.error or r.errors]
if failed:
    st.subheader("Разбор ошибок")
for r in failed:
    with st.expander(f"№{r.case['id']}: {r.case['text'][:80]}…"):
        if r.error:
            st.error(r.error)
            continue
        st.table({
            "Поле": [FIELDS[f] for f in r.errors],
            "Программа": [str(r.actual[f]) for f in r.errors],
            "Эталон": [str(r.case["expected"][f]) for f in r.errors],
        })
        st.markdown(f"**Итог программы:** {priority_label(r.result.priority.value)}, {r.result.department.value}")
        st.markdown("\n".join(f"- {x}" for x in r.result.priority.reasons + r.result.department.reasons))
        if r.case.get("notes"):
            st.caption(f"Комментарий к эталону: {r.case['notes']}")
