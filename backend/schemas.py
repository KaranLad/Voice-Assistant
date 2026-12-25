from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

TaskStatus = Literal["Completed", "Upcoming"]


class TaskOut(BaseModel):
    id: str
    task_name: str
    date: str | None = None
    time: str | None = None
    priority: str | None = None
    description: str | None = None
    status: TaskStatus = "Upcoming"
    source_file: str | None = None
    created_at: str | None = None


class TaskStatusUpdate(BaseModel):
    status: TaskStatus = Field(..., description="Task completion status")


class TaskListOut(BaseModel):
    tasks: list[TaskOut]
    count: int


class TranscribeOut(BaseModel):
    text: str
    reliable: bool
    reason: str | None = None
    language_hint: str | None = None
    model: str
    audio_file: str
    transcript_json: str | None = None
    hallucination: dict[str, Any] | None = None
    noise_handling: dict[str, Any] | None = None


class CreateTasksRequest(BaseModel):
    text: str = Field(..., min_length=1, description="Reviewed speech text to extract tasks from")


class CreateTasksOut(BaseModel):
    tasks: list[TaskOut]
    count: int
    error: str | None = None
    task_json: str | None = None
