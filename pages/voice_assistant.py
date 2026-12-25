"""Alexa/Siri-Style Voice Assistant using browser Web Speech API STT & TTS."""

from __future__ import annotations

import uuid

import streamlit as st

from ai.chatbot import ask_assistant
from database.db import (
    clear_chat_history,
    get_all_samples,
    get_batch_qc_summary,
    get_chat_history,
    get_settings,
    save_chat_message,
    update_setting,
)
from utils.floating_assistant import voice_widget as _voice_widget
from utils.helpers import strip_markdown_for_speech
from utils.voice_engine import (
    audio_bytes_hash,
    engine_availability,
    synthesize_speech_mp3,
    transcribe_audio_bytes,
)
from utils.voice_scripts import (
    LANG_OPTIONS,
    build_batch_audio_script,
    render_bilingual_audio_player,
)


def _process_voice_query(
    transcript: str,
    include_demo: bool,
    *,
    lang_code: str = "en-IN",
    tts_enabled: bool = True,
) -> None:
    history = get_chat_history("voice", limit=30)
    save_chat_message("voice", "user", transcript)
    res = ask_assistant(
        transcript,
        include_demo=include_demo,
        history=[{"role": m["role"], "content": m["content"]} for m in history],
    )
    save_chat_message("voice", "assistant", res["answer"], provider_used=res["provider_used"])
    clean_speech = strip_markdown_for_speech(res["answer"])
    st.session_state["voice_last_speak_text"] = clean_speech
    st.session_state["voice_last_speak_id"] = str(uuid.uuid4())
    if tts_enabled:
        mp3, _ = synthesize_speech_mp3(clean_speech, lang=lang_code)
        if mp3:
            st.session_state["voice_last_mp3"] = mp3
            st.session_state["voice_last_mp3_autoplay"] = True
        else:
            st.session_state.pop("voice_last_mp3", None)


def render(include_demo: bool) -> None:
    st.markdown("## 🎙️ Voice Assistant (Built-In Mic + Spoken Replies)")
    eng = engine_availability()
    st.caption(
        f"Uses **Streamlit's native microphone recorder** + Python `SpeechRecognition` (`{'Ready' if eng['stt_ready'] else 'Missing'}`) "
        f"+ `gTTS` MP3 voice (`{'Ready' if eng['tts_ready'] else 'Missing'}`). "
        "Works in **Chrome, Edge, Firefox, Safari & mobile** on `http://localhost:8501` or HTTPS (no continuous wake-word listening)."
    )

    settings = get_settings()
    tts_enabled_default = settings.get("tts_enabled", "true").lower() == "true"
    tts_rate_default = float(settings.get("tts_rate", "1.0"))

    # Language Switcher (English en-IN / తెలుగు te-IN)
    lang_code = st.radio(
        "🌐 Language / భాష",
        options=list(LANG_OPTIONS.keys()),
        format_func=lambda k: f"{LANG_OPTIONS[k]} ({k})",
        horizontal=True,
        key="voice_lang_code",
    )
    is_te = lang_code == "te-IN"

    c_opt1, c_opt2, c_opt3 = st.columns([1.4, 1.8, 1.0])
    tts_enabled = c_opt1.toggle("🔊 Spoken Responses (TTS)", value=tts_enabled_default)
    tts_rate = c_opt2.slider("Browser Speech Rate", min_value=0.7, max_value=1.4, value=tts_rate_default, step=0.05)
    if tts_enabled != tts_enabled_default:
        update_setting("tts_enabled", "true" if tts_enabled else "false")
    if abs(tts_rate - tts_rate_default) > 0.01:
        update_setting("tts_rate", f"{tts_rate:.2f}")
    if c_opt3.button("🗑️ Clear History", width="stretch"):
        clear_chat_history("voice")
        for k in ("voice_last_speak_text", "voice_last_speak_id", "voice_last_ts", "voice_last_mp3", "voice_last_audio_hash"):
            st.session_state.pop(k, None)
        st.rerun()

    # PRIMARY: Native Streamlit microphone recorder (works reliably across browsers!)
    st.markdown(
        "### 🎤 మైక్రోఫోన్‌తో మాట్లాడండి (Tap Mic, Speak & Stop)"
        if is_te else
        "### 🎤 Built-In Microphone (Tap, Speak & Stop)"
    )
    recorded_audio = st.audio_input(
        "రికార్డ్ చేయడానికి మైక్ నొక్కండి — ఆపివేస్తే ఆటోమేటిక్‌గా సమాధానం ఇస్తుంది"
        if is_te else
        "Tap the microphone icon to record your question — auto-transcribes & answers when you stop",
        key="bb_native_mic_input",
    )
    if recorded_audio is not None:
        raw_bytes = recorded_audio.getvalue()
        a_hash = audio_bytes_hash(raw_bytes)
        if a_hash != st.session_state.get("voice_last_audio_hash"):
            st.session_state["voice_last_audio_hash"] = a_hash
            with st.spinner("వింటున్న మాటను టెక్స్ట్‌గా మారుస్తోంది…" if is_te else "Transcribing your voice & checking database…"):
                transcript, err = transcribe_audio_bytes(raw_bytes, lang=lang_code)
            if err:
                st.error(err)
            elif transcript:
                st.success(f"🎙️ **{'మీరు అడిగినది' if is_te else 'Heard'}:** {transcript}")
                _process_voice_query(transcript, include_demo=include_demo, lang_code=lang_code, tts_enabled=tts_enabled)
                st.rerun()

    # Play latest gTTS MP3 voice response immediately
    if st.session_state.get("voice_last_mp3") and tts_enabled:
        st.markdown("**🔊 Latest Spoken Answer (MP3 Voice):**")
        st.audio(
            st.session_state["voice_last_mp3"],
            format="audio/mp3",
            autoplay=bool(st.session_state.pop("voice_last_mp3_autoplay", False)),
        )

    # Helpful fallback if an embedded preview iframe blocks mic hardware
    with st.expander("📁 Upload Voice Recording (.wav) — if this preview blocks your mic"):
        up = st.file_uploader("Upload a short PCM .wav question", type=["wav"], key="voice_wav_upload")
        if up is not None and st.button("Transcribe & Answer Uploaded WAV", key="voice_wav_btn"):
            raw = up.getvalue()
            with st.spinner("Transcribing uploaded audio…"):
                transcript, err = transcribe_audio_bytes(raw, lang=lang_code)
            if err:
                st.error(err)
            elif transcript:
                st.success(f"🎙️ **Heard:** {transcript}")
                _process_voice_query(transcript, include_demo=include_demo, lang_code=lang_code, tts_enabled=tts_enabled)
                st.rerun()

    # Optional secondary live Web Speech orb (for Chrome/Edge localhost live streaming)
    with st.expander("✨ Live Push-to-Talk Orb (Chrome/Edge localhost optional)", expanded=False):
        widget_val = _voice_widget(
            speak_text=st.session_state.get("voice_last_speak_text", ""),
            speak_id=st.session_state.get("voice_last_speak_id", ""),
            tts_enabled=tts_enabled,
            tts_rate=tts_rate,
            lang=lang_code,
            key="bb_voice_orb",
        )
        if isinstance(widget_val, dict) and widget_val.get("transcript"):
            ts = widget_val.get("ts")
            if ts != st.session_state.get("voice_last_ts"):
                st.session_state["voice_last_ts"] = ts
                with st.spinner("Checking latest database readings & preparing spoken reply…"):
                    _process_voice_query(str(widget_val["transcript"]), include_demo=include_demo, lang_code=lang_code, tts_enabled=tts_enabled)
                st.rerun()

    # Pre-formatted Offline Batch Audio Guides (no LLM key required!)
    st.markdown(
        "### 🎧 ఆఫ్‌లైన్ బ్యాచ్ ఆడియో గైడ్‌లు (Offline Batch Audio Guides)"
        if is_te
        else "### 🎧 Offline Batch Audio Guides (Works Without LLM Key)"
    )
    samples = get_all_samples()
    sample_map = {s["sample_id"]: s for s in samples}
    guide_sid = st.selectbox(
        "బ్యాచ్ ఎంచుకోండి (Select Batch)" if is_te else "Select Batch Audio Script",
        options=list(sample_map.keys()),
        format_func=lambda k: f"{sample_map[k]['name']} ({sample_map[k]['crop_growth_stage']})",
        key="voice_guide_sid",
    )
    guide_qc = get_batch_qc_summary(guide_sid, include_demo=include_demo)
    guide_script = build_batch_audio_script(
        guide_sid,
        lang_code,
        qc_status=guide_qc["qc_status"],
    )
    if st.button("🔊 ఆడియో గైడ్ ప్లే చేయండి (Generate MP3)" if is_te else "🔊 Generate & Play Real MP3 Audio", type="primary", key="voice_guide_mp3_btn"):
        with st.spinner("ఆడియో సిద్ధమవుతోంది…" if is_te else "Generating spoken audio…"):
            mp3, mp3_err = synthesize_speech_mp3(guide_script, lang=lang_code)
        if mp3:
            st.session_state["voice_guide_mp3"] = mp3
            st.session_state["voice_guide_mp3_lang"] = lang_code
        elif mp3_err:
            st.info(mp3_err)
    if st.session_state.get("voice_guide_mp3") and st.session_state.get("voice_guide_mp3_lang") == lang_code:
        st.audio(st.session_state["voice_guide_mp3"], format="audio/mp3", autoplay=True)
    render_bilingual_audio_player(guide_script, lang_code, height=66)
    with st.expander("📝 ఆడియో స్క్రిప్ట్ చూడండి" if is_te else "📝 View audio script", expanded=True):
        st.write(guide_script)

    # Try-it / non-mic fallback bar
    st.markdown("#### 💬 Quick Voice Commands / Text Fallback (no mic needed)")
    qc1, qc2, qc3, qc4 = st.columns(4)
    for col, prompt in zip(
        [qc1, qc2, qc3, qc4],
        [
            "Hello assistant.",
            "How is Batch M4–6 performing?",
            "Which sample currently has the lowest pH?",
            "Compare the four samples",
        ],
    ):
        if col.button(prompt, width="stretch"):
            with st.spinner("Answering & preparing speech…"):
                _process_voice_query(prompt, include_demo=include_demo, lang_code=lang_code, tts_enabled=tts_enabled)
            st.rerun()

    with st.form("voice_text_fallback", clear_on_submit=True):
        manual_q = st.text_input("Or type a spoken query if your browser mic is unavailable:")
        if st.form_submit_button("Ask & Speak", type="primary") and manual_q.strip():
            with st.spinner("Checking live data…"):
                _process_voice_query(manual_q.strip(), include_demo=include_demo, lang_code=lang_code, tts_enabled=tts_enabled)
            st.rerun()

    # Conversation history
    st.markdown("### 🗣️ Voice Conversation History")
    history = get_chat_history("voice", limit=40)
    if not history:
        st.info(
            "Tap the built-in microphone above (or click a quick command / audio guide) to start!"
        )
    else:
        for msg in history:
            avatar = "🌿" if msg["role"] == "assistant" else "🎙️"
            with st.chat_message(msg["role"], avatar=avatar):
                st.markdown(msg["content"])
                if msg["role"] == "assistant" and msg.get("provider_used"):
                    st.caption(f"Engine: `{msg['provider_used']}` • {msg['created_at'][:19].replace('T', ' ')}")
