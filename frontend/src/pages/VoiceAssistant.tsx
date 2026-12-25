import { useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  Loader2,
  Mic,
  RefreshCw,
  Square,
  Wand2,
} from "lucide-react";
import { AudioRecorder } from "../lib/audioRecorder";
import { createTasksFromText, transcribeAudio } from "../lib/api";
import type { Task } from "../types";

type Status = "idle" | "recording" | "transcribing" | "review" | "creating" | "done";

const LANGUAGES = [
  { value: "auto", label: "Auto" },
  { value: "en", label: "English" },
  { value: "hi", label: "Hindi" },
  { value: "gu", label: "Gujarati" },
];

function formatTimer(seconds: number): string {
  const m = String(Math.floor(seconds / 60)).padStart(2, "0");
  const s = String(seconds % 60).padStart(2, "0");
  return `${m}:${s}`;
}

export default function VoiceAssistant() {
  const [status, setStatus] = useState<Status>("idle");
  const [seconds, setSeconds] = useState(0);
  const [level, setLevel] = useState(0);
  const [language, setLanguage] = useState("auto");
  const [editableText, setEditableText] = useState("");
  const [warning, setWarning] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [createdTasks, setCreatedTasks] = useState<Task[]>([]);
  const [createError, setCreateError] = useState<string | null>(null);

  const recorderRef = useRef<AudioRecorder | null>(null);
  const timerRef = useRef<number | null>(null);

  const clearTimer = () => {
    if (timerRef.current !== null) {
      window.clearInterval(timerRef.current);
      timerRef.current = null;
    }
  };

  useEffect(() => {
    return () => {
      clearTimer();
      recorderRef.current?.cancel();
      recorderRef.current = null;
    };
  }, []);

  const startRecording = async () => {
    if (recorderRef.current?.isRecording) return;
    setError(null);
    setWarning(null);
    setCreateError(null);
    setCreatedTasks([]);
    setEditableText("");
    setSeconds(0);
    setLevel(0);

    const recorder = new AudioRecorder();
    recorder.onLevel = (value) => setLevel(Math.min(1, value * 4));
    recorderRef.current = recorder;

    try {
      await recorder.start();
      setStatus("recording");
      clearTimer();
      timerRef.current = window.setInterval(() => {
        setSeconds((prev) => prev + 1);
      }, 1000);
    } catch (err) {
      recorderRef.current = null;
      setError(err instanceof Error ? err.message : "Could not start recording.");
      setStatus("idle");
    }
  };

  const stopRecording = async () => {
    clearTimer();
    const recorder = recorderRef.current;
    recorderRef.current = null;
    if (!recorder) return;

    let audio: Blob;
    try {
      audio = recorder.stop();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not stop recording.");
      setStatus("idle");
      return;
    }

    setStatus("transcribing");
    try {
      const result = await transcribeAudio(audio, language);
      if (!result.reliable) {
        setWarning(result.reason || "Transcription was uncertain. Please try again.");
        setEditableText("");
        setStatus("review");
        return;
      }
      setEditableText(result.text);
      setStatus("review");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Transcription failed.");
      setStatus("idle");
    }
  };

  const handleOrbClick = () => {
    if (status === "recording") {
      void stopRecording();
    } else if (status === "idle" || status === "review" || status === "done") {
      void startRecording();
    }
  };

  const handleCreateTasks = async () => {
    const text = editableText.trim();
    if (!text) return;
    setError(null);
    setCreateError(null);
    setStatus("creating");
    try {
      const result = await createTasksFromText(text);
      setCreatedTasks(result.tasks);
      if (result.count > 0) {
        setStatus("done");
      } else {
        setCreateError(result.error || "No task identified in this text.");
        setStatus("review");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create tasks.");
      setStatus("review");
    }
  };

  const isBusy = status === "transcribing" || status === "creating";
  const isRecording = status === "recording";
  const orbScale = isRecording ? 1 + level * 0.18 : 1;

  const statusLine = (() => {
    switch (status) {
      case "recording":
        return `Recording… ${formatTimer(seconds)} — tap to stop`;
      case "transcribing":
        return "Transcribing with Gemini Transcribe 1…";
      case "creating":
        return "Creating tasks…";
      case "review":
        return "Review the recognized speech before creating tasks";
      case "done":
        return "Task created successfully.";
      default:
        return "Tap the microphone to speak";
    }
  })();

  return (
    <div className="space-y-8">
      <header className="flex items-center justify-between gap-3">
        <div>
          <h1 className="text-3xl font-bold tracking-tight text-white">Voice Assistant</h1>
          <p className="mt-1 text-sm text-zinc-400">Speak naturally, then review before saving.</p>
        </div>
        <label className="text-xs text-zinc-400">
          <span className="sr-only">Language hint</span>
          <select
            value={language}
            onChange={(e) => setLanguage(e.target.value)}
            disabled={isBusy || isRecording}
            className="rounded-xl border border-white/10 bg-surface px-3 py-2 text-xs text-zinc-100 outline-none focus:border-violet-glow/60 disabled:opacity-50"
          >
            {LANGUAGES.map((item) => (
              <option key={item.value} value={item.value}>
                {item.label}
              </option>
            ))}
          </select>
        </label>
      </header>

      <div className="flex min-h-[320px] flex-col items-center justify-center gap-6">
        <div className="relative flex h-52 w-52 items-center justify-center">
          {(isRecording || isBusy) && (
            <>
              <span className="absolute inset-0 rounded-full border border-violet-glow/50 animate-pulse-ring" />
              <span
                className="absolute inset-0 rounded-full border border-violet-glow/40 animate-pulse-ring"
                style={{ animationDelay: "0.8s" }}
              />
            </>
          )}
          <div
            className="relative flex h-40 w-40 items-center justify-center rounded-full bg-gradient-to-br from-violet-glow via-violet-deep to-indigo-700 shadow-glow-lg transition-transform duration-150"
            style={{ transform: `scale(${orbScale})` }}
          >
            <button
              type="button"
              onClick={handleOrbClick}
              disabled={isBusy}
              aria-label={isRecording ? "Stop recording" : "Start recording"}
              className="flex h-28 w-28 items-center justify-center rounded-full bg-ink/35 text-white backdrop-blur-sm transition hover:bg-ink/20 disabled:cursor-wait"
            >
              {isBusy ? (
                <Loader2 className="h-10 w-10 animate-spin" />
              ) : isRecording ? (
                <Square className="h-9 w-9 fill-white" />
              ) : (
                <Mic className="h-11 w-11" />
              )}
            </button>
          </div>
        </div>

        <p className="text-center text-sm font-medium text-zinc-200">{statusLine}</p>

        {status === "review" || status === "done" ? (
          <button
            type="button"
            onClick={() => void startRecording()}
            className="inline-flex items-center gap-2 rounded-xl border border-white/10 bg-surface px-4 py-2 text-xs font-medium text-zinc-200 hover:border-violet-glow/50"
          >
            <RefreshCw className="h-3.5 w-3.5" /> Record again
          </button>
        ) : null}
      </div>

      {error && (
        <div
          role="alert"
          className="flex items-start gap-2 rounded-2xl border border-red-500/30 bg-red-500/10 p-4 text-sm text-red-200"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {warning && (
        <div
          role="status"
          className="flex items-start gap-2 rounded-2xl border border-amber-500/30 bg-amber-500/10 p-4 text-sm text-amber-200"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
          <span><strong>Uncertain audio:</strong> {warning}</span>
        </div>
      )}

      {(status === "review" || status === "creating") && (
        <section className="glass-card space-y-4 p-5">
          <h2 className="section-title">Recognized Speech</h2>
          <textarea
            value={editableText}
            onChange={(e) => setEditableText(e.target.value)}
            rows={4}
            disabled={status === "creating"}
            placeholder="Recognized text will appear here. You can edit it before creating tasks."
            className="w-full resize-none rounded-xl border border-white/10 bg-ink/60 p-3 text-sm text-zinc-100 outline-none placeholder:text-zinc-500 focus:border-violet-glow/60 disabled:opacity-50"
          />
          {createError && (
            <p className="text-sm text-amber-300">{createError}</p>
          )}
          <div className="flex justify-end">
            <button
              type="button"
              onClick={() => void handleCreateTasks()}
              disabled={!editableText.trim() || status === "creating"}
              className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-violet-glow to-violet-deep px-5 py-2.5 text-sm font-semibold text-white shadow-glow transition hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {status === "creating" ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Wand2 className="h-4 w-4" />
              )}
              Create Tasks
            </button>
          </div>
        </section>
      )}

      {status === "done" && (
        <section className="glass-card space-y-3 border-emerald-500/20 p-5">
          <h2 className="inline-flex items-center gap-2 text-base font-semibold text-emerald-300">
            <CheckCircle2 className="h-5 w-5" /> Task successfully created.
          </h2>
          <ul className="space-y-2">
            {createdTasks.map((task) => (
              <li
                key={task.id}
                className="rounded-xl border border-white/10 bg-ink/50 p-3 text-sm"
              >
                <p className="font-medium text-white">{task.task_name}</p>
                <p className="mt-1 text-xs text-zinc-400">
                  {task.date || "No date"} {task.time ? `· ${task.time}` : ""} · {task.status}
                </p>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
