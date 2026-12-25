# Voice Assistant (Beginner) - Project Overview

## 1) Project goal
This project is a beginner-level voice assistant that:
- Records voice from a microphone (laptop mic or Bluetooth mic) — either from Python or from the browser.
- Saves recordings as `.wav` files (16 kHz, mono, PCM_16).
- Transcribes audio using **Gemini Transcribe-1** (Gemini API).
- Handles noisy/weak audio and filters hallucinated/garbage transcripts.
- Extracts task(s) from text (English/Hindi/Gujarati/mixed) into a JSON schema.
- Detects simple intents (rule-based) for basic commands.
- Displays real tasks in a dark/purple React UI: Dashboard, Voice Assistant, and Calendar.

Note: Faster-Whisper has been removed and replaced with Gemini-based STT (`speech_to_text.py`).

## 2) Project structure

```text
.
├── .env                     # Local secrets only (GEMINI_API_KEY, MYSQL_PASSWORD)
├── requirements.txt         # Python dependencies
├── main.py                  # CLI entry point (text / audio processing)
├── voice_recorder.py        # Local Python microphone recorder + playback
├── speech_to_text.py        # Gemini Transcribe-1 STT + noise/hallucination handling
├── task_extractor.py        # Task extraction to JSON schema (+ optional Ollama)
├── intent_handler.py        # Simple rule-based intent detection
├── backend/
│   ├── main.py              # FastAPI app (REST API for the frontend)
│   ├── schemas.py           # Pydantic request/response models
│   └── task_store.py        # Reads outputs/*_tasks_*.json, persists data/tasks.json
├── frontend/                # React + TypeScript + Vite + Tailwind UI
│   ├── .env.example         # VITE_API_BASE_URL (no secrets)
│   └── src/
│       ├── App.tsx          # Screen switching (Home / Voice / Calendar)
│       ├── components/      # AppShell, BottomNav, TaskCard
│       ├── lib/             # api.ts, audioRecorder.ts
│       └── pages/           # Dashboard.tsx, VoiceAssistant.tsx, Calendar.tsx
├── data/tasks.json          # Unified task store used by the UI
├── recordings/              # Saved .wav recordings
├── transcripts/             # Gemini STT transcript JSON files
└── outputs/                 # Task/intent/final JSON files
```

## 3) Python CLI modules

| File | Purpose |
|---|---|
| `main.py` | CLI entry point. Text mode (`--text`) and audio mode (`--file` / `--latest`) for Gemini STT -> task extraction or intent handling. Saves JSON outputs and prints summaries. Does **not** auto-record. |
| `voice_recorder.py` | Records from the default input device at 16 kHz, mono, PCM_16 into `recordings/`. Starts on run, stops on Enter (with a short post-stop buffer). Supports `--list`, `--play-last`, `--play <file>`. Playback uses output device index 4 (`Headphones - Nirvana Ion ANC`). |
| `speech_to_text.py` | Gemini Transcribe-1 STT. Loads `.env` (`GEMINI_API_KEY` preferred, `GOOGLE_API_KEY` supported), preprocesses audio for noise, filters hallucinations, saves transcript JSON in `transcripts/`. |
| `task_extractor.py` | Extracts tasks into the required JSON schema for English/Hindi/Gujarati/mixed text. Includes optional Ollama LLM fallback and LLM status normalization (`off`/`false`/`0`/`no` -> treated as on). |
| `intent_handler.py` | Beginner intent logic used with `--intent-mode` (time/date/note/search/open/greeting), saves intent JSON in `outputs/`. |

### CLI data flow
1. Record audio: `python voice_recorder.py` -> `recordings/recording_YYYYMMDD_HHMMSS.wav`.
2. Transcribe + extract: `python main.py --latest --lang en` (or `--file ...`).
3. If transcription is unreliable/hallucinated, the CLI prints `Transcription uncertain — task NOT created.` and stops.
4. Otherwise, task/intent/final JSON files are saved in `outputs/`.

## 4) Web app (FastAPI + React)

### Backend API (`backend/main.py`)
| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/api/health` | Health check |
| `GET` | `/api/tasks` | Real tasks from `outputs/` + `data/tasks.json`; optional `?date=YYYY-MM-DD` and `?status=Completed\|Upcoming` |
| `PATCH` | `/api/tasks/{task_id}/status` | Update a task's status |
| `DELETE` | `/api/tasks/{task_id}` | Delete one task (remembered in `data/tasks.json` so it does not reappear from `outputs/`) |
| `POST` | `/api/transcribe` | Upload WAV (`multipart/form-data`, optional `language`, `model`) -> Gemini STT with noise/hallucination handling; returns text + `reliable` flag; does **not** create tasks |
| `POST` | `/api/tasks/extract-and-create` | Send reviewed text (`{"text": "..."}`) -> existing `task_extractor` -> saves JSON in `outputs/` and adds to `data/tasks.json` |

`backend/task_store.py` scans the real `outputs/*_tasks_*.json` files, assigns stable IDs, derives a default status (`Completed` if the scheduled date/time has passed, else `Upcoming`), and persists status changes and deleted task IDs (`deleted_ids`) in `data/tasks.json`. No fake/hardcoded tasks are used.

### Frontend screens
- **Dashboard (Home)**: greeting, summary counts, Today's Tasks, Upcoming Tasks, Other Tasks, status toggle, per-task Delete (with confirmation), loading/error/empty states.
- **Voice Assistant**: browser `getUserMedia` + Web Audio recording encoded as **16 kHz mono PCM_16 WAV**, glowing purple orb with pulse animation, language hint (Auto/English/Hindi/Gujarati), transcription via `/api/transcribe`, recognized-speech review/editing, and task creation via `/api/tasks/extract-and-create`. Handles mic permission, device, network, transcription, and no-task errors; uncertain transcriptions never auto-create tasks.
- **Calendar**: monthly grid with previous/next month buttons, Today shortcut, task indicator dots, purple selected date, selected-day task list from `/api/tasks?date=...`, and status toggles.

### Security
- API keys stay in `.env` on the backend only. Frontend code never contains `GEMINI_API_KEY`.
- `frontend/.env.example` documents only `VITE_API_BASE_URL` (default `http://localhost:8000`).
- CORS is restricted to local Vite dev/preview origins (`localhost` / `127.0.0.1` on ports `5173`, `4173`).

## 5) Task JSON schema
```json
{
  "tasks": [
    {
      "task_name": "string",
      "date": "YYYY-MM-DD or null",
      "time": "HH:MM or null",
      "priority": "high|medium|low or null",
      "description": "string or null"
    }
  ]
}
```

The UI adds `id`, `status` (`Completed` / `Upcoming`), `source_file`, and `created_at` on top of this schema.

## 6) Setup
1. Install Python dependencies:
   ```powershell
   pip install -r requirements.txt
   ```
2. Install frontend dependencies (Node.js/npm required):
   ```powershell
   cd frontend
   npm install
   ```
3. Set Gemini API key in `.env` (or environment variable):
   ```env
   GEMINI_API_KEY=your_real_key_here
   ```
4. (Optional) Create `frontend/.env` from `frontend/.env.example` if the backend runs on a different URL:
   ```env
   VITE_API_BASE_URL=http://localhost:8000
   ```
5. (Optional) Keep other local secrets in `.env` (e.g. `MYSQL_PASSWORD`).

## 7) How to run the web app

Terminal 1 (backend):
```powershell
cd "C:\Users\ladka\OneDrive\Documents\Default Project"
python -m uvicorn backend.main:app --reload --port 8000
```
(Or from the project root: `npm run backend`)

Terminal 2 (frontend):
```powershell
cd "C:\Users\ladka\OneDrive\Documents\Default Project\frontend"
npm run dev
```
(Or from the project root: `npm run dev` — the root `package.json` delegates to `frontend/`)

Open `http://localhost:5173`. Browser microphone access requires `http://localhost` or `https://`.

To build the frontend for production:
```powershell
npm run build
```
(Works from either the project root or `frontend/`)

## 8) How to run the Python CLI

Record voice (Step 1):
```powershell
python voice_recorder.py
```
Speak, then press **Enter** to stop.

Transcribe latest recording and create task (Step 2):
```powershell
python main.py --latest --lang en
```

Transcribe a specific recording:
```powershell
python main.py --file "recordings\recording_YYYYMMDD_HHMMSS.wav" --lang gu
```

Text-only task extraction (no STT/API needed):
```powershell
python main.py --text "remind me to call mom tomorrow 5 pm" --task-json
```

Intent mode:
```powershell
python main.py --text "what is the time" --intent-mode
```

## 9) Useful commands
- `python main.py --help`
- `python voice_recorder.py --help`
- `python voice_recorder.py --list`
- `python voice_recorder.py --play-last`
- `npm run build` (inside `frontend/`)

## 10) Notes / troubleshooting
- `python main.py` with no args shows usage because recording is not automatic in `main.py`.
- If Gemini STT fails, check `.env` has a valid `GEMINI_API_KEY` and that internet is available.
- If the UI shows "Cannot reach the backend", start uvicorn on port `8000` first.
- If the browser shows a microphone error, allow mic permission, close other apps using the mic, and use `http://localhost` or `https://`.
- If audio is silent/too quiet, fix Windows mic input settings and re-record (see `Input level: peak=..., rms=...` from the recorder).
- Keep `.env` private; do not commit or share secrets.
