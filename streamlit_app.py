from uuid import uuid4

import streamlit as st

from agents import MODEL_ENDPOINT, MODEL_NAME, supervisor


st.set_page_config(
    page_title="Sirket Finansal & Faaliyet Raporu Asistani",
    layout="centered",
)

st.title("Sirket Finansal & Faaliyet Raporu Asistani")

with st.form("soru_formu"):
    question = st.text_input("Sorunuzu yazin")
    submitted = st.form_submit_button("Gonder")

if submitted:
    question = question.strip()

    if not question:
        st.warning("Lutfen bir soru yazin.")
    else:
        with st.spinner("Yanitlaniyor..."):
            try:
                result = supervisor.invoke(
                    {"messages": [("user", question)]},
                    config={
                        "configurable": {"thread_id": str(uuid4())},
                        "recursion_limit": 12,
                    },
                )

                called = [
                    call["name"]
                    for message in result["messages"]
                    for call in getattr(message, "tool_calls", [])
                ]
                agents = [
                    name for name in called if name.startswith("ask_")
                ]
                source = ", ".join(dict.fromkeys(agents)) or "supervisor"

                st.markdown(result["messages"][-1].content)
                st.info(f"Yanit kaynagi: {source}")
            except Exception as error:
                message = str(error)

                if "Connection refused" in message or "ConnectError" in message:
                    st.error(
                        "LLM sunucusuna baglanilamadi "
                        f"({MODEL_ENDPOINT}, model: {MODEL_NAME}). Sunucuyu "
                        "baslatip modelin yuklu oldugundan emin olun."
                    )
                    st.caption(f"Teknik detay: {message}")
                else:
                    st.error(f"Hata: {message}")
