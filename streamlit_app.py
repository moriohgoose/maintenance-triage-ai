"""Точка входа: streamlit run streamlit_app.py"""

import streamlit as st

st.set_page_config(page_title="Заявки на ремонт", page_icon="🛠️", layout="wide")

navigation = st.navigation([
    st.Page("app/triage_page.py", title="Обработка заявки", icon="🛠️", default=True),
    st.Page("app/eval_page.py", title="Оценка качества", icon="📊"),
])
navigation.run()
