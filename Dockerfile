# Build the React + Vite frontend.
FROM node:20-alpine AS frontend-build
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Install Python dependencies into a portable virtual environment.
FROM python:3.12-slim AS python-deps
WORKDIR /app
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
COPY requirements.txt ./
RUN pip install --no-cache-dir --upgrade pip && pip install --no-cache-dir -r requirements.txt

# Runtime: FastAPI serves both the API and the built React application.
FROM python:3.12-slim AS runtime
WORKDIR /app

# These are runtime shared libraries used by sounddevice and soundfile.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libportaudio2 libsndfile1 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 appuser

ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

COPY --from=python-deps /opt/venv /opt/venv
COPY --chown=appuser:appuser backend/ ./backend/
# The FastAPI app imports these existing project modules from the repository root.
COPY --chown=appuser:appuser *.py ./
COPY --from=frontend-build --chown=appuser:appuser /app/frontend/dist ./frontend/dist

# Runtime-generated audio, transcript, output and local-fallback data directories.
RUN mkdir -p recordings transcripts outputs data \
    && chown -R appuser:appuser /app

USER appuser

# Render injects PORT; shell expansion passes its value to Uvicorn.
CMD ["sh", "-c", "exec uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-10000}"]
