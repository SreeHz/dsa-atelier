"""Atomic JSON storage, rolling backups, and telemetry stats for DSA Logs."""

from __future__ import annotations

import copy
import json
import os
import re
import tempfile
import threading
import uuid
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional


DEFAULT_BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DATA_PATH = DEFAULT_BASE_DIR / "data" / "dsa_logs.json"
DEFAULT_BACKUPS_DIR = DEFAULT_BASE_DIR / "data" / "backups"
MAX_BACKUPS = 30
HEATMAP_DAYS = 84

CANONICAL_TOPICS: List[Dict[str, Any]] = [
    {"id": "arrays-hashing", "num": 1, "name": "Arrays & Hashing"},
    {"id": "two-pointers", "num": 2, "name": "Two Pointers"},
    {"id": "sliding-window", "num": 3, "name": "Sliding Window"},
    {"id": "stack-monotonic-stack", "num": 4, "name": "Stack & Monotonic Stack"},
    {"id": "binary-search", "num": 5, "name": "Binary Search"},
    {"id": "linked-list", "num": 6, "name": "Linked List"},
    {"id": "trees-bst", "num": 7, "name": "Trees & BST"},
    {"id": "tries", "num": 8, "name": "Tries"},
    {"id": "heap-priority-queue", "num": 9, "name": "Heap / Priority Queue"},
    {"id": "backtracking", "num": 10, "name": "Backtracking"},
    {"id": "graphs-bfs-dfs", "num": 11, "name": "Graphs (BFS / DFS)"},
    {"id": "advanced-graphs", "num": 12, "name": "Advanced Graphs"},
    {"id": "dynamic-programming", "num": 13, "name": "Dynamic Programming"},
    {"id": "greedy", "num": 14, "name": "Greedy"},
    {"id": "intervals", "num": 15, "name": "Intervals"},
    {"id": "bit-manipulation-math", "num": 16, "name": "Bit Manipulation & Math"},
]

VALID_DIFFICULTIES = {
    "easy": "Easy",
    "medium": "Medium",
    "hard": "Hard",
}


def _now_local() -> datetime:
    return datetime.now().astimezone()


def format_display_timestamp(dt: datetime) -> str:
    """Format a timezone-aware datetime as ``Nov 28, 2026 · 08:25 PM``."""
    local_dt = dt.astimezone() if dt.tzinfo is not None else dt
    return f"{local_dt.strftime('%b')} {local_dt.day}, {local_dt.year} · {local_dt.strftime('%I:%M %p')}"


def _parse_iso_datetime(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value)
        if dt.tzinfo is not None:
            return dt.astimezone()
        return dt
    except ValueError:
        return None


def _normalize_newlines(value: Any) -> str:
    if value is None:
        return ""
    return str(value).replace("\r\n", "\n").replace("\r", "\n")


def _slugify(name: str, existing_ids: set[str]) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    if not base:
        base = "topic"
    slug = base
    suffix = 2
    while slug in existing_ids:
        slug = f"{base}-{suffix}"
        suffix += 1
    return slug


def _fallback_count_pdf_pages(pdf_path: Path) -> int:
    """Pure-Python fallback PDF page counter if pdf_generator is unavailable."""
    try:
        raw = pdf_path.read_bytes()
    except OSError:
        return 0
    # Match `/Type /Page` not followed by `s` (excluding `/Type /Pages`)
    matches = re.findall(rb"/Type\s*/Page(?![A-Za-z])", raw)
    return len(matches)


def _count_pdf_pages(pdf_path: Path) -> int:
    try:
        from app import pdf_generator  # type: ignore

        if hasattr(pdf_generator, "count_pdf_pages"):
            return int(pdf_generator.count_pdf_pages(pdf_path))
    except Exception:
        pass
    return _fallback_count_pdf_pages(pdf_path)


def _default_data() -> Dict[str, Any]:
    return {
        "version": 1,
        "topics": copy.deepcopy(CANONICAL_TOPICS),
        "problems": [],
    }


class DSAStore:
    """Thread-safe atomic JSON store with rolling backups for DSA problems."""

    def __init__(
        self,
        data_path: str | Path = DEFAULT_DATA_PATH,
        backups_dir: str | Path | None = None,
    ) -> None:
        self.data_path = Path(data_path)
        self.backups_dir = (
            Path(backups_dir)
            if backups_dir is not None
            else self.data_path.parent / "backups"
        )
        self._lock = threading.RLock()

    def ensure_initialized(self) -> Dict[str, Any]:
        """Ensure the JSON store exists on disk; initialize cleanly if missing."""
        with self._lock:
            if not self.data_path.exists():
                initial = _default_data()
                self._atomic_write_json(self.data_path, initial)
                return copy.deepcopy(initial)
            return self.load()

    def load(self) -> Dict[str, Any]:
        """Load the full dataset from disk, initializing cleanly if missing."""
        with self._lock:
            if not self.data_path.exists():
                initial = _default_data()
                self._atomic_write_json(self.data_path, initial)
                return copy.deepcopy(initial)

            raw_text = self.data_path.read_text(encoding="utf-8")
            data = json.loads(raw_text)
            if not isinstance(data, dict):
                raise ValueError("Corrupted data store: expected JSON object")

            data.setdefault("version", 1)
            if not data.get("topics"):
                data["topics"] = copy.deepcopy(CANONICAL_TOPICS)
            if "problems" not in data or not isinstance(data["problems"], list):
                data["problems"] = []
            return data

    def _atomic_write_json(self, target_path: Path, payload: Dict[str, Any]) -> None:
        target_path.parent.mkdir(parents=True, exist_ok=True)
        serialized = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
        tmp_path: Optional[Path] = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=str(target_path.parent),
                prefix=f".{target_path.name}.",
                suffix=".tmp",
                delete=False,
            ) as tmp_file:
                tmp_path = Path(tmp_file.name)
                tmp_file.write(serialized)
                tmp_file.flush()
                os.fsync(tmp_file.fileno())
            os.replace(tmp_path, target_path)
        except Exception:
            if tmp_path is not None and tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass
            raise

    def _write_backup(self, payload: Dict[str, Any]) -> None:
        self.backups_dir.mkdir(parents=True, exist_ok=True)
        stamp = _now_local().strftime("%Y%m%d_%H%M%S_%f")
        backup_path = self.backups_dir / f"dsa_logs_{stamp}.json"
        counter = 1
        while backup_path.exists():
            backup_path = self.backups_dir / f"dsa_logs_{stamp}_{counter:02d}.json"
            counter += 1
        self._atomic_write_json(backup_path, payload)
        self._prune_backups()

    def _prune_backups(self) -> None:
        if not self.backups_dir.exists():
            return
        backups = sorted(
            self.backups_dir.glob("dsa_logs_*.json"),
            key=lambda p: p.name,
        )
        excess = len(backups) - MAX_BACKUPS
        if excess > 0:
            for old_file in backups[:excess]:
                try:
                    old_file.unlink()
                except OSError:
                    pass

    def _save(self, data: Dict[str, Any], create_backup: bool = True) -> None:
        self._atomic_write_json(self.data_path, data)
        if create_backup:
            self._write_backup(data)

    def _validate_difficulty(self, raw_difficulty: Any) -> str:
        if raw_difficulty is None or str(raw_difficulty).strip() == "":
            return "Medium"
        key = str(raw_difficulty).strip().lower()
        if key not in VALID_DIFFICULTIES:
            raise ValueError("difficulty must be one of Easy, Medium, Hard")
        return VALID_DIFFICULTIES[key]

    def _validate_duration(self, raw_duration: Any) -> int:
        if raw_duration is None or raw_duration == "":
            return 0
        try:
            val = int(raw_duration)
        except (TypeError, ValueError) as exc:
            raise ValueError("solve_duration_sec must be an integer") from exc
        if val < 0:
            raise ValueError("solve_duration_sec must be non-negative")
        return val

    def add_problem(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Validate, timestamp, append, and persist a new DSA problem."""
        if not isinstance(payload, dict):
            raise ValueError("Payload must be a JSON object")

        with self._lock:
            data = self.load()
            topic_ids = {t["id"] for t in data["topics"]}

            topic_id = str(payload.get("topic_id") or "").strip()
            if not topic_id or topic_id not in topic_ids:
                raise ValueError(f"Unknown or missing topic_id: {topic_id!r}")

            title = str(payload.get("title") or "").strip()
            if not title:
                raise ValueError("Problem title is required")

            question_md = _normalize_newlines(payload.get("question_md", ""))
            python_code = _normalize_newlines(payload.get("python_code", ""))
            workflow_text = _normalize_newlines(payload.get("workflow_text", ""))

            if not (question_md.strip() or python_code.strip() or workflow_text.strip()):
                raise ValueError(
                    "At least one of question_md, python_code, or workflow_text is required"
                )

            difficulty = self._validate_difficulty(payload.get("difficulty"))
            key_insight = _normalize_newlines(payload.get("key_insight", "")).strip()
            solve_duration_sec = self._validate_duration(
                payload.get("solve_duration_sec", 0)
            )

            now = _now_local()
            now_iso = now.isoformat(timespec="seconds")

            problem = {
                "id": str(uuid.uuid4()),
                "topic_id": topic_id,
                "title": title,
                "difficulty": difficulty,
                "key_insight": key_insight,
                "question_md": question_md,
                "python_code": python_code,
                "workflow_text": workflow_text,
                "logged_at": now_iso,
                "logged_display": format_display_timestamp(now),
                "updated_at": now_iso,
                "solve_duration_sec": solve_duration_sec,
            }

            data["problems"].append(problem)
            self._save(data, create_backup=True)
            return copy.deepcopy(problem)

    def update_problem(self, problem_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Update an existing problem while preserving original logged_at/logged_display."""
        if not isinstance(payload, dict):
            raise ValueError("Payload must be a JSON object")

        with self._lock:
            data = self.load()
            topic_ids = {t["id"] for t in data["topics"]}

            target: Optional[Dict[str, Any]] = None
            for item in data["problems"]:
                if item.get("id") == problem_id:
                    target = item
                    break
            if target is None:
                raise KeyError(f"Problem not found: {problem_id}")

            topic_id = (
                str(payload["topic_id"]).strip()
                if "topic_id" in payload
                else target["topic_id"]
            )
            if not topic_id or topic_id not in topic_ids:
                raise ValueError(f"Unknown or missing topic_id: {topic_id!r}")

            title = (
                str(payload["title"]).strip()
                if "title" in payload
                else target["title"]
            )
            if not title:
                raise ValueError("Problem title is required")

            question_md = (
                _normalize_newlines(payload["question_md"])
                if "question_md" in payload
                else target.get("question_md", "")
            )
            python_code = (
                _normalize_newlines(payload["python_code"])
                if "python_code" in payload
                else target.get("python_code", "")
            )
            workflow_text = (
                _normalize_newlines(payload["workflow_text"])
                if "workflow_text" in payload
                else target.get("workflow_text", "")
            )

            if not (question_md.strip() or python_code.strip() or workflow_text.strip()):
                raise ValueError(
                    "At least one of question_md, python_code, or workflow_text is required"
                )

            difficulty = (
                self._validate_difficulty(payload["difficulty"])
                if "difficulty" in payload
                else target.get("difficulty", "Medium")
            )
            key_insight = (
                _normalize_newlines(payload["key_insight"]).strip()
                if "key_insight" in payload
                else target.get("key_insight", "")
            )
            solve_duration_sec = (
                self._validate_duration(payload["solve_duration_sec"])
                if "solve_duration_sec" in payload
                else int(target.get("solve_duration_sec", 0))
            )

            now_iso = _now_local().isoformat(timespec="seconds")
            target.update(
                {
                    "topic_id": topic_id,
                    "title": title,
                    "difficulty": difficulty,
                    "key_insight": key_insight,
                    "question_md": question_md,
                    "python_code": python_code,
                    "workflow_text": workflow_text,
                    "updated_at": now_iso,
                    "solve_duration_sec": solve_duration_sec,
                }
            )

            self._save(data, create_backup=True)
            return copy.deepcopy(target)

    def delete_problem(self, problem_id: str) -> Dict[str, Any]:
        """Delete a problem by ID and persist atomically."""
        with self._lock:
            data = self.load()
            for idx, item in enumerate(data["problems"]):
                if item.get("id") == problem_id:
                    removed = data["problems"].pop(idx)
                    self._save(data, create_backup=True)
                    return copy.deepcopy(removed)
            raise KeyError(f"Problem not found: {problem_id}")

    def add_topic(self, name: str) -> Dict[str, Any]:
        """Add a custom DSA topic chapter and persist atomically."""
        clean_name = str(name or "").strip()
        if not clean_name:
            raise ValueError("Topic name is required")

        with self._lock:
            data = self.load()
            for existing in data["topics"]:
                if existing["name"].strip().lower() == clean_name.lower():
                    raise ValueError(f"Topic already exists: {clean_name}")

            existing_ids = {t["id"] for t in data["topics"]}
            next_num = max((int(t.get("num", 0)) for t in data["topics"]), default=0) + 1
            topic = {
                "id": _slugify(clean_name, existing_ids),
                "num": next_num,
                "name": clean_name,
            }
            data["topics"].append(topic)
            self._save(data, create_backup=True)
            return copy.deepcopy(topic)

    def compute_stats(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """Compute mastery telemetry, streaks, chapter counts, and 84-day heatmap."""
        topics = data.get("topics", [])
        problems = data.get("problems", [])

        chapter_counts: Dict[str, int] = {t["id"]: 0 for t in topics}
        chapter_last_logged: Dict[str, Optional[str]] = {t["id"]: None for t in topics}
        chapter_last_dt: Dict[str, Optional[datetime]] = {t["id"]: None for t in topics}

        easy_count = 0
        medium_count = 0
        hard_count = 0
        counts_by_day: Counter[date] = Counter()

        latest_activity_dt: Optional[datetime] = None
        latest_activity_display: Optional[str] = None

        for p in problems:
            tid = p.get("topic_id", "")
            chapter_counts[tid] = chapter_counts.get(tid, 0) + 1

            diff = p.get("difficulty", "")
            if diff == "Easy":
                easy_count += 1
            elif diff == "Medium":
                medium_count += 1
            elif diff == "Hard":
                hard_count += 1

            logged_dt = _parse_iso_datetime(p.get("logged_at"))
            updated_dt = _parse_iso_datetime(p.get("updated_at")) or logged_dt

            if logged_dt is not None:
                counts_by_day[logged_dt.date()] += 1
                prev_ch_dt = chapter_last_dt.get(tid)
                if prev_ch_dt is None or logged_dt >= prev_ch_dt:
                    chapter_last_dt[tid] = logged_dt
                    chapter_last_logged[tid] = p.get("logged_display") or format_display_timestamp(logged_dt)
            elif p.get("logged_display") and chapter_last_logged.get(tid) is None:
                chapter_last_logged[tid] = p.get("logged_display")

            if updated_dt is not None:
                if latest_activity_dt is None or updated_dt >= latest_activity_dt:
                    latest_activity_dt = updated_dt
                    if (
                        logged_dt is not None
                        and updated_dt == logged_dt
                        and p.get("logged_display")
                    ):
                        latest_activity_display = p["logged_display"]
                    else:
                        latest_activity_display = format_display_timestamp(updated_dt)

        today = _now_local().date()
        start_day = today - timedelta(days=HEATMAP_DAYS - 1)
        heatmap = [
            {
                "date": (start_day + timedelta(days=offset)).isoformat(),
                "count": counts_by_day.get(start_day + timedelta(days=offset), 0),
            }
            for offset in range(HEATMAP_DAYS)
        ]

        # Current streak: consecutive days ending today (or yesterday if none yet today)
        current_streak = 0
        if counts_by_day.get(today, 0) > 0:
            cursor = today
        elif counts_by_day.get(today - timedelta(days=1), 0) > 0:
            cursor = today - timedelta(days=1)
        else:
            cursor = None

        while cursor is not None and counts_by_day.get(cursor, 0) > 0:
            current_streak += 1
            cursor -= timedelta(days=1)

        # Longest streak across all logged dates
        longest_streak = 0
        if counts_by_day:
            sorted_days = sorted(counts_by_day.keys())
            run = 1
            longest_streak = 1
            for idx in range(1, len(sorted_days)):
                if sorted_days[idx] == sorted_days[idx - 1] + timedelta(days=1):
                    run += 1
                    if run > longest_streak:
                        longest_streak = run
                else:
                    run = 1

        topics_unlocked = sum(1 for count in chapter_counts.values() if count > 0)

        return {
            "total_solved": len(problems),
            "topics_unlocked": topics_unlocked,
            "total_topics": len(topics),
            "easy_count": easy_count,
            "medium_count": medium_count,
            "hard_count": hard_count,
            "current_streak": current_streak,
            "longest_streak": longest_streak,
            "heatmap": heatmap,
            "chapter_counts": chapter_counts,
            "chapter_last_logged": chapter_last_logged,
            "last_updated_display": latest_activity_display or "No executions yet",
        }

    def get_state(self, pdf_path: str | Path | None = None) -> Dict[str, Any]:
        """Return full API/monograph state including stats and PDF metadata."""
        with self._lock:
            data = self.load()
            stats = self.compute_stats(data)

            pdf_meta: Dict[str, Any] = {
                "exists": False,
                "filename": "DSA_Master_Log.pdf",
                "size_bytes": 0,
                "page_count": 0,
                "updated_at": None,
                "url": "/pdf/DSA_Master_Log.pdf",
            }

            if pdf_path is not None:
                p = Path(pdf_path)
                pdf_meta["filename"] = p.name
                pdf_meta["url"] = f"/pdf/{p.name}"
                if p.exists() and p.is_file():
                    st = p.stat()
                    pdf_meta["exists"] = True
                    pdf_meta["size_bytes"] = st.st_size
                    pdf_meta["page_count"] = _count_pdf_pages(p)
                    pdf_meta["updated_at"] = (
                        datetime.fromtimestamp(st.st_mtime)
                        .astimezone()
                        .isoformat(timespec="seconds")
                    )

            return {
                "version": data.get("version", 1),
                "topics": data["topics"],
                "problems": data["problems"],
                "stats": stats,
                "pdf": pdf_meta,
            }
