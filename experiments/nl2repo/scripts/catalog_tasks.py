"""Validate an NL2RepoBench task archive and write a reproducible task manifest."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path


REQUIRED_FILES = (
    "start.md",
    "test_case_count.txt",
    "test_commands.json",
    "test_files.json",
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--benchmark-root",
        type=Path,
        required=True,
        help="Path to the extracted or cloned NL2RepoBench root.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        required=True,
        help="CSV manifest path to create.",
    )
    return parser.parse_args()


def load_json(path: Path) -> object:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def inspect_task(task_dir: Path) -> dict[str, object]:
    missing = [name for name in REQUIRED_FILES if not (task_dir / name).is_file()]
    notes: list[str] = []
    if missing:
        notes.append("missing:" + ",".join(missing))

    declared_count: int | str = ""
    commands: object = []
    test_files: object = []
    spec_bytes: int | str = ""

    try:
        declared_count = int(
            (task_dir / "test_case_count.txt").read_text(encoding="utf-8").strip()
        )
    except (FileNotFoundError, ValueError) as exc:
        notes.append(f"invalid_test_case_count:{type(exc).__name__}")

    try:
        commands = load_json(task_dir / "test_commands.json")
    except (FileNotFoundError, json.JSONDecodeError) as exc:
        notes.append(f"invalid_test_commands:{type(exc).__name__}")

    try:
        test_files = load_json(task_dir / "test_files.json")
    except (FileNotFoundError, json.JSONDecodeError) as exc:
        notes.append(f"invalid_test_files:{type(exc).__name__}")

    try:
        spec_bytes = (task_dir / "start.md").stat().st_size
    except FileNotFoundError:
        notes.append("missing_spec")

    return {
        "task_name": task_dir.name,
        "difficulty": "",
        "selected": "false",
        "declared_test_case_count": declared_count,
        "test_commands": json.dumps(commands, ensure_ascii=False, separators=(",", ":")),
        "declared_test_files": json.dumps(
            test_files, ensure_ascii=False, separators=(",", ":")
        ),
        "spec_bytes": spec_bytes,
        "notes": ";".join(notes),
    }


def main() -> int:
    args = parse_args()
    test_files_root = args.benchmark_root.resolve() / "test_files"
    if not test_files_root.is_dir():
        raise SystemExit(f"Missing test_files directory: {test_files_root}")

    rows = [
        inspect_task(path)
        for path in sorted(test_files_root.iterdir(), key=lambda item: item.name.lower())
        if path.is_dir()
    ]
    if not rows:
        raise SystemExit(f"No task directories found under: {test_files_root}")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    invalid = sum(bool(row["notes"]) for row in rows)
    print(f"tasks={len(rows)} invalid={invalid} output={args.output.resolve()}")
    return 1 if invalid else 0


if __name__ == "__main__":
    raise SystemExit(main())

