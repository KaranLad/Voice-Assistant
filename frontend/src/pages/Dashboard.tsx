import { useCallback, useEffect, useMemo, useState } from "react";
import { AlertCircle, RefreshCw, Sparkles } from "lucide-react";
import TaskCard from "../components/TaskCard";
import { deleteTask, fetchTasks, updateTaskStatus } from "../lib/api";
import type { Task, TaskStatus } from "../types";

function todayKey(): string {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, "0");
  const d = String(now.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

function greeting(): string {
  const hour = new Date().getHours();
  if (hour < 12) return "Good morning";
  if (hour < 17) return "Good afternoon";
  return "Good evening";
}

export default function Dashboard() {
  const [tasks, setTasks] = useState<Task[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [updatingId, setUpdatingId] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setTasks(await fetchTasks());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load tasks.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const handleToggleStatus = async (task: Task, nextStatus: TaskStatus) => {
    setUpdatingId(task.id);
    setError(null);
    try {
      const updated = await updateTaskStatus(task.id, nextStatus);
      setTasks((prev) => prev.map((t) => (t.id === updated.id ? updated : t)));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update task status.");
    } finally {
      setUpdatingId(null);
    }
  };

  const handleDelete = async (task: Task) => {
    setDeletingId(task.id);
    setError(null);
    try {
      await deleteTask(task.id);
      setTasks((prev) => prev.filter((t) => t.id !== task.id));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete task.");
    } finally {
      setDeletingId(null);
    }
  };

  const today = todayKey();
  const summary = useMemo(
    () => ({
      total: tasks.length,
      completed: tasks.filter((t) => t.status === "Completed").length,
      upcoming: tasks.filter((t) => t.status === "Upcoming").length,
    }),
    [tasks],
  );

  const todayTasks = useMemo(
    () => tasks.filter((t) => t.date === today),
    [tasks, today],
  );

  const upcomingTasks = useMemo(
    () =>
      tasks.filter(
        (t) => t.date !== null && t.date > today && t.status === "Upcoming",
      ),
    [tasks, today],
  );

  const otherTasks = useMemo(
    () =>
      tasks.filter(
        (t) =>
          t.date !== today && !(t.date !== null && t.date > today && t.status === "Upcoming"),
      ),
    [tasks, today],
  );

  return (
    <div className="space-y-8">
      <header className="space-y-3">
        <p className="inline-flex items-center gap-2 rounded-full border border-violet-glow/30 bg-violet-glow/10 px-3 py-1 text-xs font-medium text-violet-200">
          <Sparkles className="h-3.5 w-3.5" /> Voice Assistant
        </p>
        <h1 className="text-3xl font-bold tracking-tight text-white sm:text-4xl">
          {greeting()}
        </h1>
        <p className="text-sm text-zinc-400">
          {new Date().toLocaleDateString(undefined, {
            weekday: "long",
            day: "numeric",
            month: "long",
            year: "numeric",
          })}
        </p>
      </header>

      <section aria-label="Task summary" className="grid grid-cols-3 gap-3">
        {[
          { label: "Total", value: summary.total },
          { label: "Completed", value: summary.completed },
          { label: "Upcoming", value: summary.upcoming },
        ].map((item) => (
          <div key={item.label} className="glass-card p-3.5 text-center">
            <p className="text-xl font-bold text-white">{item.value}</p>
            <p className="text-[11px] uppercase tracking-wider text-zinc-400">
              {item.label}
            </p>
          </div>
        ))}
      </section>

      {error && (
        <div
          role="alert"
          className="flex items-center justify-between gap-3 rounded-2xl border border-red-500/30 bg-red-500/10 p-4 text-sm text-red-200"
        >
          <span className="inline-flex items-center gap-2">
            <AlertCircle className="h-4 w-4 shrink-0" /> {error}
          </span>
          <button
            type="button"
            onClick={() => void load()}
            className="inline-flex shrink-0 items-center gap-1.5 rounded-lg bg-white/10 px-3 py-1.5 text-xs font-medium hover:bg-white/20"
          >
            <RefreshCw className="h-3.5 w-3.5" /> Retry
          </button>
        </div>
      )}

      <section className="space-y-3">
        <h2 className="section-title">Today&apos;s Tasks</h2>
        {loading ? (
          <div className="glass-card p-5 text-sm text-zinc-400">Loading tasks…</div>
        ) : todayTasks.length ? (
          <div className="space-y-3">
            {todayTasks.map((task) => (
              <TaskCard
                key={task.id}
                task={task}
                busy={updatingId === task.id || deletingId === task.id}
                onToggleStatus={handleToggleStatus}
                onDelete={handleDelete}
              />
            ))}
          </div>
        ) : (
          <div className="glass-card p-5 text-sm text-zinc-400">
            No tasks scheduled for today.
          </div>
        )}
      </section>

      <section className="space-y-3">
        <h2 className="section-title">Upcoming Tasks</h2>
        {loading ? (
          <div className="glass-card p-5 text-sm text-zinc-400">Loading tasks…</div>
        ) : upcomingTasks.length ? (
          <div className="space-y-3">
            {upcomingTasks.map((task) => (
              <TaskCard
                key={task.id}
                task={task}
                busy={updatingId === task.id || deletingId === task.id}
                onToggleStatus={handleToggleStatus}
                onDelete={handleDelete}
              />
            ))}
          </div>
        ) : (
          <div className="glass-card p-5 text-sm text-zinc-400">
            No upcoming tasks yet.
          </div>
        )}
      </section>

      {!loading && otherTasks.length > 0 && (
        <section className="space-y-3">
          <h2 className="section-title">Other Tasks</h2>
          <div className="space-y-3">
            {otherTasks.map((task) => (
              <TaskCard
                key={task.id}
                task={task}
                busy={updatingId === task.id || deletingId === task.id}
                onToggleStatus={handleToggleStatus}
                onDelete={handleDelete}
              />
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
