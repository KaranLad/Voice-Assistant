"""
Beginner-level intent handler.

- Takes transcribed text
- Finds user intent using simple rules (easy to understand/extend)
- Performs a basic task
- Returns a short summary (for terminal) and a JSON-safe result dict

This is intentionally simple for a beginner project. Later you can replace/extend
`detect_intent_with_llm()` with a real LLM (e.g., Ollama).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

OUTPUTS_DIR = Path(__file__).resolve().parent / "outputs"
NOTES_FILE = OUTPUTS_DIR / "notes.txt"


@dataclass
class IntentResult:
    intent: str
    confidence: float
    entities: dict[str, Any]
    task_result: str


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


def detect_intent(text: str) -> IntentResult:
    """
    Rule-based intent detection (beginner-friendly).
    Supports English + Hindi + Gujarati keywords (including mixed phrases).
    Returns intent, confidence, extracted entities, and a task result.
    """
    raw = text.strip()
    t = _normalize(text)
    entities: dict[str, Any] = {}

    # Greeting
    if any(word in t for word in ["hello", "hi", "hey", "namaste", "namaskar", "kem cho", "kem chho", "kem 6o", "su che", "kaise ho"]):
        return IntentResult("greeting", 0.95, entities, "Greeted the user.")

    # Time
    if any(word in t for word in ["time", "samay", "samay su", "time su", "ketla vagya", "kitne baje", "kya time", "waqt"]):
        now = datetime.now().strftime("%I:%M %p")
        entities["time"] = now
        return IntentResult("get_time", 0.95, entities, f"Current time is {now}.")

    # Date
    if any(word in t for word in ["date", "tarikh", "tareekh", "aaj ni tarikh", "aaj ki tareekh", "aaje su tarikh"]):
        today = datetime.now().strftime("%d-%m-%Y")
        entities["date"] = today
        return IntentResult("get_date", 0.95, entities, f"Today's date is {today}.")

    # Open website / app-like command
    m = re.search(r"\b(open|kholo|khol|chalu karo|start)\s+([a-zA-Z0-9._-]+)", t)
    if m:
        target = m.group(2)
        entities["target"] = target
        # Safe beginner behavior: don't actually control system; just acknowledge.
        return IntentResult("open_target", 0.85, entities, f"Requested to open '{target}'.")

    # Note taking (English/Hindi/Gujarati/mixed)
    m = re.search(
        r"\b(note|remember|nondh|yaad rakh|yaad rakho|yad rakh|dhyan rakh|likh lo)\b[:\s]*(.*)",
        raw,
        flags=re.IGNORECASE,
    )
    if m:
        note_text = m.group(2).strip() or raw
        entities["note"] = note_text
        OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
        with open(NOTES_FILE, "a", encoding="utf-8") as f:
            f.write(f"[{datetime.now().isoformat(timespec='seconds')}] {note_text}\n")
        return IntentResult("save_note", 0.9, entities, f"Note saved to {NOTES_FILE.name}.")

    # Search
    m = re.search(r"\b(search|find|shodh|khojo|dhundho|google)\b[:\s]*(.*)", raw, flags=re.IGNORECASE)
    if m and m.group(2).strip():
        query = m.group(2).strip()
        entities["query"] = query
        return IntentResult("search", 0.8, entities, f"Search requested for '{query}'.")

    # Fallback
    return IntentResult("unknown", 0.4, entities, "No matching task found; saved transcript only.")


def detect_intent_with_llm(text: str) -> IntentResult | None:
    """
    Placeholder for a real LLM-based intent detector.

    Beginner options (add later):
    - Ollama local model (e.g., phi3:mini / qwen2.5:0.5b) via HTTP API
    - Any small instruct model

    For now returns None so rule-based detector is used.
    """
    _ = text
    return None


def handle_intent(text: str) -> dict[str, Any]:
    """Detect intent and perform the task. Returns a JSON-serializable dict."""
    # Prefer LLM intent (when implemented), fallback to rules.
    llm_result = detect_intent_with_llm(text)
    used = "rules"
    if llm_result is not None:
        result = llm_result
        used = "llm"
    else:
        result = detect_intent(text)

    return {
        "input_text": text,
        "detector": used,
        "intent": result.intent,
        "confidence": result.confidence,
        "entities": result.entities,
        "task_result": result.task_result,
    }


def save_intent_result(result: dict[str, Any], source_json: str | Path | None = None) -> Path:
    """Save intent result as JSON in outputs."""
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    base = Path(source_json).stem if source_json else "intent"
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out = OUTPUTS_DIR / f"{base}_intent_{stamp}.json"
    payload = {
        "created_at": datetime.now().isoformat(timespec='seconds'),
        **result,
        "source_transcript_json": str(source_json) if source_json else None,
    }
    with open(out, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    return out


def make_summary(transcript_json: dict[str, Any], intent_json: dict[str, Any]) -> str:
    """Create a short 1-2 line terminal summary."""
    text = (transcript_json.get("text") or "").strip()
    short_text = (text[:70] + "...") if len(text) > 70 else text
    lang = (transcript_json.get("language") or "unknown").strip()
    intent = intent_json.get("intent", "unknown")
    task = intent_json.get("task_result", "")
    line1 = f"Heard [{lang}]: \"{short_text}\"" if short_text else f"Heard [{lang}]: (no speech detected)"
    line2 = f"Intent: {intent} | Result: {task}"
    return f"{line1}\n{line2}"