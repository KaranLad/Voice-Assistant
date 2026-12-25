"""
Main entry point for the beginner voice assistant.

Supports:
- Text task extraction/intent handling (--text)
- Audio transcription via Gemini Transcribe-1 (--file / --latest), then task/intent handling

Gemini STT includes noise handling and hallucination filtering (see speech_to_text.py).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from intent_handler import handle_intent, make_summary, save_intent_result
from speech_to_text import DEFAULT_GEMINI_MODEL, transcribe_and_save
from task_extractor import extract_tasks, is_llm_on, save_task_result
from voice_recorder import get_latest_recording


def _fmt(value: Any) -> str:
    return "null" if value is None else str(value)


def print_task_summary(tasks: list[dict[str, Any]]) -> None:
    """Print the recommended 5-line summary for each completed task."""
    for t in tasks:
        print(f"Task Name: {_fmt(t.get('task_name'))}")
        print(f"Scheduled Date: {_fmt(t.get('date'))}")
        print(f"Scheduled Time: {_fmt(t.get('time'))}")
        print("Status: Completed")
        print("Confirmation Message: Task successfully completed.")


def print_usage() -> None:
    print(
        "Usage:\n"
        '  python main.py --text "..." --task-json      # extract task JSON from text\n'
        '  python main.py --text "..."                  # extract task and show summary\n'
        '  python main.py --text "..." --intent-mode    # simple intent handler (text)\n'
        "  python main.py --file recordings\\x.wav       # Gemini STT -> task summary\n"
        "  python main.py --latest                      # Gemini STT on latest recording\n"
        "  python main.py --latest --lang gu            # language hint (en/hi/gu/auto)\n"
        "  python main.py --latest --task-json         # also print task JSON\n"
        "  python main.py --latest --intent-mode        # Gemini STT -> intent handler\n"
        "  python main.py --latest --llm off            # LLM status checked (off/false -> on)\n"
    )


def process_audio(
    audio_path: str | Path,
    *,
    task_mode: bool = True,
    print_json: bool = False,
    language: str | None = None,
    model: str = DEFAULT_GEMINI_MODEL,
    llm_status: Any = True,
) -> int:
    audio_path = Path(audio_path).resolve()
    if not audio_path.exists():
        print(f"Error: audio file not found: {audio_path}")
        return 1

    transcript = transcribe_and_save(str(audio_path), model=model, language=language, quiet=False)
    text = (transcript.get("text") or "").strip()
    conf = transcript.get("confidence", {}) or {}

    # Never create task/intent from unreliable or hallucinated transcription.
    if not conf.get("reliable", False):
        reason = conf.get("reason") or transcript.get("hallucination", {}).get("reason") or "Uncertain transcription."
        print("Transcription uncertain — task NOT created.")
        print(f"Reason: {reason}")
        return 2

    if task_mode:
        # LLM status check: off/false -> converted to true inside extract_tasks/is_llm_on.
        normalized_llm = is_llm_on(llm_status)
        task_result = extract_tasks(text, use_llm=normalized_llm)
        task_json_path = save_task_result(task_result, source=Path(transcript.get("json_file", "transcript")).stem)
        final_record = {
            "audio_file": str(audio_path),
            "transcript_json": transcript.get("json_file"),
            "task_json": str(task_json_path),
            "text": text,
            "task_extraction": task_result,
            "llm_enabled": normalized_llm,
            "stt_model": model,
        }
        final_path = Path("outputs") / (Path(transcript.get("json_file", "transcript")).stem + "_final.json")
        final_path.parent.mkdir(parents=True, exist_ok=True)
        with open(final_path, "w", encoding="utf-8") as f:
            json.dump(final_record, f, ensure_ascii=False, indent=2)

        if task_result.get("tasks"):
            print_task_summary(task_result["tasks"])
        else:
            short = (text[:70] + "...") if len(text) > 70 else text
            line1 = f"Heard: \"{short}\"" if short else "Heard: (no speech detected)"
            line2 = f"Tasks: 0 | {task_result.get('error', 'No task identified.')}"
            print(line1)
            print(line2)
        if print_json:
            print(json.dumps(task_result, ensure_ascii=False, indent=2))
        return 0

    # Intent mode
    intent_result = handle_intent(text)
    intent_json_path = save_intent_result(intent_result, source_json=transcript.get("json_file"))
    final_record = {
        "audio_file": str(audio_path),
        "transcript_json": transcript.get("json_file"),
        "intent_json": str(intent_json_path),
        "text": text,
        "intent": intent_result.get("intent"),
        "task_result": intent_result.get("task_result"),
        "stt_model": model,
    }
    final_path = Path("outputs") / (Path(transcript.get("json_file", "transcript")).stem + "_final.json")
    final_path.parent.mkdir(parents=True, exist_ok=True)
    with open(final_path, "w", encoding="utf-8") as f:
        json.dump(final_record, f, ensure_ascii=False, indent=2)

    print(make_summary(transcript, intent_result))
    return 0


def main() -> None:
    task_mode = True
    text_input = None
    print_json = False
    audio_file = None
    use_latest = False
    language = None
    model = DEFAULT_GEMINI_MODEL
    llm_status: Any = True  # default ON; checked/normalized below

    args = sys.argv[1:]
    i = 0
    while i < len(args):
        arg = args[i]
        if arg == "--intent-mode":
            task_mode = False
        elif arg == "--task-json":
            task_mode = True
            print_json = True
        elif arg == "--text":
            if i + 1 >= len(args):
                print("Missing text after --text")
                print_usage()
                sys.exit(1)
            text_input = args[i + 1]
            i += 1
        elif arg in {"--file", "--audio"}:
            if i + 1 >= len(args):
                print("Missing audio file path after --file")
                print_usage()
                sys.exit(1)
            audio_file = args[i + 1]
            i += 1
        elif arg == "--latest":
            use_latest = True
        elif arg == "--lang":
            if i + 1 >= len(args):
                print("Missing language after --lang (en/hi/gu/auto)")
                print_usage()
                sys.exit(1)
            language = args[i + 1]
            i += 1
        elif arg == "--model":
            if i + 1 >= len(args):
                print("Missing model after --model")
                print_usage()
                sys.exit(1)
            model = args[i + 1]
            i += 1
        elif arg == "--llm":
            # Accepts on/off/true/false/1/0. Off/false will be converted to true by is_llm_on().
            if i + 1 >= len(args):
                print("Missing value after --llm (on/off/true/false)")
                print_usage()
                sys.exit(1)
            llm_status = args[i + 1]
            i += 1
        elif arg in {"-h", "--help"}:
            print_usage()
            return
        else:
            print(f"Unknown or unsupported argument: {arg}")
            print_usage()
            sys.exit(1)
        i += 1

    # Normalize/check LLM status (off/false -> true).
    llm_status = is_llm_on(llm_status)

    try:
        if text_input is not None:
            if task_mode:
                result = extract_tasks(text_input, use_llm=llm_status)
                save_task_result(result, source="text")
                if result.get("tasks"):
                    print_task_summary(result["tasks"])
                else:
                    short = (text_input[:70] + "...") if len(text_input) > 70 else text_input
                    print(f'Heard: "{short}"')
                    print(f"Tasks: 0 | {result.get('error', 'No task identified.')}")
                if print_json:
                    print(json.dumps(result, ensure_ascii=False, indent=2))
                raise SystemExit(0)

            transcript = {"text": text_input, "language": "unknown", "json_file": None}
            intent_result = handle_intent(text_input)
            intent_json_path = save_intent_result(intent_result, source_json=None)
            final_record = {
                "transcript_json": None,
                "intent_json": str(intent_json_path),
                "text": text_input,
                "intent": intent_result.get("intent"),
                "task_result": intent_result.get("task_result"),
            }
            final_path = Path("outputs") / "text_intent_final.json"
            final_path.parent.mkdir(parents=True, exist_ok=True)
            with open(final_path, "w", encoding="utf-8") as f:
                json.dump(final_record, f, ensure_ascii=False, indent=2)
            print(make_summary(transcript, intent_result))
            raise SystemExit(0)

        if use_latest:
            latest = get_latest_recording()
            if not latest:
                print("No recordings found in recordings/ folder.")
                raise SystemExit(1)
            raise SystemExit(
                process_audio(
                    latest,
                    task_mode=task_mode,
                    print_json=print_json,
                    language=language,
                    model=model,
                    llm_status=llm_status,
                )
            )

        if audio_file:
            raise SystemExit(
                process_audio(
                    audio_file,
                    task_mode=task_mode,
                    print_json=print_json,
                    language=language,
                    model=model,
                    llm_status=llm_status,
                )
            )

        print("No input provided. Use --text, --file, or --latest.")
        print_usage()
        raise SystemExit(1)

    except SystemExit:
        raise
    except KeyboardInterrupt:
        print("\nStopped.")
        sys.exit(1)
    except Exception as exc:
        print(f"Error: {exc}")
        sys.exit(1)


if __name__ == "__main__":
    main()
