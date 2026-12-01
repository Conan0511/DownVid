from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from .config import DB_PATH, DEFAULT_SETTINGS


class Database:
    def __init__(self, db_path: Path = DB_PATH) -> None:
        self.db_path = db_path
        self._lock = threading.Lock()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        return conn

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY,
                    url TEXT NOT NULL,
                    engine TEXT NOT NULL DEFAULT 'auto',
                    status TEXT NOT NULL DEFAULT 'queued',
                    title TEXT DEFAULT '',
                    extractor TEXT DEFAULT '',
                    thumbnail TEXT DEFAULT '',
                    duration REAL,
                    preset TEXT DEFAULT 'best_mp4',
                    format_id TEXT DEFAULT '',
                    progress REAL DEFAULT 0.0,
                    speed REAL,
                    eta REAL,
                    downloaded_bytes INTEGER,
                    total_bytes INTEGER,
                    filename TEXT DEFAULT '',
                    filepath TEXT DEFAULT '',
                    filesize INTEGER,
                    error TEXT DEFAULT '',
                    status_detail TEXT DEFAULT '',
                    options_json TEXT DEFAULT '{}',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    completed_at REAL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value_json TEXT NOT NULL
                )
                """
            )
            # Recover any jobs that were mid-flight when the server shut down
            conn.execute(
                """
                UPDATE jobs
                SET status = 'failed',
                    error = 'Interrupted by server restart. Click Retry to resume.',
                    updated_at = ?
                WHERE status IN ('queued', 'inspecting', 'downloading', 'merging')
                """,
                (time.time(),),
            )
            conn.commit()

    # ---------- Settings ----------

    def get_settings(self) -> dict[str, Any]:
        merged = dict(DEFAULT_SETTINGS)
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT key, value_json FROM settings").fetchall()
            for row in rows:
                try:
                    merged[row["key"]] = json.loads(row["value_json"])
                except json.JSONDecodeError:
                    pass
        return merged

    def update_settings(self, patch: dict[str, Any]) -> dict[str, Any]:
        current = self.get_settings()
        with self._lock, self._connect() as conn:
            for key, value in patch.items():
                if key in DEFAULT_SETTINGS:
                    current[key] = value
                    conn.execute(
                        "INSERT INTO settings (key, value_json) VALUES (?, ?) "
                        "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json",
                        (key, json.dumps(value)),
                    )
            conn.commit()
        return current

    # ---------- Jobs ----------

    def create_job(self, job: dict[str, Any]) -> dict[str, Any]:
        now = time.time()
        record = {
            "id": job["id"],
            "url": job["url"],
            "engine": job.get("engine", "auto"),
            "status": job.get("status", "queued"),
            "title": job.get("title", ""),
            "extractor": job.get("extractor", ""),
            "thumbnail": job.get("thumbnail", ""),
            "duration": job.get("duration"),
            "preset": job.get("preset", "best_mkv"),
            "format_id": job.get("format_id", ""),
            "progress": float(job.get("progress", 0.0)),
            "speed": job.get("speed"),
            "eta": job.get("eta"),
            "downloaded_bytes": job.get("downloaded_bytes"),
            "total_bytes": job.get("total_bytes"),
            "filename": job.get("filename", ""),
            "filepath": job.get("filepath", ""),
            "filesize": job.get("filesize"),
            "error": job.get("error", ""),
            "status_detail": job.get("status_detail", ""),
            "options_json": json.dumps(job.get("options", {})),
            "created_at": now,
            "updated_at": now,
            "completed_at": None,
        }
        cols = ", ".join(record.keys())
        placeholders = ", ".join(["?"] * len(record))
        with self._lock, self._connect() as conn:
            conn.execute(f"INSERT INTO jobs ({cols}) VALUES ({placeholders})", list(record.values()))
            conn.commit()
        return self._deserialize_job(record)

    def update_job(self, job_id: str, **fields: Any) -> dict[str, Any] | None:
        if not fields:
            return self.get_job(job_id)
        if "options" in fields:
            fields["options_json"] = json.dumps(fields.pop("options"))
        fields["updated_at"] = time.time()
        assignments = ", ".join(f"{k} = ?" for k in fields.keys())
        values = list(fields.values()) + [job_id]
        with self._lock, self._connect() as conn:
            conn.execute(f"UPDATE jobs SET {assignments} WHERE id = ?", values)
            conn.commit()
        return self.get_job(job_id)

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
            return self._deserialize_job(dict(row)) if row else None

    def list_jobs(self, limit: int = 200) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM jobs ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
            return [self._deserialize_job(dict(r)) for r in rows]

    def delete_job(self, job_id: str) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM jobs WHERE id = ?", (job_id,))
            conn.commit()
            return cur.rowcount > 0

    def clear_finished_jobs(self) -> int:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM jobs WHERE status IN ('completed', 'failed', 'cancelled')"
            )
            conn.commit()
            return cur.rowcount

    @staticmethod
    def _deserialize_job(row: dict[str, Any]) -> dict[str, Any]:
        out = dict(row)
        raw_opts = out.pop("options_json", "{}")
        try:
            out["options"] = json.loads(raw_opts) if raw_opts else {}
        except json.JSONDecodeError:
            out["options"] = {}
        return out
