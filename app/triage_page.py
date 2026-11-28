"""Страница обработки заявки: чат с уточняющими вопросами."""

import streamlit as st

from app.common import check_settings, get_pipeline, model_selector, render_result
from app.limits import remaining_caption, try_request
from core.catalog import load_golden_set, load_rules
from core.pipeline import Conversation

st.title("Заявка на ремонт оборудования")
st.caption("Опишите неисправность своими словами — ассистент определит оборудование, "
           "приоритет и ответственную службу, а при нехватке данных задаст вопросы.")

check_settings()
model = model_selector()
state = st.session_state
state.setdefault("messages", [])        # история чата: {"role", "text"} или {"role", "result"}
state.setdefault("conversation", None)  # текущая заявка
state.setdefault("awaiting_answer", False)


def reset():
    state.messages = []
    state.conversation = None
    state.awaiting_answer = False


def run(skip_clarification: bool = False):
    if error := try_request():
        state.messages.append({"role": "assistant", "text": f"⚠️ {error}"})
        return
    with st.spinner("Обрабатываю заявку..."):
        try:
            result = get_pipeline(model).process(state.conversation, skip_clarification)
        except Exception as error:
            state.messages.append({"role": "assistant", "text": f"⚠️ Ошибка обработки: {error}"})
            return
    if result.needs_clarification:
        questions = "\n".join(f"- {q}" for q in result.clarification_questions)
        state.messages.append({"role": "assistant", "text": f"Чтобы обработать заявку, уточните:\n{questions}"})
        state.awaiting_answer = True
    else:
        state.messages.append({"role": "assistant", "result": result})
        state.awaiting_answer = False


def submit(text: str):
    if state.awaiting_answer:
        state.conversation.answers.append(text)
    else:
        reset()
        state.conversation = Conversation(text)
    state.messages.append({"role": "user", "text": text})
    run()


# --- Боковая панель ---
with st.sidebar:
    examples = {f"№{c['id']}: {c['text'][:60]}…": c["text"] for c in load_golden_set()}
    example = st.selectbox("Пример заявки", list(examples), index=None, placeholder="Выберите пример")
    if st.button("Отправить пример", disabled=example is None, use_container_width=True):
        state.awaiting_answer = False
        submit(examples[example])
    if st.button("Новая заявка", use_container_width=True):
        reset()
    st.caption(remaining_caption())

# --- Чат ---
for message in state.messages:
    with st.chat_message(message["role"]):
        if "result" in message:
            render_result(message["result"])
        else:
            st.markdown(message["text"])

if state.awaiting_answer:
    rounds_left = load_rules()["clarification"]["max_rounds"] - len(state.conversation.answers)
    st.caption(f"Осталось уточнений: {rounds_left}")
    if st.button("Обработать без уточнений"):
        state.messages.append({"role": "user", "text": "_(без уточнений)_"})
        run(skip_clarification=True)
        st.rerun()

placeholder = "Ответьте на вопросы" if state.awaiting_answer else "Опишите неисправность"
if text := st.chat_input(placeholder):
    submit(text)
    st.rerun()
