"""Minimal single-screen AI Assistant popup (messages + type/mic/send only).

All AI features (live sample answers, comparisons, insights, troubleshooting,
and push-to-talk voice) live inside ONE clean popup triggered by the floating
`✨` button — with no extra tabs or clutter.
"""

from __future__ import annotations

import uuid
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

from ai.chatbot import ask_assistant
from database.db import clear_chat_history, get_chat_history, get_settings, save_chat_message
from utils.helpers import strip_markdown_for_speech
from utils.voice_engine import (
    audio_bytes_hash,
    synthesize_speech_mp3,
    transcribe_audio_bytes,
)

COMPONENT_DIR = Path(__file__).resolve().parent.parent / "components" / "voice_widget"
# Declared once here and reused by pages/voice_assistant.py
voice_widget = components.declare_component("banana_voice_widget", path=str(COMPONENT_DIR))


def _ask(prompt: str, include_demo: bool, speak: bool = False, lang: str = "en-IN") -> None:
    history = get_chat_history("chat", limit=30)
    save_chat_message("chat", "user", prompt)
    res = ask_assistant(
        prompt,
        include_demo=include_demo,
        history=[{"role": m["role"], "content": m["content"]} for m in history],
    )
    save_chat_message("chat", "assistant", res["answer"], provider_used=res["provider_used"])
    if speak:
        clean = strip_markdown_for_speech(res["answer"])
        st.session_state["voice_last_speak_text"] = clean
        st.session_state["voice_last_speak_id"] = str(uuid.uuid4())
        mp3, _ = synthesize_speech_mp3(clean, lang=lang)
        if mp3:
            st.session_state["mini_ai_last_mp3"] = mp3
            st.session_state["mini_ai_autoplay"] = True


@st.dialog("AI Assistant", width="medium", icon="✨")
def _ai_dialog(include_demo: bool, on_voice_page: bool = False) -> None:
    history = get_chat_history("chat", limit=24)

    box = st.container(height=280, border=False)
    with box:
        if not history:
            with st.chat_message("assistant", avatar="🌿"):
                st.write("Hi! Type or tap 🎙️ to ask anything about your 4 samples.")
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
                _ask(user_q.strip(), include_demo=include_demo, speak=False)
            st.rerun(scope="fragment")

    # Built-in native mic recorder (works across Chrome/Edge/Firefox/Safari/mobile)
    if not on_voice_page:
        with st.expander("🎙️ Speak (Built-in Mic)", expanded=False):
            mic_lang = st.radio(
                "Language",
                ["en-IN", "te-IN"],
                format_func=lambda k: "English" if k == "en-IN" else "తెలుగు",
                horizontal=True,
                key="mini_ai_lang",
            )
            rec = st.audio_input("Tap mic, speak, then stop", key="mini_ai_native_mic")
            if rec is not None:
                raw = rec.getvalue()
                h = audio_bytes_hash(raw)
                if h != st.session_state.get("mini_ai_last_hash"):
                    st.session_state["mini_ai_last_hash"] = h
                    with st.spinner("Transcribing…"):
                        transcript, err = transcribe_audio_bytes(raw, lang=mic_lang)
                    if err:
                        st.error(err)
                    elif transcript:
                        _ask(transcript, include_demo=include_demo, speak=True, lang=mic_lang)
                        st.rerun(scope="fragment")
            if st.session_state.get("mini_ai_last_mp3"):
                st.audio(
                    st.session_state["mini_ai_last_mp3"],
                    format="audio/mp3",
                    autoplay=bool(st.session_state.pop("mini_ai_autoplay", False)),
                )

    if history and st.button("↺ Clear chat", key="mini_ai_clear"):
        clear_chat_history("chat")
        st.session_state.pop("mini_ai_last_mp3", None)
        st.rerun(scope="fragment")


def render_floating_assistant(include_demo: bool, active_page: str) -> None:
    """Render ONE single floating circular AI Assistant popup symbol."""
    on_voice_page = "Voice Assistant" in active_page
    with st.container(key="bb_fab_dock"):
        if st.button("✨", key="bb_fab_ai_hub_btn", help="Open AI Assistant"):
            _ai_dialog(include_demo=include_demo, on_voice_page=on_voice_page)
