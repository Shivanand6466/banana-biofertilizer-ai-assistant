"""Server-side Speech-to-Text (SpeechRecognition) & Text-to-Speech (gTTS) engine.

Designed to work with Streamlit's native ``st.audio_input()`` WAV recorder and
``st.audio()`` MP3 player across Chrome, Edge, Firefox, Safari, and mobile
browsers — avoiding the silent failures of embedded Web Speech API iframes
and missing OS Telugu voice packs.
"""

from __future__ import annotations

import hashlib
import io

from utils.helpers import strip_markdown_for_speech

try:
    import speech_recognition as sr
except Exception:  # pragma: no cover - optional install fallback
    sr = None

try:
    from gtts import gTTS
except Exception:  # pragma: no cover - optional install fallback
    gTTS = None


def engine_availability() -> dict[str, bool]:
    """Report which Python voice backends are installed."""
    return {
        "stt_ready": sr is not None,
        "tts_ready": gTTS is not None,
    }


def audio_bytes_hash(raw: bytes) -> str:
    """Stable short hash to avoid re-processing the same st.audio_input recording on reruns."""
    return hashlib.sha256(raw).hexdigest()[:16]


def transcribe_audio_bytes(
    audio_bytes: bytes,
    lang: str = "en-IN",
) -> tuple[str | None, str | None]:
    """Transcribe WAV audio bytes into text using SpeechRecognition.

    Returns:
        (transcript, error_message)
    """
    if sr is None:
        return None, "SpeechRecognition is not installed. Run: pip install SpeechRecognition"
    if not audio_bytes:
        return None, "Recording was empty — please tap the mic, speak clearly, and stop."

    rec = sr.Recognizer()
    rec.energy_threshold = 250
    rec.dynamic_energy_threshold = True
    try:
        with sr.AudioFile(io.BytesIO(audio_bytes)) as source:
            audio = rec.record(source)
    except Exception as exc:
        return None, (
            f"Could not read audio stream ({type(exc).__name__}). "
            "Please record using the built-in mic button or upload a standard PCM .wav file."
        )

    try:
        text = rec.recognize_google(audio, language=lang or "en-IN")
        clean = (text or "").strip()
        if not clean:
            return None, "No speech detected — please speak closer to the microphone and try again."
        return clean, None
    except sr.UnknownValueError:
        return None, "Could not understand the recording — please speak clearly and try again."
    except sr.RequestError as exc:
        return None, (
            f"Online speech recognition service unreachable ({exc}). "
            "Check your internet connection, or use the text input / offline audio guides."
        )
    except Exception as exc:
        return None, f"Voice transcription error: {exc}"


def synthesize_speech_mp3(
    text: str,
    lang: str = "en-IN",
    *,
    slow: bool = False,
) -> tuple[bytes | None, str | None]:
    """Synthesize real MP3 voice audio (English en-IN or Telugu te-IN) using gTTS.

    Returns:
        (mp3_bytes, error_message)
    """
    if gTTS is None:
        return None, "gTTS is not installed. Run: pip install gTTS"
    clean = strip_markdown_for_speech(text or "")
    if not clean:
        return None, "No text to speak."
    # Keep spoken replies snappy
    if len(clean) > 1200:
        clean = clean[:1200].rsplit(" ", 1)[0] + "."

    is_te = str(lang).lower().startswith("te")
    try:
        tts = gTTS(
            text=clean,
            lang="te" if is_te else "en",
            tld="co.in" if not is_te else "com",
            slow=slow,
        )
        buf = io.BytesIO()
        tts.write_to_fp(buf)
        return buf.getvalue(), None
    except Exception as exc:
        return None, f"MP3 voice synthesis unavailable ({type(exc).__name__}). Using browser TTS fallback."
