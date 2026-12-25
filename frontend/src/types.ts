export type Screen = "home" | "voice" | "calendar";

export type TaskStatus = "Completed" | "Upcoming";

export interface Task {
  id: string;
  task_name: string;
  date: string | null;
  time: string | null;
  priority: string | null;
  description: string | null;
  status: TaskStatus;
  source_file: string | null;
  created_at: string | null;
}

export interface TranscribeResponse {
  text: string;
  reliable: boolean;
  reason: string | null;
  language_hint: string | null;
  model: string;
  audio_file: string;
  transcript_json: string | null;
  hallucination?: { detected: boolean; reason: string | null } | null;
  noise_handling?: Record<string, number> | null;
}

export interface CreateTasksResponse {
  tasks: Task[];
  count: number;
  error: string | null;
  task_json: string | null;
}
