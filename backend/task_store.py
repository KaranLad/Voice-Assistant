"""
Task storage service for the FastAPI backend.

Storage modes:
- PostgreSQL when DATABASE_URL is set (recommended for Render deployment).
- Local JSON fallback (data/tasks.json) when DATABASE_URL is not set.

The backend still reads real task JSON files from outputs/*_tasks_*.json so
tasks created by the existing Python CLI pipeline are included automatically.
Deleted task IDs are remembered so deleted tasks do not reappear.
"""

from __future__ import annotations

import hashlib
import json
import os
from datetime import date as date_type
from datetime import datetime, time as time_type
from pathlib import Path
from typing import Any

from backend.schemas import TaskStatus

ROOT_DIR = Path(__file__).resolve().parent.parent
OUTPUTS_DIR = ROOT_DIR / "outputs"
DATA_DIR = ROOT_DIR / "data"
STORE_FILE = DATA_DIR / "tasks.json"


def _database_url() -> str | None:
    url = (os.environ.get("DATABASE_URL") or "").strip()
    if not url:
        return None
    # Render sometimes provides postgres://; psycopg expects postgresql://.
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://") :]
    return url


def _using_db() -> bool:
    return _database_url() is not None


def _iso_timestamp() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _normalize_date(value: Any) -> str | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date_type):
        return value.isoformat()
    text = str(value).strip()
    if not text:
        return None
    try:
        return date_type.fromisoformat(text[:10]).isoformat()
    except ValueError:
        return text


def _normalize_time(value: Any) -> str | None:
    if value is None or value == "":
        return None
    if isinstance(value, time_type):
        return value.strftime("%H:%M")
    text = str(value).strip()
    if not text:
        return None
    # Accept HH:MM or HH:MM:SS
    for fmt in ("%H:%M", "%H:%M:%S"):
        try:
            return datetime.strptime(text, fmt).strftime("%H:%M")
        except ValueError:
            continue
    return text


def _make_id(source_file: str, index: int, task: dict[str, Any]) -> str:
    key = "|".join(
        [
            source_file,
            str(index),
            str(task.get("task_name") or "").strip(),
            str(_normalize_date(task.get("date")) or ""),
            str(_normalize_time(task.get("time")) or ""),
        ]
    )
    digest = hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]
    return f"task_{digest}"


def _default_status(task: dict[str, Any]) -> TaskStatus:
    """Derive a truthful default status from the scheduled date/time."""
    date_str = _normalize_date(task.get("date"))
    time_str = _normalize_time(task.get("time"))
    now = datetime.now()

    try:
        task_date = date_type.fromisoformat(date_str) if date_str else None
    except ValueError:
        task_date = None

    if task_date is None:
        return "Upcoming"

    if time_str:
        try:
            task_time = time_type.fromisoformat(str(time_str))
            scheduled = datetime.combine(task_date, task_time)
            return "Completed" if scheduled < now else "Upcoming"
        except ValueError:
            pass

    return "Completed" if task_date < now.date() else "Upcoming"


def _normalize_record(
    task: dict[str, Any],
    *,
    task_id: str,
    source_file: str | None,
    status: TaskStatus,
    created_at: str | None,
) -> dict[str, Any]:
    return {
        "id": task_id,
        "task_name": str(task.get("task_name") or "").strip() or "Untitled task",
        "date": _normalize_date(task.get("date")),
        "time": _normalize_time(task.get("time")),
        "priority": (str(task.get("priority")).strip() if task.get("priority") else None),
        "description": (str(task.get("description")).strip() if task.get("description") else None),
        "status": status,
        "source_file": source_file,
        "created_at": created_at or _iso_timestamp(),
    }
# -----------------------------
# Local JSON fallback store
# -----------------------------

def _read_store_data() -> dict[str, Any]:
    """Read tasks plus deleted-ID tombstones from data/tasks.json."""
    if not STORE_FILE.exists():
        return {"tasks": [], "deleted_ids": []}
    try:
        data = json.loads(STORE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"tasks": [], "deleted_ids": []}

    if isinstance(data, list):
        return {
            "tasks": [t for t in data if isinstance(t, dict) and t.get("id")],
            "deleted_ids": [],
        }
    if isinstance(data, dict):
        raw_tasks = data.get("tasks") if isinstance(data.get("tasks"), list) else []
        raw_deleted = data.get("deleted_ids") if isinstance(data.get("deleted_ids"), list) else []
        return {
            "tasks": [t for t in raw_tasks if isinstance(t, dict) and t.get("id")],
            "deleted_ids": [str(x) for x in raw_deleted if x],
        }
    return {"tasks": [], "deleted_ids": []}


def _write_store(
    tasks: list[dict[str, Any]],
    deleted_ids: set[str] | list[str] | None = None,
) -> None:
    if deleted_ids is None:
        deleted_ids = _read_store_data()["deleted_ids"]
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "tasks": tasks,
        "deleted_ids": sorted(set(str(x) for x in deleted_ids)),
    }
    STORE_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


# -----------------------------
# PostgreSQL store (Render)
# -----------------------------

def _db_connect():
    try:
        import psycopg
        from psycopg.rows import dict_row
    except Exception as exc:  # pragma: no cover - depends on environment
        raise RuntimeError(
            "DATABASE_URL is set but psycopg is not installed. "
            "Run: pip install \"psycopg[binary]>=3.2.0\""
        ) from exc

    url = _database_url()
    if not url:
        raise RuntimeError("DATABASE_URL is not configured.")
    conn = psycopg.connect(url, row_factory=dict_row)
    return conn


def _init_db() -> None:
    with _db_connect() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS tasks (
                    id TEXT PRIMARY KEY,
                    task_name TEXT NOT NULL,
                    date TEXT NULL,
                    time TEXT NULL,
                    priority TEXT NULL,
                    description TEXT NULL,
                    status TEXT NOT NULL DEFAULT 'Upcoming',
                    source_file TEXT NULL,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                    raw_json JSONB NULL
                )
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS deleted_tasks (
                    id TEXT PRIMARY KEY,
                    deleted_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
                """
            )
        conn.commit()


def _db_row_to_task(row: dict[str, Any]) -> dict[str, Any]:
    created_at = row.get("created_at")
    if isinstance(created_at, datetime):
        created_at_value = created_at.isoformat(timespec="seconds")
    else:
        created_at_value = str(created_at) if created_at else _iso_timestamp()
    return _normalize_record(
        row,
        task_id=str(row["id"]),
        source_file=row.get("source_file"),
        status=str(row.get("status") or "Upcoming"),
        created_at=created_at_value,
    )


def _db_load_deleted_ids(conn) -> set[str]:
    with conn.cursor() as cur:
        cur.execute("SELECT id FROM deleted_tasks")
        return {str(r["id"]) for r in cur.fetchall()}


def _db_upsert_task(conn, task: dict[str, Any], *, preserve_status: bool) -> None:
    with conn.cursor() as cur:
        if preserve_status:
            cur.execute(
                """
                INSERT INTO tasks (id, task_name, date, time, priority, description, status, source_file, created_at, raw_json)
                VALUES (%(id)s, %(task_name)s, %(date)s, %(time)s, %(priority)s, %(description)s, %(status)s, %(source_file)s, %(created_at)s, %(raw_json)s::jsonb)
                ON CONFLICT (id) DO UPDATE SET
                    task_name = EXCLUDED.task_name,
                    date = EXCLUDED.date,
                    time = EXCLUDED.time,
                    priority = EXCLUDED.priority,
                    description = EXCLUDED.description,
                    source_file = EXCLUDED.source_file,
                    raw_json = EXCLUDED.raw_json
                """,
                {
                    **task,
                    "raw_json": json.dumps(task, ensure_ascii=False),
                },
            )
        else:
            cur.execute(
                """
                INSERT INTO tasks (id, task_name, date, time, priority, description, status, source_file, created_at, raw_json)
                VALUES (%(id)s, %(task_name)s, %(date)s, %(time)s, %(priority)s, %(description)s, %(status)s, %(source_file)s, %(created_at)s, %(raw_json)s::jsonb)
                ON CONFLICT (id) DO NOTHING
                """,
                {
                    **task,
                    "raw_json": json.dumps(task, ensure_ascii=False),
                },
            )
# -----------------------------
# Shared logic
# -----------------------------

def _scan_output_tasks() -> list[dict[str, Any]]:
    """Read real task result JSON files from outputs/."""
    if not OUTPUTS_DIR.exists():
        return []

    discovered: list[dict[str, Any]] = []
    # Canonical task outputs from main.py / task_extractor.save_task_result()
    for path in sorted(OUTPUTS_DIR.glob("*_tasks_*.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(payload, dict):
            continue
        tasks = payload.get("tasks")
        if not isinstance(tasks, list):
            continue
        source_name = str(path.relative_to(ROOT_DIR)).replace("\\", "/")
        for index, task in enumerate(tasks):
            if not isinstance(task, dict) or not str(task.get("task_name") or "").strip():
                continue
            task_id = _make_id(source_name, index, task)
            discovered.append(
                _normalize_record(
                    task,
                    task_id=task_id,
                    source_file=source_name,
                    status=_default_status(task),
                    created_at=None,
                )
            )
    return discovered


def _sort_key(task: dict[str, Any]) -> tuple[int, str, str, str]:
    # Tasks with a date come first, sorted chronologically; undated tasks last.
    has_date = 0 if task.get("date") else 1
    return (has_date, str(task.get("date") or "9999-12-31"), str(task.get("time") or "99:99"), str(task.get("id") or ""))


def _load_json_tasks() -> list[dict[str, Any]]:
    store_data = _read_store_data()
    deleted_ids = set(store_data["deleted_ids"])
    stored_by_id = {t["id"]: t for t in store_data["tasks"] if t["id"] not in deleted_ids}
    merged_by_id: dict[str, dict[str, Any]] = dict(stored_by_id)

    for discovered_task in _scan_output_tasks():
        task_id = discovered_task["id"]
        if task_id in deleted_ids:
            continue
        if task_id in merged_by_id:
            existing = merged_by_id[task_id]
            updated = dict(existing)
            for field in ("task_name", "date", "time", "priority", "description", "source_file"):
                updated[field] = discovered_task.get(field)
            updated["status"] = existing.get("status") or discovered_task["status"]
            merged_by_id[task_id] = updated
        else:
            merged_by_id[task_id] = discovered_task

    tasks = sorted(merged_by_id.values(), key=_sort_key)
    _write_store(tasks, deleted_ids)
    return tasks


def _import_json_store_into_db(conn) -> None:
    """One-time helper: import local data/tasks.json records into PostgreSQL."""
    store_data = _read_store_data()
    json_deleted_ids = set(store_data["deleted_ids"])
    db_deleted_ids = _db_load_deleted_ids(conn)
    deleted_ids = json_deleted_ids | db_deleted_ids

    for task in store_data["tasks"]:
        task_id = str(task.get("id") or "")
        if not task_id or task_id in deleted_ids:
            continue
        record = _normalize_record(
            task,
            task_id=task_id,
            source_file=task.get("source_file"),
            status=str(task.get("status") or _default_status(task)),
            created_at=task.get("created_at") or _iso_timestamp(),
        )
        _db_upsert_task(conn, record, preserve_status=True)

    for deleted_id in json_deleted_ids:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO deleted_tasks (id) VALUES (%s) ON CONFLICT (id) DO NOTHING",
                (deleted_id,),
            )


def _load_db_tasks() -> list[dict[str, Any]]:
    _init_db()
    with _db_connect() as conn:
        _import_json_store_into_db(conn)
        deleted_ids = _db_load_deleted_ids(conn)

        # Ingest real output files (keeps compatibility with existing CLI flow).
        for discovered_task in _scan_output_tasks():
            if discovered_task["id"] in deleted_ids:
                continue
            _db_upsert_task(conn, discovered_task, preserve_status=True)

        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, task_name, date, time, priority, description, status, source_file, created_at
                FROM tasks
                WHERE id NOT IN (SELECT id FROM deleted_tasks)
                ORDER BY (date IS NULL), date NULLS LAST, time NULLS LAST, id
                """
            )
            rows = cur.fetchall()
        conn.commit()

    tasks = [_db_row_to_task(r) for r in rows]
    tasks.sort(key=_sort_key)
    return tasks


def load_tasks() -> list[dict[str, Any]]:
    """
    Load tasks from PostgreSQL (if DATABASE_URL is set) or local JSON fallback.
    Also merges in real outputs/*_tasks_*.json files.
    """
    return _load_db_tasks() if _using_db() else _load_json_tasks()


def get_task(task_id: str) -> dict[str, Any] | None:
    for task in load_tasks():
        if task.get("id") == task_id:
            return task
    return None
def update_task_status(task_id: str, status: TaskStatus) -> dict[str, Any] | None:
    if not _using_db():
        tasks = load_tasks()
        for task in tasks:
            if task.get("id") == task_id:
                task["status"] = status
                store_data = _read_store_data()
                _write_store(tasks, store_data["deleted_ids"])
                return task
        return None

    _init_db()
    with _db_connect() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE tasks SET status = %s WHERE id = %s RETURNING id, task_name, date, time, priority, description, status, source_file, created_at", (status, task_id))
            row = cur.fetchone()
        conn.commit()
    return _db_row_to_task(row) if row else None


def add_tasks(tasks: list[dict[str, Any]], *, source_file: str | None = None) -> list[dict[str, Any]]:
    """
    Add newly extracted/created tasks to the persistent store.
    Used by the Voice Assistant endpoint.
    """
    if not tasks:
        return []

    if not _using_db():
        existing = load_tasks()
        existing_by_id = {t["id"]: t for t in existing}
        added: list[dict[str, Any]] = []
        for index, task in enumerate(tasks):
            if not isinstance(task, dict) or not str(task.get("task_name") or "").strip():
                continue
            task_id = _make_id(source_file or "api", index, task)
            if task_id in existing_by_id:
                added.append(existing_by_id[task_id])
                continue
            record = _normalize_record(
                task,
                task_id=task_id,
                source_file=source_file,
                status=_default_status(task),
                created_at=_iso_timestamp(),
            )
            existing_by_id[task_id] = record
            added.append(record)
        if added:
            _write_store(sorted(existing_by_id.values(), key=_sort_key))
        return added

    _init_db()
    added: list[dict[str, Any]] = []
    with _db_connect() as conn:
        deleted_ids = _db_load_deleted_ids(conn)
        for index, task in enumerate(tasks):
            if not isinstance(task, dict) or not str(task.get("task_name") or "").strip():
                continue
            task_id = _make_id(source_file or "api", index, task)
            if task_id in deleted_ids:
                continue

            record = _normalize_record(
                task,
                task_id=task_id,
                source_file=source_file,
                status=_default_status(task),
                created_at=_iso_timestamp(),
            )

            with conn.cursor() as cur:
                cur.execute("SELECT id, task_name, date, time, priority, description, status, source_file, created_at FROM tasks WHERE id = %s", (task_id,))
                existing = cur.fetchone()
                if existing:
                    added.append(_db_row_to_task(existing))
                    continue
                _db_upsert_task(conn, record, preserve_status=False)
                cur.execute("SELECT id, task_name, date, time, priority, description, status, source_file, created_at FROM tasks WHERE id = %s", (task_id,))
                row = cur.fetchone()
                if row:
                    added.append(_db_row_to_task(row))
        conn.commit()
    return added


def delete_task(task_id: str) -> dict[str, Any] | None:
    """
    Delete one task and remember its ID so it is not re-imported from outputs/
    on the next load. Returns the deleted record, or None if not found.
    """
    if not _using_db():
        load_tasks()
        store_data = _read_store_data()
        deleted = next((t for t in store_data["tasks"] if t.get("id") == task_id), None)
        if deleted is None:
            return None
        remaining = [t for t in store_data["tasks"] if t.get("id") != task_id]
        deleted_ids = set(store_data["deleted_ids"]) | {task_id}
        _write_store(remaining, deleted_ids)
        return deleted

    _init_db()
    with _db_connect() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, task_name, date, time, priority, description, status, source_file, created_at FROM tasks WHERE id = %s", (task_id,))
            row = cur.fetchone()
            if row is None:
                conn.commit()
                return None
            cur.execute("INSERT INTO deleted_tasks (id) VALUES (%s) ON CONFLICT (id) DO NOTHING", (task_id,))
            cur.execute("DELETE FROM tasks WHERE id = %s", (task_id,))
        conn.commit()
    return _db_row_to_task(row)
