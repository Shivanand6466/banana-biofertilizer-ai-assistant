"""Minimal single-screen AI Assistant popup (text chat only).

All AI features (live sample answers, comparisons, insights, and
troubleshooting) live inside ONE clean popup triggered by the floating `✨`
button.
"""

from __future__ import annotations

import streamlit as st

from ai.chatbot import ask_assistant
from database.db import clear_chat_history, get_chat_history, save_chat_message


def _ask(prompt: str, include_demo: bool) -> None:
    history = get_chat_history("chat", limit=30)
    save_chat_message("chat", "user", prompt)
    res = ask_assistant(
        prompt,
        include_demo=include_demo,
        history=[{"role": m["role"], "content": m["content"]} for m in history],
    )
    save_chat_message("chat", "assistant", res["answer"], provider_used=res["provider_used"])


@st.dialog("AI Assistant", width="medium", icon="✨")
def _ai_dialog(include_demo: bool) -> None:
    history = get_chat_history("chat", limit=24)

    box = st.container(height=280, border=False)
    with box:
        if not history:
            with st.chat_message("assistant", avatar="🌿"):
                st.write("Hi! Type below to ask anything about your 4 samples.")
        for m in history:
            avatar = "🌿" if m["role"] == "assistant" else "🧑‍🌾"
            with st.chat_message(m["role"], avatar=avatar):
                st.markdown(m["content"])

    # Inline single input bar with send + reset
    with st.form("mini_ai_form", clear_on_submit=True):
        c1, c2 = st.columns([4.5, 1])
        user_q = c1.text_input("Ask", placeholder="Ask anything…", label_visibility="collapsed")
        send = c2.form_submit_button("➤", type="primary", width="stretch")
        if send and user_q.strip():
            with st.spinner("Thinking…"):
                _ask(user_q.strip(), include_demo=include_demo)
            st.rerun(scope="fragment")

    if history and st.button("↺ Clear chat", key="mini_ai_clear"):
        clear_chat_history("chat")
        st.rerun(scope="fragment")


def render_floating_assistant(include_demo: bool, active_page: str = "") -> None:
    """Render ONE single floating circular AI Assistant popup symbol."""
    del active_page  # Kept for signature compatibility with app.py
    with st.container(key="bb_fab_dock"):
        if st.button("✨", key="bb_fab_ai_hub_btn", help="Open AI Assistant"):
            _ai_dialog(include_demo=include_demo)
