#!/usr/bin/env python3
"""Run reproducible Single/SAIGE NL2RepoBench experiments."""

from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


PACKAGE_FILES = {
    "setup.py", "pyproject.toml", "setup.cfg", "requirements.txt",
    "requirements-dev.txt", "requirements-test.txt", "tox.ini", "pytest.ini",
    "poetry.lock", "Pipfile", "Pipfile.lock", "environment.yml",
    "conda-env.yaml", "manifest.in", "MANIFEST.in",
}

SUMMARY_LOCK = threading.Lock()

# Docker/registry failures that are transient network issues rather than
# defects in the generated repository. ghcr.io registry pulls can fail with
# `EOF`, `failed to do request`, or `failed to resolve source metadata` when a
# connection drops mid-request; retrying is safe and avoids throwing away an
# otherwise valid model run.
TRANSIENT_DOCKER_ERROR_PATTERN = (
    r"500 Internal Server Error|connection refused|connection reset|"
    r"pipe/docker_engine|daemon is not running|i/o timeout|"
    r"failed to do request|failed to resolve source metadata|"
    r"tls handshake|network is unreachable|context deadline exceeded|\bEOF\b"
)


@dataclass(frozen=True)
class Task:
    name: str
    difficulty: str


@dataclass(frozen=True)
class Run:
    task: Task
    method: str


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workspace-root", type=Path, required=True)
    parser.add_argument("--benchmark-root", type=Path, required=True)
    parser.add_argument("--codex-home-root", type=Path, required=True)
    parser.add_argument("--codex-executable", type=Path, required=True)
    parser.add_argument("--powershell-executable", type=Path,
                        help="Stable pwsh executable; auto-detects Codex's bundled PowerShell 7.6.4.")
    parser.add_argument("--run-id", default=datetime.now().strftime("%Y%m%d-%H%M%S"))
    parser.add_argument("--difficulty", nargs="+", default=["easy"],
                        choices=("easy", "medium", "hard"))
    parser.add_argument("--method", nargs="+", default=["single", "saige"],
                        choices=("single", "saige"))
    parser.add_argument("--task", action="append", default=[],
                        help="Run an exact task name; repeat for multiple tasks.")
    parser.add_argument("--limit-tasks", type=int, default=0,
                        help="Limit selected tasks after filtering; 0 means all.")
    parser.add_argument("--max-parallel", type=int, default=1, choices=(1, 2, 3))
    parser.add_argument("--max-duration-seconds", type=int, default=0,
                        help="Generation wall-clock limit; 0 means unlimited.")
    parser.add_argument("--idle-stop-seconds", type=int, default=0)
    parser.add_argument("--task-complete-grace-seconds", type=int, default=30,
                        help="Wait after Codex turn.completed before forcing process-tree cleanup.")
    parser.add_argument("--sandbox-mode", default="danger-full-access",
                        choices=("workspace-write", "danger-full-access"))
    parser.add_argument("--resume", action="store_true",
                        help="Skip runs with an existing batch-result.json.")
    parser.add_argument("--grade-only", action="store_true",
                        help="Regrade existing workspaces without calling Codex.")
    parser.add_argument("--grade-retries", type=int, default=1, choices=range(0, 4),
                        help="Retry transient Docker grading failures; default: 1 retry.")
    parser.add_argument("--grade-isolation", choices=("venv", "none"), default="venv",
                        help="Run official commands in an isolated system-site-packages venv.")
    parser.add_argument("--skip-grading", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args()


def resolve_powershell(explicit: Path | None) -> Path:
    if explicit is not None:
        candidate = explicit.expanduser().resolve()
        if not candidate.is_file():
            raise FileNotFoundError(f"PowerShell executable does not exist: {candidate}")
        return candidate

    bundled = (
        Path.home() / ".cache" / "codex-runtimes" / "codex-primary-runtime" /
        "dependencies" / "native" / "powershell" / "pwsh.exe"
    )
    candidates = [bundled]
    discovered = shutil.which("pwsh")
    if discovered:
        candidates.append(Path(discovered))
    for candidate in candidates:
        if candidate.is_file() and "WindowsApps" not in str(candidate):
            return candidate.resolve()
    raise FileNotFoundError(
        "No stable PowerShell executable found. Pass --powershell-executable explicitly; "
        "the WindowsApps PowerShell build is intentionally not selected."
    )


def load_tasks(benchmark_root: Path) -> list[Task]:
    test_root = benchmark_root / "test_files"
    difficulty_path = test_root / "task_difficulty.csv"
    actual = {path.name.casefold(): path.name for path in test_root.iterdir() if path.is_dir()}
    tasks: list[Task] = []
    with difficulty_path.open(newline="", encoding="utf-8-sig") as handle:
        for row in csv.DictReader(handle):
            source_name = row["task-name"].strip()
            name = actual.get(source_name.casefold())
            if name is None:
                raise ValueError(f"Difficulty manifest task is missing: {source_name}")
            tasks.append(Task(name=name, difficulty=row["Level"].strip().lower()))
    if len(tasks) != 104 or len({task.name.casefold() for task in tasks}) != 104:
        raise ValueError("Expected 104 unique tasks in task_difficulty.csv")
    return tasks


def select_tasks(args: argparse.Namespace, tasks: list[Task]) -> list[Task]:
    wanted_difficulties = set(args.difficulty)
    selected = [task for task in tasks if task.difficulty in wanted_difficulties]
    if args.task:
        wanted = {name.casefold() for name in args.task}
        selected = [task for task in selected if task.name.casefold() in wanted]
        found = {task.name.casefold() for task in selected}
        missing = sorted(wanted - found)
        if missing:
            raise ValueError(f"Requested tasks not found in selected difficulties: {missing}")
    if args.limit_tasks:
        selected = selected[: args.limit_tasks]
    return selected


def sync_saige_skills(repo_root: Path, codex_home: Path) -> None:
    source = repo_root / "saige-codex" / "plugins" / "saige" / "skills"
    target = codex_home / "skills"
    for name in ("progressive-task-decomposition", "progressive-message-fetching"):
        destination = target / name
        destination.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source / name / "SKILL.md", destination / "SKILL.md")


def validate(args: argparse.Namespace, repo_root: Path) -> None:
    required = (
        args.benchmark_root / "test_files" / "task_difficulty.csv",
        args.codex_home_root / "single" / "config.toml",
        args.codex_home_root / "saige" / "config.toml",
        args.codex_executable,
        args.powershell_executable,
        repo_root / "experiments" / "nl2repo" / "scripts" / "run_codex_task.ps1",
        repo_root / "experiments" / "nl2repo" / "scripts" / "patch_multi_agent_catalog.py",
    )
    missing = [str(path) for path in required if not path.exists()]
    if missing:
        raise FileNotFoundError("Missing required paths:\n" + "\n".join(missing))


def archive_incomplete_run(workspace_root: Path, run_root: Path) -> Path:
    workspace_root = workspace_root.resolve()
    resolved_run = run_root.resolve()
    try:
        resolved_run.relative_to(workspace_root)
    except ValueError as exc:
        raise ValueError(f"Refusing to archive outside workspace root: {resolved_run}") from exc

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    archive = run_root.with_name(f"{run_root.name}.incomplete-{stamp}")
    counter = 1
    while archive.exists():
        archive = run_root.with_name(f"{run_root.name}.incomplete-{stamp}-{counter}")
        counter += 1
    run_root.rename(archive)
    marker = {
        "archived_at": datetime.now().astimezone().isoformat(),
        "original_path": str(resolved_run),
        "reason": "resume found a non-empty run directory without batch-result.json",
    }
    (archive / "INCOMPLETE_RUN.json").write_text(
        json.dumps(marker, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(json.dumps({"archived_incomplete": str(archive)}, ensure_ascii=False), flush=True)
    return archive


def archive_previous_grading(output: Path) -> Path | None:
    artifacts = sorted(output.glob("official-*.log"))
    result_path = output / "batch-result.json"
    if result_path.exists():
        artifacts.append(result_path)
    if not artifacts:
        return None
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    archive = output / "grading-history" / stamp
    counter = 1
    while archive.exists():
        archive = output / "grading-history" / f"{stamp}-{counter}"
        counter += 1
    archive.mkdir(parents=True)
    for artifact in artifacts:
        shutil.copy2(artifact, archive / artifact.name)
    return archive


def rebuild_summary(args: argparse.Namespace) -> None:
    with SUMMARY_LOCK:
        results = []
        for result_path in args.workspace_root.glob("*/*/run/batch-result.json"):
            run_directory = result_path.parents[1].name
            if run_directory not in {
                f"{args.run_id}-single", f"{args.run_id}-saige"
            }:
                continue
            results.append(json.loads(result_path.read_text(encoding="utf-8")))
        results.sort(key=lambda item: (item.get("task", ""), item.get("method", "")))
        summary = args.workspace_root / f"{args.run_id}-summary.json"
        temporary = summary.with_suffix(".json.tmp")
        temporary.write_text(
            json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        temporary.replace(summary)


def load_task_metadata(benchmark_root: Path, task: Task) -> dict:
    task_root = benchmark_root / "test_files" / task.name
    return {
        "commands": json.loads((task_root / "test_commands.json").read_text(encoding="utf-8")),
        "test_files": json.loads((task_root / "test_files.json").read_text(encoding="utf-8")),
        "test_case_count": int((task_root / "test_case_count.txt").read_text().strip()),
    }


def remove_officially_excluded_files(workspace: Path, test_files: list[str]) -> None:
    for path in workspace.rglob("*"):
        if path.is_file() and path.name in PACKAGE_FILES:
            path.unlink()
    for relative in test_files:
        target = workspace / Path(relative)
        if target.is_dir():
            shutil.rmtree(target)
        elif target.exists():
            target.unlink()


def grading_copy_ignore(workspace: Path):
    """Exclude runner and disposable local artifacts from the Docker context."""
    workspace = workspace.resolve()
    root_only = {
        ".mails", ".venv", "venv", "env", ".tox", ".nox",
        "build", "dist",
    }
    anywhere = {
        "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache",
    }

    def ignore(directory: str, names: list[str]) -> set[str]:
        current = Path(directory).resolve()
        ignored = {name for name in names if name in anywhere}
        if current == workspace:
            ignored.update(name for name in names if name in root_only)
        ignored.update(name for name in names if name.endswith(".egg-info"))
        ignored.update(name for name in names if name.endswith((".pyc", ".pyo")))
        return ignored

    return ignore


def parse_pytest_output(text: str, total: int) -> dict:
    def total_matches(pattern: str) -> int:
        return sum(int(value) for value in re.findall(pattern, text, flags=re.IGNORECASE))
    passed = total_matches(r"(\d+)\s+passed")
    failed = total_matches(r"(\d+)\s+failed")
    errors = total_matches(r"(\d+)\s+errors?")
    return {
        "passed": passed,
        "failed": failed,
        "errors": errors,
        "total": total,
        "pass_rate": min(passed / total, 1.0) if total else 0.0,
    }


def command_stage(command: str) -> str:
    return "install" if re.search(r"(?:^|\s)(?:python\s+-m\s+)?pip\s+install(?:\s|$)", command) else "test"


def marked_shell_command(commands: list[str], isolation: str) -> str:
    parts = ["set +e"]
    if isolation == "venv":
        parts.extend([
            "echo __SAIGE_STAGE_START__:environment_setup",
            "python -m venv --system-site-packages /tmp/saige-grade-venv",
            "saige_status=$?",
            "echo __SAIGE_STAGE_END__:environment_setup:$saige_status",
            "[ $saige_status -eq 0 ] || exit $saige_status",
            ". /tmp/saige-grade-venv/bin/activate",
        ])
    for index, command in enumerate(commands):
        stage = f"{command_stage(command)}_{index}"
        parts.extend([
            f"echo __SAIGE_STAGE_START__:{stage}",
            command,
            "saige_status=$?",
            f"echo __SAIGE_STAGE_END__:{stage}:$saige_status",
            "[ $saige_status -eq 0 ] || exit $saige_status",
        ])
    return "; ".join(parts)


def classify_grading(build_code: int, run_code: int | None, build_text: str,
                     test_text: str, metrics: dict) -> dict:
    if build_code != 0:
        transient = bool(re.search(
            TRANSIENT_DOCKER_ERROR_PATTERN,
            build_text, flags=re.IGNORECASE,
        ))
        return {
            "grading_stage": "docker_build",
            "score_valid": False,
            "infrastructure_failure": True,
            "retryable_grading_failure": transient,
        }

    stage_matches = re.findall(r"__SAIGE_STAGE_END__:([^:\r\n]+):(\d+)", test_text)
    failed_stage = next((stage for stage, code in stage_matches if int(code) != 0), None)
    if failed_stage == "environment_setup":
        return {
            "grading_stage": "environment_setup",
            "score_valid": False,
            "infrastructure_failure": True,
            "retryable_grading_failure": False,
        }
    if failed_stage and failed_stage.startswith("install_"):
        residue_failure = bool(re.search(
            r"Egg-link .* does not match|No such file or directory: ['\"]/[^'\"]+['\"]|outside environment",
            test_text, flags=re.IGNORECASE,
        ))
        return {
            "grading_stage": "install",
            "score_valid": not residue_failure,
            "infrastructure_failure": residue_failure,
            "retryable_grading_failure": False,
        }
    if run_code not in (None, 0):
        collection_failure = bool(re.search(
            r"errors? during collection|ERROR collecting|collected 0 items|no tests ran",
            test_text, flags=re.IGNORECASE,
        ))
        return {
            "grading_stage": "test_collection" if collection_failure else "functional_test",
            "score_valid": True,
            "infrastructure_failure": False,
            "retryable_grading_failure": False,
        }
    return {
        "grading_stage": "passed" if metrics["pass_rate"] >= 1.0 else "functional_test",
        "score_valid": True,
        "infrastructure_failure": False,
        "retryable_grading_failure": False,
    }


def grade(args: argparse.Namespace, run: Run, workspace: Path, output: Path) -> dict:
    metadata = load_task_metadata(args.benchmark_root, run.task)
    context = output / "grade-context"
    copied = context / "workspace"
    if context.exists():
        shutil.rmtree(context)
    shutil.copytree(workspace, copied, ignore=grading_copy_ignore(workspace))
    remove_officially_excluded_files(copied, metadata["test_files"])

    image = f"ghcr.io/multimodal-art-projection/nl2repobench/{run.task.name}:1.0"
    tag_suffix = re.sub(r"[^a-z0-9_.-]", "-", f"{args.run_id}-{run.task.name}-{run.method}".lower())
    tag = f"saige-nl2repo-grade:{tag_suffix}"
    (context / "Dockerfile").write_text(
        f"FROM --platform=linux/amd64 {image}\n"
        "COPY workspace /workspace\nWORKDIR /workspace\n"
        "ENV PYTHONPATH=/workspace:$PYTHONPATH\n",
        encoding="utf-8",
    )
    build = None
    build_text = ""
    build_attempts = 0
    for attempt in range(args.grade_retries + 1):
        build_attempts = attempt + 1
        build = subprocess.run(
            ["docker", "build", "--platform", "linux/amd64", "-t", tag, str(context)],
            text=True, capture_output=True, encoding="utf-8",
        )
        attempt_text = build.stdout + build.stderr
        (output / f"official-build-attempt-{attempt + 1}.log").write_text(
            attempt_text, encoding="utf-8"
        )
        build_text += f"\n===== attempt {attempt + 1} =====\n{attempt_text}"
        if build.returncode == 0 or not re.search(
            TRANSIENT_DOCKER_ERROR_PATTERN,
            attempt_text, flags=re.IGNORECASE,
        ):
            break
    assert build is not None
    (output / "official-build.log").write_text(build_text, encoding="utf-8")
    grading = None
    grade_attempts = 0
    try:
        if build.returncode == 0:
            shell_command = marked_shell_command(metadata["commands"], args.grade_isolation)
            grade_text = ""
            for attempt in range(args.grade_retries + 1):
                grade_attempts = attempt + 1
                grading = subprocess.run(
                    ["docker", "run", "--rm", tag, "sh", "-lc", shell_command],
                    text=True, capture_output=True, encoding="utf-8",
                )
                attempt_text = grading.stdout + grading.stderr
                (output / f"official-test-attempt-{attempt + 1}.log").write_text(
                    attempt_text, encoding="utf-8"
                )
                grade_text += f"\n===== attempt {attempt + 1} =====\n{attempt_text}"
                transient = bool(re.search(
                    TRANSIENT_DOCKER_ERROR_PATTERN,
                    attempt_text, flags=re.IGNORECASE,
                ))
                if grading.returncode == 0 or not transient:
                    break
        else:
            grade_text = "Image build failed; see official-build.log.\n"
    finally:
        if build.returncode == 0:
            subprocess.run(["docker", "image", "rm", "-f", tag], capture_output=True)
        shutil.rmtree(context, ignore_errors=True)
    (output / "official-test.log").write_text(grade_text, encoding="utf-8")
    metrics = parse_pytest_output(grade_text, metadata["test_case_count"])
    classification = classify_grading(
        build.returncode,
        grading.returncode if grading else None,
        build_text,
        grade_text,
        metrics,
    )
    return {
        "official_test_exit_code": grading.returncode if grading else build.returncode,
        "grade_isolation": args.grade_isolation,
        "build_attempts": build_attempts,
        "grade_attempts": grade_attempts,
        **metrics,
        **classification,
    }


def run_one(args: argparse.Namespace, repo_root: Path, run: Run) -> dict:
    run_root = args.workspace_root / run.task.name / f"{args.run_id}-{run.method}"
    workspace = run_root / "workspace"
    output = run_root / "run"
    result_path = output / "batch-result.json"
    if args.grade_only:
        if not workspace.is_dir():
            raise FileNotFoundError(f"Existing workspace not found: {workspace}")
        output.mkdir(parents=True, exist_ok=True)
        if result_path.exists():
            result = json.loads(result_path.read_text(encoding="utf-8"))
        else:
            result = {
                "run_id": args.run_id, "task": run.task.name,
                "difficulty": run.task.difficulty, "method": run.method,
                "workspace": str(workspace.resolve()), "output": str(output.resolve()),
            }
        previous_grading = archive_previous_grading(output)
        result.update(grade(args, run, workspace, output))
        result["grade_only"] = True
        result["previous_grading_archived_to"] = (
            str(previous_grading.resolve()) if previous_grading else None
        )
        result_path.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
        rebuild_summary(args)
        return result
    if args.resume and result_path.exists():
        result = json.loads(result_path.read_text(encoding="utf-8"))
        result["resumed_skip"] = True
        rebuild_summary(args)
        return result
    if args.resume and run_root.exists() and any(run_root.iterdir()):
        archive_incomplete_run(args.workspace_root, run_root)
    if run_root.exists() and any(run_root.iterdir()):
        raise FileExistsError(f"Refusing to reuse non-empty run directory: {run_root}")
    workspace.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)

    runner = repo_root / "experiments" / "nl2repo" / "scripts" / "run_codex_task.ps1"
    prompt = repo_root / "experiments" / "nl2repo" / "prompts" / f"{run.method}.md"
    specification = args.benchmark_root / "test_files" / run.task.name / "start.md"
    command = [
        str(args.powershell_executable), "-NoProfile", "-NonInteractive",
        "-File", str(runner), "-Method", run.method,
        "-CodexHome", str(args.codex_home_root / run.method), "-Workspace", str(workspace),
        "-PromptTemplate", str(prompt), "-TaskSpecification", str(specification),
        "-OutputDirectory", str(output), "-CodexExecutable", str(args.codex_executable),
        "-AllowNonVSCodeTerminal", "-SandboxMode", args.sandbox_mode,
        "-MaxDurationSeconds", str(args.max_duration_seconds),
        "-IdleStopSeconds", str(args.idle_stop_seconds),
        "-TaskCompleteGraceSeconds", str(args.task_complete_grace_seconds),
    ]
    generation = subprocess.run(command, text=True, capture_output=True, encoding="utf-8")
    (output / "batch-generation.stdout.txt").write_text(generation.stdout, encoding="utf-8")
    (output / "batch-generation.stderr.txt").write_text(generation.stderr, encoding="utf-8")
    result = {
        "run_id": args.run_id, "task": run.task.name,
        "difficulty": run.task.difficulty, "method": run.method,
        "generation_exit_code": generation.returncode,
        "workspace": str(workspace.resolve()), "output": str(output.resolve()),
    }
    if not args.skip_grading:
        result.update(grade(args, run, workspace, output))
    result_path.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    rebuild_summary(args)
    return result


def run_task_pair(args: argparse.Namespace, repo_root: Path, task: Task) -> list[dict]:
    return [run_one(args, repo_root, Run(task, method)) for method in args.method]


def main() -> int:
    args = parse_args()
    args.powershell_executable = resolve_powershell(args.powershell_executable)
    repo_root = Path(__file__).resolve().parents[3]
    validate(args, repo_root)
    tasks = select_tasks(args, load_tasks(args.benchmark_root))
    plan = [Run(task, method) for task in tasks for method in args.method]
    counts = {level: sum(task.difficulty == level for task in tasks)
              for level in ("easy", "medium", "hard")}
    print(json.dumps({"tasks": len(tasks), "runs": len(plan), "counts": counts,
                      "methods": args.method}, ensure_ascii=False), flush=True)
    if args.dry_run:
        for run in plan:
            print(f"{run.task.difficulty},{run.task.name},{run.method}")
        return 0

    args.workspace_root.mkdir(parents=True, exist_ok=True)
    rebuild_summary(args)
    sync_saige_skills(repo_root, args.codex_home_root / "saige")
    patcher = repo_root / "experiments" / "nl2repo" / "scripts" / "patch_multi_agent_catalog.py"
    subprocess.run([sys.executable, str(patcher),
                    str(args.codex_home_root / "saige" / "cc-switch-model-catalog.json")], check=True)

    results: list[dict] = []
    with ThreadPoolExecutor(max_workers=args.max_parallel) as executor:
        futures = {executor.submit(run_task_pair, args, repo_root, task): task for task in tasks}
        for future in as_completed(futures):
            task = futures[future]
            try:
                pair_results = future.result()
            except Exception as exc:
                pair_results = [{"task": task.name, "difficulty": task.difficulty,
                                 "error": str(exc)}]
            results.extend(pair_results)
            for result in pair_results:
                print(json.dumps(result, ensure_ascii=False), flush=True)
    return 0 if all(item.get("official_test_exit_code", 0) == 0 and "error" not in item
                    for item in results) else 1


if __name__ == "__main__":
    sys.exit(main())
