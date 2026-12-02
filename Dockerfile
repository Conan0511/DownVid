# Stage 1: Build React frontend
FROM node:22-slim AS frontend-builder
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Stage 2: Full-stack Python + yt-dlp + FFmpeg + Node.js (EJS)
FROM python:3.12-slim

ARG INSTALL_PLAYWRIGHT=0

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DOWNVID_CLOUD_MODE=1 \
    DOWNVID_DOWNLOAD_DIR=/tmp/downvid-downloads \
    PORT=8000

RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    nodejs \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --no-cache-dir \
    fastapi uvicorn[standard] python-multipart httpx beautifulsoup4 "yt-dlp[default]" gallery-dl \
    && if [ "$INSTALL_PLAYWRIGHT" = "1" ]; then \
         pip install --no-cache-dir playwright && playwright install --with-deps chromium; \
       fi

COPY backend/ ./backend/
COPY --from=frontend-builder /app/frontend/dist ./frontend/dist

RUN mkdir -p /tmp/downvid-downloads /app/backend/cookies

EXPOSE 8000

CMD ["sh", "-c", "uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
