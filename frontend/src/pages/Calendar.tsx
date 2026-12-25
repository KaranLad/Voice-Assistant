import { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertCircle,
  ChevronLeft,
  ChevronRight,
  Loader2,
  RefreshCw,
} from "lucide-react";
import TaskCard from "../components/TaskCard";
import { fetchTasks, updateTaskStatus } from "../lib/api";
import type { Task, TaskStatus } from "../types";

const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

function dateKey(year: number, monthIndex: number, day: number): string {
  return `${year}-${String(monthIndex + 1).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
}

function todayKey(): string {
  const now = new Date();
  return dateKey(now.getFullYear(), now.getMonth(), now.getDate());
}

function formatLongDate(key: string): string {
  const [y, m, d] = key.split("-").map(Number);
  const parsed = new Date(y, m - 1, d);
  if (Number.isNaN(parsed.getTime())) return key;
  return parsed.toLocaleDateString(undefined, {
    weekday: "long",
    day: "numeric",
    month: "long",
    year: "numeric",
  });
}

export default function Calendar() {
  const now = new Date();
  const [viewYear, setViewYear] = useState(now.getFullYear());
  const [viewMonth, setViewMonth] = useState(now.getMonth());
  const [selectedDate, setSelectedDate] = useState(todayKey());

  const [allTasks, setAllTasks] = useState<Task[]>([]);
  const [dayTasks, setDayTasks] = useState<Task[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [updatingId, setUpdatingId] = useState<string | null>(null);

  const load = useCallback(async (targetDate: string) => {
    setLoading(true);
    setError(null);
    try {
      const [all, filtered] = await Promise.all([
        fetchTasks(),
        fetchTasks({ date: targetDate }),
      ]);
      setAllTasks(all);
      setDayTasks(filtered);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load calendar tasks.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load(selectedDate);
  }, [load, selectedDate]);

  const handleToggleStatus = async (task: Task, nextStatus: TaskStatus) => {
    setUpdatingId(task.id);
    setError(null);
    try {
      const updated = await updateTaskStatus(task.id, nextStatus);
      setDayTasks((prev) => prev.map((t) => (t.id === updated.id ? updated : t)));
      setAllTasks((prev) => prev.map((t) => (t.id === updated.id ? updated : t)));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update task status.");
    } finally {
      setUpdatingId(null);
    }
  };

  const shiftMonth = (delta: number) => {
    const next = new Date(viewYear, viewMonth + delta, 1);
    setViewYear(next.getFullYear());
    setViewMonth(next.getMonth());
  };

  const goToday = () => {
    const current = new Date();
    setViewYear(current.getFullYear());
    setViewMonth(current.getMonth());
    setSelectedDate(todayKey());
    void load(todayKey());
  };

  const tasksByDate = useMemo(() => {
    const map = new Map<string, Task[]>();
    for (const task of allTasks) {
      if (!task.date) continue;
      const list = map.get(task.date) ?? [];
      list.push(task);
      map.set(task.date, list);
    }
    return map;
  }, [allTasks]);

  const monthLabel = new Date(viewYear, viewMonth, 1).toLocaleDateString(undefined, {
    month: "long",
    year: "numeric",
  });

  const firstWeekday = new Date(viewYear, viewMonth, 1).getDay();
  const daysInMonth = new Date(viewYear, viewMonth + 1, 0).getDate();
  const cells: (number | null)[] = [
    ...Array.from({ length: firstWeekday }, () => null),
    ...Array.from({ length: daysInMonth }, (_, i) => i + 1),
  ];
  const today = todayKey();

  return (
    <div className="space-y-8">
      <header className="space-y-2">
        <h1 className="text-3xl font-bold tracking-tight text-white">Calendar</h1>
        <p className="text-sm text-zinc-400">Select a day to view its tasks.</p>
      </header>

      <section className="glass-card space-y-4 p-4 sm:p-5" aria-label="Monthly calendar">
        <div className="flex items-center justify-between gap-2">
          <button
            type="button"
            onClick={() => shiftMonth(-1)}
            aria-label="Previous month"
            className="rounded-xl border border-white/10 bg-white/5 p-2 text-zinc-200 transition hover:border-violet-glow/50 hover:bg-violet-glow/10"
          >
            <ChevronLeft className="h-4 w-4" />
          </button>
          <h2 className="text-base font-semibold text-white">{monthLabel}</h2>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={goToday}
              className="rounded-xl border border-white/10 bg-white/5 px-2.5 py-1.5 text-xs font-medium text-zinc-300 transition hover:border-violet-glow/50 hover:text-white"
            >
              Today
            </button>
            <button
              type="button"
              onClick={() => shiftMonth(1)}
              aria-label="Next month"
              className="rounded-xl border border-white/10 bg-white/5 p-2 text-zinc-200 transition hover:border-violet-glow/50 hover:bg-violet-glow/10"
            >
              <ChevronRight className="h-4 w-4" />
            </button>
          </div>
        </div>

        <div className="grid grid-cols-7 gap-1 text-center text-[11px] font-medium uppercase tracking-wider text-zinc-500">
          {WEEKDAYS.map((day) => (
            <div key={day} className="py-1">
              {day}
            </div>
          ))}
        </div>

        <div className="grid grid-cols-7 gap-1.5">
          {cells.map((day, index) => {
            if (day === null) return <div key={`blank-${index}`} className="h-11" />;
            const key = dateKey(viewYear, viewMonth, day);
            const isSelected = key === selectedDate;
            const isToday = key === today;
            const dayCount = tasksByDate.get(key)?.length ?? 0;

            return (
              <button
                key={key}
                type="button"
                onClick={() => setSelectedDate(key)}
                aria-pressed={isSelected}
                aria-label={`${formatLongDate(key)}${dayCount ? `, ${dayCount} task${dayCount > 1 ? "s" : ""}` : ""}`}
                className={`relative flex h-11 flex-col items-center justify-center rounded-xl text-sm font-medium transition-all ${
                  isSelected
                    ? "bg-gradient-to-br from-violet-glow to-violet-deep text-white shadow-glow"
                    : isToday
                      ? "border border-violet-glow/60 bg-violet-glow/10 text-violet-200"
                      : "text-zinc-300 hover:bg-white/5 hover:text-white"
                }`}
              >
                <span>{day}</span>
                {dayCount > 0 && (
                  <span
                    className={`mt-0.5 h-1 w-1 rounded-full ${
                      isSelected ? "bg-white" : "bg-violet-glow"
                    }`}
                  />
                )}
              </button>
            );
          })}
        </div>
      </section>

      <section className="space-y-3">
        <div className="flex items-center justify-between gap-2">
          <h2 className="section-title">{formatLongDate(selectedDate)}</h2>
          {loading && <Loader2 className="h-4 w-4 animate-spin text-violet-glow" />}
        </div>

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
              onClick={() => void load(selectedDate)}
              className="inline-flex shrink-0 items-center gap-1.5 rounded-lg bg-white/10 px-3 py-1.5 text-xs font-medium hover:bg-white/20"
            >
              <RefreshCw className="h-3.5 w-3.5" /> Retry
            </button>
          </div>
        )}

        {loading ? (
          <div className="glass-card p-5 text-sm text-zinc-400">Loading tasks…</div>
        ) : dayTasks.length ? (
          <div className="space-y-3">
            {dayTasks.map((task) => (
              <TaskCard
                key={task.id}
                task={task}
                busy={updatingId === task.id}
                onToggleStatus={handleToggleStatus}
              />
            ))}
          </div>
        ) : (
          <div className="glass-card p-5 text-sm text-zinc-400">
            No tasks scheduled for this day.
          </div>
        )}
      </section>
    </div>
  );
}
