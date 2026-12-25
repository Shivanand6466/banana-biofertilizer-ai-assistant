"""AI Bio-Fertilizer Assistant — Pre-trained LLM + Verified Agriculture RAG (anti-hallucination)."""

from __future__ import annotations

import streamlit as st

from ai.chatbot import ask_assistant, get_llm_config
from ai.rag import get_rag_stats, rebuild_rag_index, save_agri_document
from database.db import clear_chat_history, get_chat_history, save_chat_message

SUGGESTED_QUESTIONS = [
    "What is happening in Batch M1–3?",
    "Which sample currently has the lowest pH?",
    "Compare the four samples",
    "Why is jaggery added?",
    "What are the symptoms of zinc and iron deficiency in alkaline soil?",
    "How do I apply banana bio-fertilizer on chilli and pulses?",
    "Difference between liquid bio-fertilizer, compost, and vermicompost?",
    "When should I spray foliar fertilizer and how do I prevent leaf burn?",
    "Explain submerged aqueous fermentation vs osmosis",
    "What observations should I record today?",
]


def render(include_demo: bool) -> None:
    st.markdown("## 🤖 Banana Bio-Fertilizer AI Assistant")
    cfg = get_llm_config()
    rag_stats = get_rag_stats()
    provider = cfg["provider"]
    if provider in ("", "none", "fallback", "rule-based"):
        mode_badge = (
            f"Offline Grounded Mode • **{rag_stats['doc_count']} verified agri docs "
            f"({rag_stats['chunk_count']} chunks)** • Connect a pre-trained LLM (`gemini` / `groq` / `ollama`) in **Settings**"
        )
    else:
        mode_badge = (
            f"Pre-trained LLM: **`{provider}`** (`{cfg['model'] or 'default'}`, `temp=0.1`) "
            f"+ **AgriRAG ({rag_stats['doc_count']} docs / {rag_stats['chunk_count']} chunks)** • auto-fallback enabled"
        )

    c_info, c_clr = st.columns([4, 1])
    c_info.caption(
        f"{mode_badge}  \n"
        "Answers stay grounded in live SQLite records + verified agriculture docs; refuses to guess missing numbers."
    )
    if c_clr.button("🗑️ Clear Chat", width="stretch"):
        clear_chat_history("chat")
        st.rerun()

    with st.expander(
        f"📚 Verified Agriculture Knowledge Base ({rag_stats['doc_count']} files · {rag_stats['chunk_count']} chunks) — Teach AI Without Hallucination",
        expanded=False,
    ):
        st.caption(
            "Instead of risky fine-tuning from scratch, Banana2Bio IoT pairs an **already pre-trained model** "
            "with **Retrieval-Augmented Generation (RAG)** at **`temperature = 0.1`**. "
            "Add your own verified `.md` or `.txt` notes (ICAR bulletins, KVK guides, lab observations) below to expand knowledge instantly."
        )
        st.markdown("**Indexed documents:** " + ", ".join(f"`{f}`" for f in rag_stats["files"]))

        use_uploader = st.toggle(
            "Enable `.md` / `.txt` file upload (local Chrome/Edge)",
            value=False,
            key="rag_enable_file_upload",
            help="Off by default so embedded preview windows don't hit dynamic FileUploader blocks. On your PC, toggle ON or drop files directly into ai/agri_corpus/.",
        )
        with st.form("add_agri_doc_form"):
            up_file = st.file_uploader("Upload `.md` or `.txt` agriculture note", type=["md", "txt"]) if use_uploader else None
            c_n, c_b = st.columns([1, 2])
            doc_name = c_n.text_input("Note filename", placeholder="e.g. kvk_banana_notes.md")
            doc_text = c_b.text_area("Paste verified agriculture facts", height=95, placeholder="## Topic\nVerified facts...")
            sb1, sb2 = st.columns(2)
            if sb1.form_submit_button("➕ Save & Re-Index Knowledge", type="primary", width="stretch"):
                try:
                    if up_file is not None:
                        content = up_file.getvalue().decode("utf-8", errors="ignore")
                        fname = up_file.name
                    else:
                        content = doc_text
                        fname = doc_name or "custom_agri_note.md"
                    out = save_agri_document(fname, content)
                    st.success(
                        f"Added **`{out['saved_file']}`** — now indexing "
                        f"**{out['stats']['doc_count']} files / {out['stats']['chunk_count']} chunks**."
                    )
                    st.rerun()
                except Exception as exc:
                    st.error(str(exc))
            if sb2.form_submit_button("🔄 Re-Index Corpus", width="stretch"):
                st_new = rebuild_rag_index()
                st.success(f"Re-indexed **{st_new['doc_count']} files / {st_new['chunk_count']} chunks**.")
                st.rerun()

    # Quick-prompt buttons
    st.markdown("**Quick questions:**")
    qcols = st.columns(2)
    clicked_prompt = None
    for idx, q in enumerate(SUGGESTED_QUESTIONS):
        if qcols[idx % 2].button(q, key=f"qq_{idx}", width="stretch"):
            clicked_prompt = q

    st.divider()

    history = get_chat_history("chat", limit=50)
    if not history:
        with st.chat_message("assistant", avatar="🌿"):
            st.markdown(
                "Hello! I am the **Banana2Bio IoT AI Assistant**, grounded in your live SQLite readings and "
                "verified **Agriculture RAG** knowledge base. Ask about your 4 crop-stage batches, soil pH, "
                "nutrient deficiencies, foliar spray timing, or submerged aqueous fermentation!"
            )

    for msg in history:
        avatar = "🌿" if msg["role"] == "assistant" else "🧑‍🌾"
        with st.chat_message(msg["role"], avatar=avatar):
            st.markdown(msg["content"])
            if msg["role"] == "assistant" and msg.get("provider_used"):
                st.caption(f"Source engine: `{msg['provider_used']}`")

    typed_prompt = st.chat_input("Ask about soil nutrition, crop diseases, Batch M1–3..M9–10, pH/TDS, or fermentation…")
    user_prompt = clicked_prompt or typed_prompt

    if user_prompt:
        save_chat_message("chat", "user", user_prompt)
        with st.chat_message("user", avatar="🧑‍🌾"):
            st.markdown(user_prompt)

        with st.chat_message("assistant", avatar="🌿"):
            with st.spinner("Searching live database & verified agriculture knowledge base…"):
                res = ask_assistant(
                    user_prompt,
                    include_demo=include_demo,
                    history=[{"role": m["role"], "content": m["content"]} for m in history],
                )
            st.markdown(res["answer"])
            src_list = res.get("sources") or []
            src_txt = f" · Cited: {', '.join(f'`{s}`' for s in src_list[:3])}" if src_list else ""
            st.caption(f"Source engine: `{res['provider_used']}`{src_txt}")
            save_content = res["answer"]
            if src_list:
                save_content += "\n\n*Sources: " + ", ".join(src_list[:3]) + "*"
            save_chat_message("chat", "assistant", save_content, provider_used=res["provider_used"])
        st.rerun()
