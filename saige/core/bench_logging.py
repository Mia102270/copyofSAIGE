import datetime
import json
import os
import platform
import time
import traceback
import uuid
from pathlib import Path
from typing import Any, Dict, Optional


SCHEMA_VERSION = "terminal-bench-saige-v1"


def utc_now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z")


def json_safe(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, dict):
        return {str(key): json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [json_safe(item) for item in value]
    if hasattr(value, "value"):
        return json_safe(value.value)
    if hasattr(value, "__dict__"):
        return json_safe(value.__dict__)
    return str(value)


def excerpt(value: Any, limit: int = 4000) -> str:
    if value is None:
        return ""
    text = value if isinstance(value, str) else json.dumps(json_safe(value), ensure_ascii=False)
    if len(text) <= limit:
        return text
    return text[:limit] + "... [truncated]"


def env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


class BenchLogger:
    def __init__(self, config: Dict[str, Any], config_path: Optional[str] = None):
        bench_config = config.get("bench", {}) or {}
        self.enabled = env_bool("SAIGE_BENCH_ENABLED", bool(bench_config.get("enabled", False)))
        self.run_id = os.environ.get("SAIGE_BENCH_RUN_ID") or bench_config.get("run_id") or uuid.uuid4().hex
        self.task_id = os.environ.get("SAIGE_BENCH_TASK_ID") or bench_config.get("task_id")
        self.task_name = config.get("task_name")
        self.config_path = str(Path(config_path).resolve()) if config_path else None
        self.started_at = utc_now_iso()
        self.started_perf = time.perf_counter()
        self.bad_case_count = 0

        artifacts_dir = (
            os.environ.get("SAIGE_BENCH_ARTIFACTS_DIR")
            or bench_config.get("artifacts_dir")
            or "./session/terminal_bench"
        )
        self.artifacts_dir = Path(artifacts_dir)
        self.events_path = self.artifacts_dir / bench_config.get("events_file", "events.jsonl")
        self.bad_cases_path = self.artifacts_dir / bench_config.get("bad_cases_file", "bad_cases.jsonl")
        self.run_path = self.artifacts_dir / bench_config.get("run_file", "run.json")

        if self.enabled:
            self.artifacts_dir.mkdir(parents=True, exist_ok=True)

    def event(self, event_type: str, **payload: Any) -> None:
        if not self.enabled:
            return
        self._append_jsonl(
            self.events_path,
            {
                "schema_version": SCHEMA_VERSION,
                "run_id": self.run_id,
                "task_id": self.task_id,
                "task_name": self.task_name,
                "timestamp": utc_now_iso(),
                "event_type": event_type,
                **payload,
            },
        )

    def bad_case(self, case_type: str, severity: str = "error", **payload: Any) -> None:
        if not self.enabled:
            return
        self.bad_case_count += 1
        self._append_jsonl(
            self.bad_cases_path,
            {
                "schema_version": SCHEMA_VERSION,
                "run_id": self.run_id,
                "task_id": self.task_id,
                "task_name": self.task_name,
                "timestamp": utc_now_iso(),
                "case_type": case_type,
                "severity": severity,
                **payload,
            },
        )

    def finish_run(self, **payload: Any) -> None:
        if not self.enabled:
            return
        ended_at = utc_now_iso()
        run_payload = {
            "schema_version": SCHEMA_VERSION,
            "run_id": self.run_id,
            "task_id": self.task_id,
            "task_name": self.task_name,
            "started_at": self.started_at,
            "ended_at": ended_at,
            "duration_seconds": time.perf_counter() - self.started_perf,
            "config_path": self.config_path,
            "artifact_paths": {
                "run": str(self.run_path),
                "events": str(self.events_path),
                "bad_cases": str(self.bad_cases_path),
            },
            "environment": {
                "python_version": platform.python_version(),
                "platform": platform.platform(),
            },
            "bad_case_count": self.bad_case_count,
            **payload,
        }
        self._write_json(self.run_path, run_payload)

    def exception_payload(self, error: BaseException) -> Dict[str, Any]:
        return {
            "exception_type": type(error).__name__,
            "exception_message": str(error),
            "traceback": traceback.format_exc(),
        }

    def _append_jsonl(self, path: Path, payload: Dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(json_safe(payload), ensure_ascii=False) + "\n")

    def _write_json(self, path: Path, payload: Dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as f:
            json.dump(json_safe(payload), f, ensure_ascii=False, indent=2)
