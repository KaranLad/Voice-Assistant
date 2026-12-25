"""
Speech-to-text module using Gemini Transcribe-1 (Google Gemini API).

Features:
- Transcribes WAV audio with Gemini (default model: gemini-transcribe-1, configurable).
- Noise handling: RMS/peak gate + silence trimming/preprocessing before upload.
- Hallucination handling: filters common hallucination phrases, repetition loops,
  empty/too-short nonsense, and low-signal outputs.
- Saves transcript JSON to transcripts/.

Note: Requires internet access and GEMINI_API_KEY (or GOOGLE_API_KEY).
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf

TRANSCRIPTS_DIR = Path(__file__).resolve().parent / "transcripts"

# Gemini Transcribe-1 (default). Can be overridden with GEMINI_TRANSCRIBE_MODEL env var.
DEFAULT_GEMINI_MODEL = os.environ.get("GEMINI_TRANSCRIBE_MODEL", "gemini-transcribe-1")

# Noise/quality thresholds (conservative for low-voice mics)
MIN_INPUT_PEAK = 0.003
MIN_INPUT_RMS = 0.0004
MIN_VOICED_SECONDS = 0.20

# Hallucination / garbage patterns (common STT artifacts)
HALLUCINATION_PHRASES = [
    "thank you for watching",
    "thanks for watching",
    "thank you for listening",
    "thanks for listening",
    "please subscribe",
    "like and subscribe",
    "subscribe to my channel",
    "see you in the next video",
    "music",
    "background music",
    "[music]",
    "(music)",
    "you",
    "the end",
    "subtitles by",
]


def _clean_text(text: str) -> str:
    text = (text or "").replace("\u200b", " ")
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _normalize_for_match(text: str) -> str:
    t = _clean_text(text).lower()
    t = re.sub(r"[^\w\s\u0A80-\u0AFF\u0900-\u097F]", " ", t, flags=re.UNICODE)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def _audio_stats(audio: np.ndarray) -> dict[str, float]:
    if audio.size == 0:
        return {"peak": 0.0, "rms": 0.0, "duration_sec": 0.0}
    peak = float(np.max(np.abs(audio)))
    rms = float(np.sqrt(np.mean(np.square(audio))))
    return {"peak": peak, "rms": rms}


def preprocess_audio_for_stt(path: str | Path) -> dict[str, Any]:
    """
    Noise handling / preflight check for STT.
    - Reads audio as mono float32
    - Removes DC offset
    - Applies simple high-pass filter to reduce low hum
    - Trims leading/trailing silence based on frame energy
    - Returns processed audio and quality stats (does not overwrite file)
    """
    audio, sr = sf.read(str(path), dtype="float32")
    if audio.ndim > 1:
        audio = np.mean(audio, axis=1).astype("float32")

    original = audio.astype("float32")
    orig_stats = _audio_stats(original)
    orig_stats["duration_sec"] = float(len(original) / sr) if sr else 0.0

    if audio.size == 0 or sr <= 0:
        return {
            "audio": original,
            "sample_rate": int(sr or 16000),
            "original": orig_stats,
            "processed": orig_stats,
            "voiced_seconds": 0.0,
            "is_too_quiet": True,
            "is_empty": True,
        }

    # DC offset removal
    audio = audio - float(np.mean(audio))

    # Simple high-pass filter to reduce low-frequency noise/hum.
    # y[n] = x[n] - x[n-1] + a*y[n-1]
    if len(audio) > 1:
        a = 0.97
        hp = np.empty_like(audio)
        hp[0] = audio[0]
        for i in range(1, len(audio)):
            hp[i] = audio[i] - audio[i - 1] + a * hp[i - 1]
        audio = hp.astype("float32")

    # Trim silence (energy-based) while preserving short pauses.
    frame = max(1, int(sr * 0.02))  # 20ms
    if len(audio) >= frame:
        n = (len(audio) // frame) * frame
        framed = audio[:n].reshape(-1, frame)
        frame_rms = np.sqrt(np.mean(np.square(framed), axis=1))
        # Adaptive threshold: above noise floor but not too high for quiet speech.
        thresh = max(0.0015, float(np.percentile(frame_rms, 60)) * 1.5)
        voiced = frame_rms > thresh
        if np.any(voiced):
            idx = np.where(voiced)[0]
            start = max(0, int(idx[0]) * frame - int(0.10 * sr))
            end = min(len(audio), int(idx[-1] + 1) * frame + int(0.15 * sr))
            trimmed = audio[start:end].astype("float32")
            voiced_seconds = float(np.sum(voiced) * frame / sr)
        else:
            trimmed = audio
            voiced_seconds = 0.0
    else:
        trimmed = audio
        voiced_seconds = orig_stats["duration_sec"]

    # Keep a fallback if trimming wiped everything unexpectedly.
    if trimmed.size == 0:
        trimmed = audio
        voiced_seconds = 0.0

    # Normalize gently (noise-safe gain cap) so quiet-but-real speech is usable.
    proc_stats = _audio_stats(trimmed)
    peak = proc_stats["peak"]
    gain_applied = 1.0
    if peak > 0:
        target_peak = 0.90
        max_gain = 20.0
        gain = min(target_peak / peak, max_gain)
        # Only boost genuinely quiet signals; don't over-boost near-silence noise.
        if 0.0008 <= peak < 0.20 and gain > 1.0:
            trimmed = np.clip(trimmed * gain, -0.98, 0.98).astype("float32")
            proc_stats = _audio_stats(trimmed)
            gain_applied = float(gain)

    proc_stats["duration_sec"] = float(len(trimmed) / sr) if sr else 0.0
    is_too_quiet = proc_stats["peak"] < MIN_INPUT_PEAK or proc_stats["rms"] < MIN_INPUT_RMS
    return {
        "audio": trimmed,
        "sample_rate": int(sr),
        "original": orig_stats,
        "processed": proc_stats,
        "voiced_seconds": float(voiced_seconds),
        "gain_applied": round(gain_applied, 2),
        "is_too_quiet": bool(is_too_quiet),
        "is_empty": False,
    }


def _looks_like_hallucination(text: str, *, voiced_seconds: float, peak: float, rms: float) -> tuple[bool, str | None]:
    """Detect common STT hallucinations / junk outputs."""
    cleaned = _clean_text(text)
    if not cleaned:
        return True, "Empty transcription."

    norm = _normalize_for_match(cleaned)
    if not norm:
        return True, "Empty transcription."

    # Common hallucination phrases (exact/contained)
    for phrase in HALLUCINATION_PHRASES:
        p = _normalize_for_match(phrase)
        if p and (norm == p or p in norm):
            # If audio is weak/short, treat as hallucination.
            if voiced_seconds < 1.0 or peak < 0.01 or rms < 0.002:
                return True, f"Detected hallucination phrase: '{phrase}'."
            # Even on stronger audio, exact generic phrase is suspicious.
            if norm == p:
                return True, f"Detected hallucination phrase: '{phrase}'."

    # Repetition loop detection ("hello hello hello ...")
    tokens = norm.split()
    if len(tokens) >= 4:
        unique = set(tokens)
        if len(unique) == 1:
            return True, "Detected repetitive hallucination."
        if len(unique) <= 2 and len(tokens) >= 8:
            return True, "Detected repetitive hallucination."
        # repeated bigram pattern
        if len(tokens) >= 6:
            bigrams = [" ".join(tokens[i:i+2]) for i in range(len(tokens) - 1)]
            if bigrams:
                most = max(set(bigrams), key=bigrams.count)
                if bigrams.count(most) >= max(3, len(bigrams) // 2):
                    return True, "Detected repetitive hallucination."

    # Very low-signal audio but model produced text anyway -> suspicious
    if (peak < MIN_INPUT_PEAK or rms < MIN_INPUT_RMS) and len(tokens) <= 8:
        return True, "Audio too quiet/noisy for reliable transcription."

    # Too little voiced audio for the amount of text can be suspicious.
    if voiced_seconds < MIN_VOICED_SECONDS and len(tokens) >= 2:
        return True, "Insufficient voiced audio detected (likely noise)."

    # Single-character junk
    if len(norm) <= 1:
        return True, "Transcription too short/noisy."

    return False, None


def _load_dotenv_if_present() -> None:
    """Load a local .env file (simple KEY=VALUE) if present, without extra dependencies."""
    env_path = Path(__file__).resolve().parent / ".env"
    if not env_path.exists():
        return
    try:
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value
    except Exception:
        # Never fail app startup because of .env parsing; env vars still work.
        return


def _get_gemini_client():
    """Create Gemini client. Requires GEMINI_API_KEY/GOOGLE_API_KEY and google-genai package."""
    _load_dotenv_if_present()
    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    # Log only whether a key is available; never print or expose the secret value.
    print(f"[Gemini Config] API key available: {bool(api_key)}", flush=True)
    if not api_key:
        raise RuntimeError(
            "Missing Gemini API key. Set GEMINI_API_KEY (or GOOGLE_API_KEY) in your environment or .env file."
        )
    try:
        from google import genai  # type: ignore
        from google.genai import types  # type: ignore
    except Exception as e:
        raise RuntimeError(
            "google-genai package is not installed. Install dependencies: pip install -r requirements.txt"
        ) from e
    # Gemini Transcribe 1 is served on the v1beta GenerateContent endpoint.
    return genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(api_version="v1beta"),
    )


def _transcribe_with_gemini(audio_path: Path, *, model: str, language_hint: str | None = None) -> str:
    """
    Transcribe using Gemini (default: gemini-transcribe-1).
    Uploads the audio file and asks Gemini to return transcript text only.
    """
    client = _get_gemini_client()

    lang = (language_hint or "auto").lower()
    if lang == "auto":
        lang_instruction = "The audio may be English, Hindi, Gujarati, or mixed. Transcribe in the original language/script."
    elif lang in {"en", "english"}:
        lang_instruction = "Transcribe in English."
    elif lang in {"hi", "hindi"}:
        lang_instruction = "Transcribe in Hindi (use Devanagari when appropriate)."
    elif lang in {"gu", "gujarati"}:
        lang_instruction = "Transcribe in Gujarati (use Gujarati script when appropriate)."
    else:
        lang_instruction = f"Transcribe in language: {language_hint}."

    prompt = (
        "Transcribe the spoken content from this audio. "
        + lang_instruction
        + " Return ONLY the transcript text. "
        "If there is no clear speech, return an empty string."
    )

    from google.genai import types

    # Use the model's dedicated transcription configuration. When language is
    # "auto", omit language_codes so Gemini can detect the spoken language.
    language_codes = {
        "en": ["en-IN"],
        "english": ["en-IN"],
        "hi": ["hi-IN"],
        "hindi": ["hi-IN"],
        "gu": ["gu-IN"],
        "gujarati": ["gu-IN"],
    }.get(lang)

    transcription_options: dict[str, Any] = {"mode": "VERBATIM"}
    if language_codes:
        transcription_options["language_codes"] = language_codes

    # Upload audio for reliable multimodal transcription.
    uploaded = client.files.upload(file=str(audio_path))
    response = client.models.generate_content(
        model=model,
        contents=[prompt, uploaded],
        config=types.GenerateContentConfig(
            audio_transcription_config=types.AudioTranscriptionConfig(
                **transcription_options
            )
        ),
    )

    # Prefer the standard text response, then fall back to transcription parts
    # for SDK response shapes that expose text on the audio_transcription field.
    text = getattr(response, "text", None) or ""
    if not text:
        extracted_parts = []
        for part in getattr(response, "parts", None) or []:
            part_text = getattr(part, "text", None)
            if not part_text:
                audio_transcription = getattr(part, "audio_transcription", None)
                part_text = getattr(audio_transcription, "text", None)
            if part_text:
                extracted_parts.append(part_text)
        text = "".join(extracted_parts)

    return _clean_text(text)


def _write_temp_wav(audio: np.ndarray, sample_rate: int) -> Path:
    tmp_dir = TRANSCRIPTS_DIR / "_tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tmp_path = tmp_dir / f"stt_input_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}.wav"
    sf.write(str(tmp_path), audio, sample_rate, subtype="PCM_16")
    return tmp_path


def transcribe_audio(
    audio_path: str | Path,
    *,
    model: str = DEFAULT_GEMINI_MODEL,
    language: str | None = None,
    quiet: bool = False,
) -> dict[str, Any]:
    """Transcribe an audio file with Gemini + noise/hallucination handling."""
    audio_path = Path(audio_path).resolve()
    if not audio_path.exists():
        raise FileNotFoundError(f"Audio file not found: {audio_path}")

    prep = preprocess_audio_for_stt(audio_path)
    original = prep["original"]
    processed = prep["processed"]

    result: dict[str, Any] = {
        "audio_file": str(audio_path),
        "model": model,
        "language_hint": language or "auto",
        "text": "",
        "raw_text": "",
        "confidence": {"reliable": False, "reason": None},
        "noise_handling": {
            "applied": True,
            "trimmed_voiced_seconds": prep.get("voiced_seconds", 0.0),
            "gain_applied": prep.get("gain_applied", 1.0),
            "original_peak": original.get("peak", 0.0),
            "original_rms": original.get("rms", 0.0),
            "processed_peak": processed.get("peak", 0.0),
            "processed_rms": processed.get("rms", 0.0),
        },
        "hallucination": {"detected": False, "reason": None},
    }

    if prep.get("is_empty"):
        result["confidence"]["reason"] = "Empty audio file."
        result["hallucination"] = {"detected": True, "reason": "Empty audio file."}
        return result

    if prep.get("is_too_quiet"):
        result["confidence"]["reason"] = "Audio signal too weak/noisy after preprocessing."
        result["hallucination"] = {"detected": True, "reason": "Audio too quiet/noisy."}
        return result

    # Use preprocessed audio for transcription (noise-handled temp WAV).
    temp_wav = _write_temp_wav(prep["audio"], prep["sample_rate"])
    try:
        raw_text = _transcribe_with_gemini(temp_wav, model=model, language_hint=language)
    finally:
        try:
            temp_wav.unlink(missing_ok=True)
        except Exception:
            pass

    text = _clean_text(raw_text)
    result["raw_text"] = raw_text
    result["text"] = text

    is_hallucination, reason = _looks_like_hallucination(
        text,
        voiced_seconds=float(prep.get("voiced_seconds", 0.0) or 0.0),
        peak=float(processed.get("peak", 0.0) or 0.0),
        rms=float(processed.get("rms", 0.0) or 0.0),
    )
    result["hallucination"] = {"detected": bool(is_hallucination), "reason": reason}

    if is_hallucination:
        result["confidence"] = {"reliable": False, "reason": reason or "Unreliable transcription."}
        result["text"] = ""  # do not propagate hallucinated text
    else:
        result["confidence"] = {"reliable": True, "reason": None}

    if not quiet:
        shown = result["text"] if result["text"] else "(empty/unreliable)"
        print(f"Transcript ({'reliable' if result['confidence']['reliable'] else 'uncertain'}): {shown}")

    return result


def save_transcript_result(result: dict[str, Any], source_name: str | None = None) -> Path:
    TRANSCRIPTS_DIR.mkdir(parents=True, exist_ok=True)
    base = Path(source_name).stem if source_name else Path(result.get("audio_file", "audio")).stem
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out = TRANSCRIPTS_DIR / f"{base}_transcript_{stamp}.json"
    payload = {
        "created_at": datetime.now().isoformat(timespec="seconds"),
        **result,
    }
    with open(out, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    return out


def transcribe_and_save(
    audio_path: str | Path,
    *,
    model: str = DEFAULT_GEMINI_MODEL,
    language: str | None = None,
    quiet: bool = False,
) -> dict[str, Any]:
    result = transcribe_audio(audio_path, model=model, language=language, quiet=quiet)
    out = save_transcript_result(result, source_name=Path(audio_path).name)
    result["json_file"] = str(out)
    if not quiet:
        print(f"Saved transcript JSON: {out}")
    return result


def main() -> None:
    import sys

    if len(sys.argv) < 2:
        print("Usage: python speech_to_text.py <audio.wav> [language]")
        raise SystemExit(1)
    audio = sys.argv[1]
    lang = sys.argv[2] if len(sys.argv) > 2 else None
    res = transcribe_and_save(audio, language=lang, quiet=False)
    print(json.dumps({"text": res.get("text"), "reliable": res.get("confidence", {}).get("reliable")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
