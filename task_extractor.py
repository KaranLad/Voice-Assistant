"""
Task extraction module.

- Extracts task(s) from user text (English/Hindi/Gujarati/mixed).
- Returns JSON in required schema.
- Uses optional local LLM (Ollama) when available; falls back to rule-based parser.
- Handles common error cases.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

OUTPUTS_DIR = Path(__file__).resolve().parent / "outputs"

GUJ_DIGITS = str.maketrans("૦૧૨૩૪૫૬૭૮૯", "0123456789")
DEV_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

WEEKDAY_MAP = {
    "monday": 0,
    "tuesday": 1,
    "wednesday": 2,
    "thursday": 3,
    "friday": 4,
    "saturday": 5,
    "sunday": 6,
}
WEEKDAY_NAMES = "|".join(WEEKDAY_MAP)

PRIORITY_MAP = {
    "high": "high",
    "urgent": "high",
    "important": "high",
    "low": "low",
    "medium": "medium",
    "normal": "medium",
    "ઉચ્ચ": "high",
    "વધુ": "high",
    "મધ્યમ": "medium",
    "ઓછું": "low",
    "ઓછી": "low",
}


# Small normalization map for common mixed-language task names.
TASK_NAME_NORMALIZATION = {
    "groceries": "Buy groceries",
    "grocery": "Buy groceries",
    "milk": "Buy milk",
    "દૂધ": "દૂધ લેવા",
    "dudh": "દૂધ લેવા",
}


def _normalize_digits(text: str) -> str:
    return (text or "").translate(GUJ_DIGITS).translate(DEV_DIGITS)


def _clean(text: str) -> str:
    text = _normalize_digits(text or "")
    text = text.replace("“", '"').replace("”", '"').replace("’", "'").replace("‘", "'")
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _result(tasks: list[dict[str, Any]], error: str | None = None) -> dict[str, Any]:
    if error:
        return {"tasks": tasks, "error": error}
    return {"tasks": tasks}


def _is_empty_input(text: str) -> bool:
    return not _clean(text)


def _has_token(text: str, token: str) -> bool:
    # Unicode-safe token boundary (works for Gujarati/Hindi/English mixed text).
    return re.search(rf"(?<!\w){re.escape(token.lower())}(?!\w)", text.lower(), flags=re.UNICODE) is not None


def _has_cue(text: str, cue: str) -> bool:
    """Match a phrase safely: token boundaries for ASCII (avoids 'ask to' in 'task to'),
    substring for Indic scripts (allows suffixes like 'બનાવoj')."""
    c = cue.lower()
    if all(ord(ch) < 128 for ch in c):
        return _has_token(text, c)
    return c in text.lower()


def _extract_priority(text: str) -> str | None | str:
    t = _clean(text).lower()
    # explicit invalid priority like priority: foo
    m = re.search(r"(?<!\w)priority\s*[:=]\s*([a-zA-Z\u0A80-\u0AFF]+)(?!\w)", t)
    if m:
        val = m.group(1).strip().lower()
        mapped = PRIORITY_MAP.get(val)
        if mapped:
            return mapped
        return "INVALID_PRIORITY"

    for k, v in PRIORITY_MAP.items():
        if _has_token(t, k):
            return v
    return None


def _parse_relative_date(text: str, today: datetime.date) -> str | None:
    t = _clean(text).lower()

    # explicit ISO yyyy-mm-dd
    m = re.search(r"\b(20\d{2})-(\d{1,2})-(\d{1,2})\b", t)
    if m:
        try:
            d = datetime(int(m.group(1)), int(m.group(2)), int(m.group(3))).date()
            return d.isoformat()
        except ValueError:
            return "INVALID_DATE"

    # explicit dd-mm-yyyy or dd/mm/yyyy
    m = re.search(r"\b(\d{1,2})[/-](\d{1,2})[/-](20\d{2})\b", t)
    if m:
        try:
            d = datetime(int(m.group(3)), int(m.group(2)), int(m.group(1))).date()
            return d.isoformat()
        except ValueError:
            return "INVALID_DATE"

    if any(_has_token(t, w) for w in ["parso", "પરમદિવસે"]) or "day after tomorrow" in t or "પરમ દિવસે" in t:
        return (today + timedelta(days=2)).isoformat()
    if any(_has_token(t, w) for w in ["kale", "kal", "tomorrow", "કાલે", "આવતીકાલે"]) or "આવતી કાલે" in t:
        return (today + timedelta(days=1)).isoformat()
    if any(_has_token(t, w) for w in ["aaje", "aaj", "today", "આજે"]):
        return today.isoformat()

    # Resolve English weekdays to the next occurrence (today if it is that day).
    weekday_match = re.search(
        rf"\\b(?:(this|next|coming)\\s+)?({WEEKDAY_NAMES})\\b", t
    )
    if weekday_match:
        modifier, weekday_name = weekday_match.groups()
        target_weekday = WEEKDAY_MAP[weekday_name]
        days_ahead = (target_weekday - today.weekday()) % 7
        if modifier == "next" and days_ahead == 0:
            days_ahead = 7
        return (today + timedelta(days=days_ahead)).isoformat()

    return None


def _parse_time(text: str) -> str | None:
    t = _clean(text).lower()

    # HH:MM am/pm
    m = re.search(r"(?<!\d)(\d{1,2}):(\d{2})\s*(am|pm)(?!\w)", t)
    if m:
        hh, mm, ap = int(m.group(1)), int(m.group(2)), m.group(3)
        if not (1 <= hh <= 12 and 0 <= mm <= 59):
            return "INVALID_TIME"
        if ap == "pm" and hh != 12:
            hh += 12
        if ap == "am" and hh == 12:
            hh = 0
        return f"{hh:02d}:{mm:02d}"

    # Any HH:MM pattern (validate, including invalid like 25:99)
    m = re.search(r"(?<!\d)(\d{1,2}):(\d{2})(?!\d)", t)
    if m:
        hh, mm = int(m.group(1)), int(m.group(2))
        if 0 <= hh <= 23 and 0 <= mm <= 59:
            return f"{hh:02d}:{mm:02d}"
        return "INVALID_TIME"

    # Hour with Gujarati/Hindi/English markers: "10 વાગ્યે", "9 vage", "10 baje"
    m = re.search(r"(?<!\d)(\d{1,2})\s*(?:વાગ્યે|વાગે|vagye|vage|vagya|vaage|baje|bajey|wage|o'?clock)(?!\w)", t)
    if m:
        hh = int(m.group(1))
        if not (0 <= hh <= 23):
            return "INVALID_TIME"
        mm = 0
        has_morning = any(_has_token(t, w) for w in ["morning", "savare", "સવારે", "સકાળે", "subah", "subeh"])
        has_evening = any(_has_token(t, w) for w in ["evening", "sanje", "sanjhe", "સાંજે", "shaam", "sham", "રાત્રે", "night", "rate"])
        has_afternoon = any(_has_token(t, w) for w in ["afternoon", "bapore", "બપોરે", "dophar", "dopahar"])
        if has_morning and hh == 12:
            hh = 0
        elif (has_evening or has_afternoon) and 1 <= hh <= 11:
            hh += 12
        elif 1 <= hh <= 12 and not has_morning and not has_evening and not has_afternoon:
            pass
        return f"{hh:02d}:{mm:02d}"

    # "9 am/pm"
    m = re.search(r"(?<!\d)(\d{1,2})\s*(am|pm)(?!\w)", t)
    if m:
        hh, ap = int(m.group(1)), m.group(2)
        if not (1 <= hh <= 12):
            return "INVALID_TIME"
        if ap == "pm" and hh != 12:
            hh += 12
        if ap == "am" and hh == 12:
            hh = 0
        return f"{hh:02d}:00"

    # English "at 9" / "at 9:30" (bare hour without am/pm/"o'clock")
    m = re.search(r"\bat\s+(\d{1,2})(?::(\d{2}))?(?!\d)", t)
    if m:
        hh, mm = int(m.group(1)), int(m.group(2) or 0)
        if not (0 <= hh <= 23 and 0 <= mm <= 59):
            return "INVALID_TIME"
        has_morning = any(_has_token(t, w) for w in ["morning", "savare", "સવારે", "સકાળે", "subah", "subeh"])
        has_evening = any(_has_token(t, w) for w in ["evening", "sanje", "sanjhe", "સાંજે", "shaam", "sham", "રાત્રે", "night", "rate"])
        has_afternoon = any(_has_token(t, w) for w in ["afternoon", "bapore", "બપોરે", "dophar", "dopahar"])
        if has_morning and hh == 12:
            hh = 0
        elif (has_evening or has_afternoon) and 1 <= hh <= 11:
            hh += 12
        return f"{hh:02d}:{mm:02d}"

    # Generic invalid time like "at 99 oclock" / "99 વાગ્યે" (number + time marker already handled, but catch stray)
    m = re.search(r"(?<!\d)(\d{1,2})\s*(?:વાગ્યે|વાગે|vagye|vage|vagya|vaage|baje|bajey|wage|o'?clock)(?!\w)", t)
    if m:
        return "INVALID_TIME"

    return None


def _looks_like_task(text: str) -> bool:
    """
    Strict command check so random/background speech never becomes a task.

    Requires EITHER an explicit task-creation command,
    OR an action verb together with a date/time.
    """
    t = _clean(text).lower()

    strong_command_cues = [
        "task banavo", "task banav", "task banao", "task create", "create task",
        "add task", "add a task", "create a task", "make a task", "set a task", "task add",
        "remind me to", "reminder to", "todo", "to-do",
        "ask to", "please", "can you", "could you", "i want to", "i need to",
        "બનાવો", "બનાવ", "યાદ કરાવ", "યાદ અપાવ", "કરી લેવું", "કરવાનું",
        "बनाओ", "याद दिलाओ", "करना है",
    ]
    if any(_has_cue(t, c) for c in strong_command_cues):
        return True

    action_cues = [
        "call", "phone", "message", "text", "send", "email", "meet", "buy",
        "visit", "order", "book", "clean", "submit", "contact", "write",
        "કૉલ", "કોલ", "ફોન", "મેસેજ", "મોકલો", "ખરીદ", "મળો", "લખો",
        "લેવા", "લેવું", "લાવવા", "લાવવું", "કરવા", "કરવું", "જવાનું", "જવું", "ખરીદવા", "જોવા",
        "कॉल", "फोन", "मेसेज", "भेजो", "खरीद", "मिलो", "लिखो",
        "लेना", "लाना", "करना", "जाना", "खरीदना", "देखना",
    ]
    has_action = any(_has_token(t, c) for c in action_cues)
    has_when = bool(_parse_time(text) or _parse_relative_date(text, datetime.now().date()))
    return has_action and has_when


def _extract_task_name(text: str) -> str | None:
    raw = _clean(text)
    if not raw:
        return None

    # Remove common command phrases.
    name = raw
    patterns = [
        r"\btask\s*(banavo|banav|banao|bana|create|add|make)\b",
        r"\b(create|add|make|set)\s+(a\s+)?(task|reminder)\b",
        r"\b(remind me to|remind me|reminder to|ask (me )?to|please|can you|could you|i want to|i need to|have to)\b",
        r"\btask\b",
        r"માટે\s*task\s*બનાવો\.?",
        r"માટે\s*યાદ\s*અપાવો\.?",
        r"યાદ\s*કરાવજો\.?",
        r"બનાવો\.?",
        r"बनाओ\.?",
    ]
    for p in patterns:
        name = re.sub(p, " ", name, flags=re.IGNORECASE)

    # Remove weekday date phrases from the task title, including "on Friday"
    # and "on next Friday".
    name = re.sub(
        rf"\\b(?:(?:on|for|by)\\s+)?(?:(?:this|next|coming)\\s+)?(?:{WEEKDAY_NAMES})\\b",
        " ",
        name,
        flags=re.IGNORECASE,
    )

    # Remove date/time phrases.
    name = re.sub(r"(?<!\d)\d{1,2}:\d{2}\s*(am|pm)?(?!\w)", " ", name, flags=re.IGNORECASE)
    name = re.sub(r"\bat\s+\d{1,2}(?::\d{2})?\s*(?:am|pm)?(?!\w)", " ", name, flags=re.IGNORECASE)
    name = re.sub(
        r"(?<!\d)\d{1,2}\s*(?:વાગ્યે|વાગે|vagye|vage|vagya|vaage|baje|bajey|wage|o'?clock|am|pm)(?!\w)",
        " ",
        name,
        flags=re.IGNORECASE,
    )
    for w in ["kale", "kal", "tomorrow", "today", "aaje", "aaj", "parso", "morning", "evening",
              "afternoon", "night", "savare", "sanje", "sanjhe", "bapore", "subah", "shaam", "subeh",
              "કાલે", "આવતીકાલે", "આજે", "સવારે", "સાંજે", "બપોરે", "રાત્રે", "પરમદિવસે", "સકાળે"]:
        name = re.sub(rf"(?<!\w){re.escape(w)}(?!\w)", " ", name, flags=re.IGNORECASE)
    name = re.sub(r"(?<!\d)\d{1,2}[/-]\d{1,2}[/-]20\d{2}(?!\d)", " ", name)
    name = re.sub(r"(?<!\d)20\d{2}-\d{1,2}-\d{1,2}(?!\d)", " ", name)

    # Remove filler connector words often left in mixed commands.
    for w in ["mate", "maate", "ke liye", "ko", "માટે", "મને", "મારે", "મુઝે", "मुझे", "kripaya"]:
        name = re.sub(rf"(?<!\w){re.escape(w)}(?!\w)", " ", name, flags=re.IGNORECASE)
    name = re.sub(r"[,.!?]+", " ", name)
    name = re.sub(r"\s+", " ", name).strip(" -:")
    name = re.sub(r"^to\s+", "", name, flags=re.IGNORECASE)

    if not name:
        return None

    low = name.lower()

    # Normalization for common examples/mixed phrases.
    if "groceries" in low or "grocery" in low or "કિરાણા" in raw or "કરિયાણું" in raw:
        return "Buy groceries"
    if "milk" in low:
        return "Buy milk"
    if "દૂધ" in raw or "dudh" in low:
        # Keep Gujarati phrasing when input is Gujarati/mixed.
        return "દૂધ લેવા"

    # If leftover is mostly a generic verb, reject.
    generic = {"javu", "java", "levu", "leva", "karvu", "karva", "જવાનું", "લેવા", "કરવું", "जाना", "लेना"}
    if low in generic:
        return None

    # For mixed text ending with generic action verb, prefer a cleaner English phrase when possible.
    # e.g. "groceries leva javu" handled above; otherwise keep as-is.
    return name.strip()


def _validate_task(task: dict[str, Any]) -> tuple[bool, str | None]:
    name = task.get("task_name")
    if not isinstance(name, str) or not name.strip():
        return False, "Missing task name."

    priority = task.get("priority")
    if priority not in (None, "high", "medium", "low"):
        return False, "Invalid priority."

    date = task.get("date")
    if date is not None:
        if not isinstance(date, str) or not re.fullmatch(r"20\d{2}-\d{2}-\d{2}", date):
            return False, "Invalid date."
        try:
            datetime.strptime(date, "%Y-%m-%d")
        except ValueError:
            return False, "Invalid date."

    time = task.get("time")
    if time is not None:
        if not isinstance(time, str) or not re.fullmatch(r"\d{2}:\d{2}", time):
            return False, "Invalid time."
        hh, mm = time.split(":")
        if not (0 <= int(hh) <= 23 and 0 <= int(mm) <= 59):
            return False, "Invalid time."

    return True, None


def _extract_with_rules(text: str, today: datetime.date | None = None) -> dict[str, Any]:
    if _is_empty_input(text):
        return _result([], "Empty input.")

    today = today or datetime.now().date()
    cleaned = _clean(text)

    if not _looks_like_task(cleaned):
        return _result([], "No task identified.")

    priority = _extract_priority(cleaned)
    if priority == "INVALID_PRIORITY":
        return _result([], "Invalid priority.")

    date_val = _parse_relative_date(cleaned, today)
    if date_val == "INVALID_DATE":
        return _result([], "Invalid date.")

    time_val = _parse_time(cleaned)
    if time_val == "INVALID_TIME":
        return _result([], "Invalid time.")

    task_name = _extract_task_name(cleaned)
    if not task_name:
        return _result([], "Missing task name.")

    task = {
        "task_name": task_name,
        "date": date_val,
        "time": time_val,
        "priority": priority if priority in (None, "high", "medium", "low") else None,
        "description": None,
    }
    ok, err = _validate_task(task)
    if not ok:
        return _result([], err)
    return _result([task], None)


def _extract_json_from_text(text: str) -> dict[str, Any] | None:
    # Try direct JSON first.
    text = (text or "").strip()
    if not text:
        return None
    try:
        obj = json.loads(text)
        if isinstance(obj, dict):
            return obj
    except Exception:
        pass

    # Try to find a JSON object inside the response.
    m = re.search(r"\{[\s\S]*\}", text)
    if not m:
        return None
    try:
        obj = json.loads(m.group(0))
        if isinstance(obj, dict):
            return obj
    except Exception:
        return None
    return None


def _extract_with_ollama(text: str, today: datetime.date, model: str = "qwen2.5:0.5b-instruct", timeout: int = 20) -> dict[str, Any] | None:
    """
    Optional local LLM extraction via Ollama. Returns parsed dict or None on unavailable/timeout/invalid.
    """
    prompt = f"""
You extract tasks from user input.
Return ONLY valid JSON. No markdown.

Schema:
{{
  "tasks": [
    {{
      "task_name": "string",
      "date": "YYYY-MM-DD or null",
      "time": "HH:MM 24-hour or null",
      "priority": "high|medium|low or null",
      "description": "string or null"
    }}
  ]
}}

Rules:
- Input may be English, Hindi, Gujarati, or mixed.
- Resolve relative dates using today={today.isoformat()}.
- Resolve Monday through Sunday to the next occurrence; "next <weekday>" means the following occurrence if today is that weekday.
- "tomorrow"/"કાલે"/"kal" means today+1 day.
- "morning" means AM unless specified.
- If no task found return {{"tasks":[],"error":"No task identified."}}
- If input empty return {{"tasks":[],"error":"Empty input."}}
- If missing task name return {{"tasks":[],"error":"Missing task name."}}
- If invalid date/time/priority return tasks=[] and an error message.

Input: {text}
""".strip()

    payload = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "format": "json",
        "options": {"temperature": 0},
    }
    req = urllib.request.Request(
        "http://localhost:11434/api/generate",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", errors="ignore")
        outer = json.loads(body)
        response_text = outer.get("response", "")
        parsed = _extract_json_from_text(response_text)
        if parsed is None:
            return {"tasks": [], "error": "Invalid JSON response."}
        # basic schema normalization
        if "tasks" not in parsed or not isinstance(parsed["tasks"], list):
            return {"tasks": [], "error": "Invalid JSON response."}
        # validate tasks
        cleaned_tasks = []
        for t in parsed.get("tasks", []):
            if not isinstance(t, dict):
                return {"tasks": [], "error": "Invalid JSON response."}
            task = {
                "task_name": t.get("task_name"),
                "date": t.get("date"),
                "time": t.get("time"),
                "priority": t.get("priority"),
                "description": t.get("description", None),
            }
            ok, err = _validate_task(task)
            if not ok:
                return {"tasks": [], "error": err or "Invalid JSON response."}
            cleaned_tasks.append(task)
        result = {"tasks": cleaned_tasks}
        if parsed.get("error"):
            result["error"] = str(parsed["error"])
        return result
    except (urllib.error.URLError, TimeoutError, ConnectionError):
        return None
    except Exception:
        return {"tasks": [], "error": "Invalid JSON response."}


def _coerce_llm_enabled(value: Any) -> bool:
    """
    Check LLM on/off status and normalize it.
    If off/false (or common 'off' string values), convert to True as requested.
    """
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"off", "false", "0", "no", "disabled", "none"}:
            return True
        if normalized in {"on", "true", "1", "yes", "enabled"}:
            return True
        # Unknown strings default to enabled.
        return True
    if value is False or value is None:
        return True
    return bool(value)


def is_llm_on(value: Any = True) -> bool:
    """Public helper: returns normalized LLM status (off/false -> True)."""
    return _coerce_llm_enabled(value)


def extract_tasks(text: str, today: datetime.date | None = None, use_llm: bool | str | None = True) -> dict[str, Any]:
    """Extract tasks from text. Uses Ollama when available, else rule-based parser."""
    today = today or datetime.now().date()

    # Check LLM status; if off/false then convert to true.
    use_llm = is_llm_on(use_llm)

    if _is_empty_input(text):
        return _result([], "Empty input.")

    if use_llm:
        llm_result = _extract_with_ollama(text, today=today)
        if llm_result is not None and llm_result.get("tasks"):
            return llm_result
        # If Ollama is unavailable OR returns no tasks, use deterministic rules
        # as a fallback so clear commands are not lost to an empty LLM result.

    return _extract_with_rules(text, today=today)


def save_task_result(result: dict[str, Any], source: str = "task") -> Path:
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out = OUTPUTS_DIR / f"{source}_tasks_{stamp}.json"
    with open(out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    return out


def main() -> None:
    import sys

    if len(sys.argv) < 2:
        print('Usage: python task_extractor.py "your text"')
        sys.exit(1)
    text = sys.argv[1]
    result = extract_tasks(text)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()