import type { CreateTasksResponse, Task, TaskStatus, TranscribeResponse } from "../types";

// Only the backend URL lives in frontend config. Never put API keys here.
const API_BASE = (
  (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? "http://localhost:8000"
).replace(/\/+$/, "");

async function parseError(response: Response): Promise<string> {
  try {
    const body = (await response.json()) as { detail?: string };
    if (body.detail) return body.detail;
  } catch {
    // Ignore invalid error body.
  }
  return `Request failed (HTTP ${response.status})`;
}

export async function fetchTasks(params?: {
  date?: string;
  status?: string;
}): Promise<Task[]> {
  const query = new URLSearchParams();
  if (params?.date) query.set("date", params.date);
  if (params?.status) query.set("status", params.status);
  const qs = query.toString();

  let response: Response;
  try {
    response = await fetch(`${API_BASE}/api/tasks${qs ? `?${qs}` : ""}`);
  } catch {
    throw new Error(
      "Cannot reach the backend. Start it with: uvicorn backend.main:app --reload --port 8000",
    );
  }
  if (!response.ok) throw new Error(await parseError(response));

  const data = (await response.json()) as { tasks: Task[] };
  return data.tasks ?? [];
}

export async function updateTaskStatus(
  taskId: string,
  status: TaskStatus,
): Promise<Task> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}/api/tasks/${encodeURIComponent(taskId)}/status`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status }),
    });
  } catch {
    throw new Error("Cannot reach the backend to update task status.");
  }
  if (!response.ok) throw new Error(await parseError(response));
  return (await response.json()) as Task;
}

export async function deleteTask(taskId: string): Promise<void> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}/api/tasks/${encodeURIComponent(taskId)}`, {
      method: "DELETE",
    });
  } catch {
    throw new Error("Cannot reach the backend to delete the task.");
  }
  if (!response.ok) throw new Error(await parseError(response));
}

export async function transcribeAudio(
  audio: Blob,
  language?: string,
): Promise<TranscribeResponse> {
  const form = new FormData();
  form.append("file", audio, "recording.wav");
  if (language && language !== "auto") form.append("language", language);

  let response: Response;
  try {
    response = await fetch(`${API_BASE}/api/transcribe`, {
      method: "POST",
      body: form,
    });
  } catch {
    throw new Error("Cannot reach the backend for transcription. Is uvicorn running?");
  }
  if (!response.ok) throw new Error(await parseError(response));
  return (await response.json()) as TranscribeResponse;
}

export async function createTasksFromText(
  text: string,
): Promise<CreateTasksResponse> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}/api/tasks/extract-and-create`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text }),
    });
  } catch {
    throw new Error("Cannot reach the backend to create tasks.");
  }
  if (!response.ok) throw new Error(await parseError(response));
  return (await response.json()) as CreateTasksResponse;
}
