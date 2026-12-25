"""Verified Agriculture RAG (Retrieval-Augmented Generation) engine.

Uses scikit-learn TF-IDF (word + char_wb n-grams, Telugu-safe tokenization) over
curated Markdown/text documents in `ai/agri_corpus/`.

Why RAG instead of training/fine-tuning from scratch?
- Pairs an already pre-trained LLM (Gemini, Groq Llama 3.3, GPT-4o-mini, Claude,
  or local Ollama) with verifiable, editable agricultural facts.
- Cuts hallucinations drastically by injecting exact cited source passages and
  forcing explicit refusal when no verified chunk meets the confidence threshold.
- Works 100% locally with zero GPU cost — drop new `.md`/`.txt` files into
  `ai/agri_corpus/` (or upload from the AI Assistant page) and re-index instantly.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

CORPUS_DIR = Path(__file__).resolve().parent / "agri_corpus"
MIN_LLM_SCORE = 0.08       # Include mildly relevant context for pre-trained LLM grounding
MIN_OFFLINE_SCORE = 0.13   # Gap measured between off-topic/hardware (~0.08) and real EN/TE agri queries (0.14–0.38)

_SAFE_NAME_RE = re.compile(r"[^a-zA-Z0-9_-]+")


@dataclass(frozen=True)
class AgriChunk:
    chunk_id: str
    source_file: str
    doc_title: str
    section_title: str
    text: str


class _AgriRAGIndex:
    def __init__(self) -> None:
        self.chunks: list[AgriChunk] = []
        self.doc_files: list[str] = []
        self.word_vec: TfidfVectorizer | None = None
        self.char_vec: TfidfVectorizer | None = None
        self.word_mat: Any = None
        self.char_mat: Any = None
        self._signature: tuple[tuple[str, int, int], ...] = ()

    @staticmethod
    def _clean_for_word_tfidf(text: str) -> str:
        # Preserve Unicode letters/combining marks (including Telugu matras) while removing punctuation
        return re.sub(r"[`*#_>\[\](){}|,.:;!?\"'“”‘’/\\—–-]+", " ", text.lower())

    def _compute_signature(self) -> tuple[tuple[str, int, int], ...]:
        if not CORPUS_DIR.exists():
            return ()
        sig = []
        for p in sorted(CORPUS_DIR.iterdir()):
            if p.is_file() and p.suffix.lower() in (".md", ".txt"):
                st = p.stat()
                sig.append((p.name, int(st.st_mtime_ns), int(st.st_size)))
        return tuple(sig)

    def _split_document(self, path: Path) -> list[AgriChunk]:
        raw = path.read_text(encoding="utf-8", errors="ignore").strip()
        if not raw:
            return []

        lines = raw.splitlines()
        doc_title = path.stem.replace("_", " ").title()
        for ln in lines:
            if ln.startswith("# "):
                doc_title = ln[2:].strip()
                break

        sections: list[tuple[str, list[str]]] = []
        cur_sec = "Overview"
        cur_buf: list[str] = []
        for ln in lines:
            if ln.startswith("## "):
                if cur_buf and "\n".join(cur_buf).strip():
                    sections.append((cur_sec, cur_buf))
                cur_sec = ln[3:].strip()
                cur_buf = []
            elif ln.startswith("# "):
                continue
            else:
                cur_buf.append(ln)
        if cur_buf and "\n".join(cur_buf).strip():
            sections.append((cur_sec, cur_buf))

        has_named_sections = any(t != "Overview" for t, _ in sections)
        chunks: list[AgriChunk] = []
        idx = 0
        for sec_title, body_lines in sections:
            body = "\n".join(body_lines).strip()
            if not body:
                continue
            # Skip short preamble notes ("Source focus: ...") when named content sections exist
            if has_named_sections and sec_title == "Overview" and len(body) < 350 and body.lower().startswith("source focus:"):
                continue
            # Keep sections cohesive; split very long plain-text uploads (~1200 chars)
            if len(body) <= 1300:
                idx += 1
                chunks.append(
                    AgriChunk(
                        chunk_id=f"{path.stem}_{idx}",
                        source_file=path.name,
                        doc_title=doc_title,
                        section_title=sec_title,
                        text=body,
                    )
                )
            else:
                paras = [p.strip() for p in re.split(r"\n\s*\n", body) if p.strip()]
                buf = ""
                for p in paras:
                    if buf and len(buf) + len(p) > 1200:
                        idx += 1
                        chunks.append(
                            AgriChunk(
                                chunk_id=f"{path.stem}_{idx}",
                                source_file=path.name,
                                doc_title=doc_title,
                                section_title=sec_title,
                                text=buf.strip(),
                            )
                        )
                        buf = p
                    else:
                        buf = f"{buf}\n\n{p}" if buf else p
                if buf.strip():
                    idx += 1
                    chunks.append(
                        AgriChunk(
                            chunk_id=f"{path.stem}_{idx}",
                            source_file=path.name,
                            doc_title=doc_title,
                            section_title=sec_title,
                            text=buf.strip(),
                        )
                    )
        return chunks

    def ensure_built(self, force: bool = False) -> None:
        sig = self._compute_signature()
        if not force and sig == self._signature and self.chunks:
            return
        self._signature = sig
        self.chunks = []
        self.doc_files = []
        if CORPUS_DIR.exists():
            for p in sorted(CORPUS_DIR.iterdir()):
                if p.is_file() and p.suffix.lower() in (".md", ".txt"):
                    doc_chunks = self._split_document(p)
                    if doc_chunks:
                        self.doc_files.append(p.name)
                        self.chunks.extend(doc_chunks)

        if not self.chunks:
            self.word_vec = self.char_vec = None
            self.word_mat = self.char_mat = None
            return

        corpus_texts = [
            f"{c.doc_title} {c.section_title} {c.text}" for c in self.chunks
        ]
        cleaned = [self._clean_for_word_tfidf(t) for t in corpus_texts]

        self.word_vec = TfidfVectorizer(
            token_pattern=r"\S+",
            ngram_range=(1, 2),
            sublinear_tf=True,
            min_df=1,
            stop_words="english",
        )
        self.char_vec = TfidfVectorizer(
            analyzer="char_wb",
            ngram_range=(3, 5),
            sublinear_tf=True,
            min_df=1,
        )
        self.word_mat = self.word_vec.fit_transform(cleaned)
        self.char_mat = self.char_vec.fit_transform(corpus_texts)

    def search(self, query: str, top_k: int = 4, min_score: float = MIN_LLM_SCORE) -> list[dict[str, Any]]:
        self.ensure_built()
        if not self.chunks or self.word_vec is None or self.char_vec is None:
            return []
        q = (query or "").strip()
        if len(q) < 2:
            return []

        q_clean = self._clean_for_word_tfidf(q)
        w_sim = cosine_similarity(self.word_vec.transform([q_clean]), self.word_mat).ravel()
        c_sim = cosine_similarity(self.char_vec.transform([q]), self.char_mat).ravel()
        # Blend word precision (60%) with subword/Telugu/typo resilience (40%)
        scores = 0.60 * w_sim + 0.40 * c_sim

        order = np.argsort(scores)[::-1][:top_k]
        results: list[dict[str, Any]] = []
        for idx in order:
            sc = float(scores[idx])
            if sc < min_score:
                continue
            ch = self.chunks[int(idx)]
            results.append(
                {
                    "chunk_id": ch.chunk_id,
                    "source_file": ch.source_file,
                    "citation": f"{ch.source_file} › {ch.section_title}",
                    "doc_title": ch.doc_title,
                    "section_title": ch.section_title,
                    "text": ch.text,
                    "score": round(sc, 3),
                }
            )
        return results


_INDEX = _AgriRAGIndex()


def retrieve_agri_context(
    query: str,
    top_k: int = 4,
    min_score: float = MIN_LLM_SCORE,
) -> list[dict[str, Any]]:
    """Retrieve top-k verified agriculture chunks matching `query`."""
    return _INDEX.search(query, top_k=top_k, min_score=min_score)


def format_rag_prompt_block(chunks: list[dict[str, Any]]) -> str:
    """Format retrieved chunks for injection into a pre-trained LLM system prompt."""
    if not chunks:
        return (
            "=== VERIFIED AGRICULTURE KNOWLEDGE BASE ===\n"
            "(No high-confidence document passage matched this query.)"
        )
    lines = ["=== VERIFIED AGRICULTURE KNOWLEDGE BASE (CITE THESE SOURCES) ==="]
    for ch in chunks:
        lines.append(f"\n[AGRI-SRC: {ch['citation']} | relevance={ch['score']:.2f}]")
        lines.append(ch["text"])
    return "\n".join(lines)


def get_rag_stats() -> dict[str, Any]:
    """Return document and chunk counts for the UI."""
    _INDEX.ensure_built()
    return {
        "corpus_dir": str(CORPUS_DIR),
        "doc_count": len(_INDEX.doc_files),
        "chunk_count": len(_INDEX.chunks),
        "files": list(_INDEX.doc_files),
    }


def rebuild_rag_index() -> dict[str, Any]:
    """Force a fresh TF-IDF rebuild after new agriculture docs are added."""
    _INDEX.ensure_built(force=True)
    return get_rag_stats()


def save_agri_document(filename: str, content: str) -> dict[str, Any]:
    """Safely save a user-provided `.md`/`.txt` agriculture note and re-index immediately."""
    text = (content or "").strip()
    if len(text) < 20:
        raise ValueError("Document content is too short (minimum 20 characters).")
    if len(text) > 200_000:
        raise ValueError("Document is too large (limit 200 KB per file).")

    raw_path = Path(filename or "custom_agri_note.md")
    ext = raw_path.suffix.lower()
    if ext not in (".md", ".txt"):
        ext = ".md"
    stem = _SAFE_NAME_RE.sub("_", raw_path.stem).strip("_")[:60] or "custom_agri_note"
    safe_name = f"user_{stem}{ext}" if not stem.startswith("user_") else f"{stem}{ext}"

    CORPUS_DIR.mkdir(parents=True, exist_ok=True)
    dest = (CORPUS_DIR / safe_name).resolve()
    if CORPUS_DIR.resolve() not in dest.parents:
        raise ValueError("Invalid filename.")
    dest.write_text(text, encoding="utf-8")
    stats = rebuild_rag_index()
    return {"saved_file": safe_name, "stats": stats}


def answer_from_agri_rag(query: str, min_score: float = MIN_OFFLINE_SCORE) -> dict[str, Any] | None:
    """Offline grounded answer directly from the verified agriculture corpus."""
    hits = retrieve_agri_context(query, top_k=2, min_score=min_score)
    if not hits:
        return None
    top = hits[0]
    parts = [
        f"**{top['section_title']}** *(verified from `{top['source_file']}`, match `{top['score']:.2f}`)*:\n\n{top['text']}"
    ]
    sources = [top["citation"]]
    if len(hits) > 1 and hits[1]["score"] >= max(min_score, top["score"] * 0.78):
        second = hits[1]
        parts.append(
            f"\n\n---\n**Related — {second['section_title']}** *(`{second['source_file']}`)*:\n\n{second['text']}"
        )
        sources.append(second["citation"])
    return {"answer": "\n".join(parts), "sources": sources, "top_score": top["score"]}
