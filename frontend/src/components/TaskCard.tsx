import { useState } from "react";
import {
  Calendar,
  CheckCircle2,
  Clock,
  Circle,
  Loader2,
  Trash2,
} from "lucide-react";
import type { Task, TaskStatus } from "../types";

interface TaskCardProps {
  task: Task;
  busy?: boolean;
  onToggleStatus?: (task: Task, nextStatus: TaskStatus) => void;
  onDelete?: (task: Task) => void;
}

function formatDate(value: string | null): string {
  if (!value) return "No date";
  const parsed = new Date(`${value}T00:00:00`);
  if (Number.isNaN(parsed.getTime())) return value;
  return parsed.toLocaleDateString(undefined, {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

function formatTime(value: string | null): string {
  if (!value) return "No time";
  const [hourText, minuteText] = value.split(":");
  const hour = Number(hourText);
  const minute = Number(minuteText);
  if (Number.isNaN(hour) || Number.isNaN(minute)) return value;
  const suffix = hour >= 12 ? "PM" : "AM";
  const displayHour = hour % 12 || 12;
  return `${displayHour}:${String(minute).padStart(2, "0")} ${suffix}`;
}

export default function TaskCard({
  task,
  busy = false,
  onToggleStatus,
  onDelete,
}: TaskCardProps) {
  const [confirmDelete, setConfirmDelete] = useState(false);
  const isCompleted = task.status === "Completed";
  const nextStatus: TaskStatus = isCompleted ? "Upcoming" : "Completed";

  return (
    <article className="glass-card p-4 transition-colors hover:border-violet-glow/40">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0 space-y-1">
          <h3
            className={`font-semibold leading-snug ${
              isCompleted ? "text-zinc-400 line-through" : "text-white"
            }`}
          >
            {task.task_name}
          </h3>
          {task.description && (
            <p className="text-xs text-zinc-400">{task.description}</p>
          )}
        </div>

        <span
          className={`inline-flex shrink-0 items-center gap-1 rounded-full px-2.5 py-1 text-[11px] font-medium ${
            isCompleted
              ? "bg-emerald-500/15 text-emerald-300"
              : "bg-violet-glow/20 text-violet-200"
          }`}
        >
          {isCompleted ? (
            <CheckCircle2 className="h-3.5 w-3.5" />
          ) : (
            <Circle className="h-3.5 w-3.5" />
          )}
          {task.status}
        </span>
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2 text-xs text-zinc-400">
        <span className="inline-flex items-center gap-1.5">
          <Calendar className="h-3.5 w-3.5 text-violet-glow/80" />
          {formatDate(task.date)}
        </span>
        <span className="inline-flex items-center gap-1.5">
          <Clock className="h-3.5 w-3.5 text-violet-glow/80" />
          {formatTime(task.time)}
        </span>
        {task.priority && (
          <span className="rounded-md border border-white/10 bg-white/5 px-2 py-0.5 text-[11px] capitalize">
            {task.priority} priority
          </span>
        )}
      </div>

      {(onToggleStatus || onDelete) && (
        <div className="mt-3 flex flex-wrap items-center justify-end gap-2 border-t border-white/5 pt-3">
          {confirmDelete ? (
            <>
              <span className="mr-auto text-xs text-red-200">Delete this task?</span>
              <button
                type="button"
                disabled={busy}
                onClick={() => setConfirmDelete(false)}
                className="rounded-lg px-2.5 py-1.5 text-xs font-medium text-zinc-300 transition-colors hover:bg-white/10 disabled:opacity-50"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => onDelete?.(task)}
                className="inline-flex items-center gap-1.5 rounded-lg bg-red-500/20 px-2.5 py-1.5 text-xs font-medium text-red-200 transition-colors hover:bg-red-500/30 disabled:opacity-50"
              >
                {busy && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                Confirm Delete
              </button>
            </>
          ) : (
            <>
              {onToggleStatus && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => onToggleStatus(task, nextStatus)}
                  className="inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-medium text-violet-200 transition-colors hover:bg-violet-glow/15 disabled:opacity-50"
                >
                  {busy && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                  {isCompleted ? "Mark as Upcoming" : "Mark as Completed"}
                </button>
              )}
              {onDelete && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => setConfirmDelete(true)}
                  aria-label={`Delete ${task.task_name}`}
                  className="inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-medium text-zinc-400 transition-colors hover:bg-red-500/15 hover:text-red-300 disabled:opacity-50"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                  Delete
                </button>
              )}
            </>
          )}
        </div>
      )}
    </article>
  );
}
