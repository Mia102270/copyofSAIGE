import copy
import time
from pathlib import Path
from typing import Any, Optional

from saige.core.agent.schema import AgentStatus
from saige.core.agent.tools.base import BaseTool, tool
from saige.core.bench_logging import BenchLogger, excerpt, json_safe
from saige.core.workflow import WorkFlow
from saige.main import load_config

try:
    from terminal_bench.agents.base_agent import AgentResult, BaseAgent as TerminalBenchBaseAgent, FailureMode
    from terminal_bench.terminal.tmux_session import TmuxSession
except ImportError as exc:
    raise ImportError("terminal-bench is required to use SaigeTerminalBenchAgent") from exc


class TerminalBenchTmuxTool(BaseTool):
    def __init__(
        self,
        session: TmuxSession,
        timeout_sec: float = 180.0,
        max_output_chars: int = 12000,
        bench_logger: Optional[BenchLogger] = None,
    ):
        self.session = session
        self.timeout_sec = timeout_sec
        self.max_output_chars = max_output_chars
        self.bench_logger = bench_logger

    @classmethod
    def get_name(cls) -> str:
        return "tbench_terminal"

    @classmethod
    def get_description(cls) -> str:
        return (
            "Run a non-interactive shell command inside the Terminal-Bench task container and return terminal output. "
            "Use this for all environment inspection, file edits, and verification. Do not use host shell tools."
        )

    def _truncate(self, output: str) -> str:
        if len(output) <= self.max_output_chars:
            return output
        return output[-self.max_output_chars:] + "\n[output truncated]"

    def get_implementation(self):
        @tool(self.__class__.get_name(), description=self.__class__.get_description())
        def run_terminal_command(command: str, timeout_sec: Optional[float] = None) -> str:
            if not command or not command.strip():
                return "No command provided."

            max_timeout = timeout_sec if timeout_sec is not None else self.timeout_sec
            started = time.perf_counter()
            if self.bench_logger:
                self.bench_logger.event(
                    "tbench_command_started",
                    command_excerpt=excerpt(command),
                    timeout_sec=max_timeout,
                )
            try:
                self.session.send_keys([command, "Enter"], block=True, max_timeout_sec=max_timeout)
                output = self.session.get_incremental_output() or self.session.capture_pane(capture_entire=False)
                duration = time.perf_counter() - started
                truncated_output = self._truncate(output or "")
                if self.bench_logger:
                    self.bench_logger.event(
                        "tbench_command_finished",
                        command_excerpt=excerpt(command),
                        timeout_sec=max_timeout,
                        duration_seconds=duration,
                        output_excerpt=excerpt(truncated_output),
                    )
                return truncated_output
            except Exception as exc:
                duration = time.perf_counter() - started
                try:
                    pane = self.session.capture_pane(capture_entire=False)
                except Exception:
                    pane = ""
                result = self._truncate(f"Command failed: {type(exc).__name__}: {exc}\n{pane}")
                if self.bench_logger:
                    self.bench_logger.bad_case(
                        "tbench_command_failed",
                        reason="tmux_command_exception",
                        command_excerpt=excerpt(command),
                        timeout_sec=max_timeout,
                        duration_seconds=duration,
                        exception_type=type(exc).__name__,
                        exception_message=str(exc),
                        output_excerpt=excerpt(result),
                    )
                return result

        return run_terminal_command


class SaigeTerminalBenchAgent(TerminalBenchBaseAgent):
    def __init__(
        self,
        config_path: str = "/home/eridanus/SAIGE/saige/config_terminal_bench.yaml",
        model_name: Optional[str] = None,
        command_timeout_sec: Optional[float] = None,
        max_output_chars: Optional[int] = None,
        **kwargs: Any,
    ):
        super().__init__(**kwargs)
        self.config_path = config_path
        self.model_name = model_name
        self.command_timeout_sec = command_timeout_sec
        self.max_output_chars = max_output_chars

    @staticmethod
    def name() -> str:
        return "saige"

    def _task_id_from_logging_dir(self, logging_dir: Optional[Path]) -> Optional[str]:
        if logging_dir is None:
            return None
        parts = Path(logging_dir).parts
        if len(parts) < 2:
            return None
        return parts[-3] if parts[-1] == "agent-logs" and len(parts) >= 3 else None

    def _build_config(
        self,
        instruction: str,
        session: TmuxSession,
        logging_dir: Optional[Path],
        bench_logger: Optional[BenchLogger],
    ) -> dict[str, Any]:
        config = copy.deepcopy(load_config(self.config_path))
        tbench_config = config.get("terminal_bench", {}) or {}
        timeout_sec = self.command_timeout_sec or float(tbench_config.get("command_timeout_sec", 180.0))
        max_output_chars = self.max_output_chars or int(tbench_config.get("max_output_chars", 12000))
        tool_name = tbench_config.get("terminal_tool_name", "tbench_terminal")

        config["task_name"] = "terminal_bench"
        config["max_workers"] = 1
        if logging_dir is not None:
            config["log_file"] = str(Path(logging_dir) / "saige_workflow_log.json")
            bench_config = config.setdefault("bench", {})
            bench_config.update(
                {
                    "enabled": True,
                    "artifacts_dir": str(Path(logging_dir) / "saige_bench"),
                    "events_file": "events.jsonl",
                    "bad_cases_file": "bad_cases.jsonl",
                    "run_file": "run.json",
                    "task_id": self._task_id_from_logging_dir(logging_dir),
                }
            )

        orchestrator_config = config.setdefault("orchestrator_config", {})
        if self.model_name:
            orchestrator_config.setdefault("agent_config", {})["model"] = self.model_name
        orchestrator_config["runtime_tools"] = {
            tool_name: TerminalBenchTmuxTool(
                session=session,
                timeout_sec=timeout_sec,
                max_output_chars=max_output_chars,
                bench_logger=bench_logger,
            )
        }

        instruction_template = tbench_config.get("instruction_template", "{instruction}")
        agent_instruction = instruction_template.format(instruction=instruction)
        initial_agents = config.setdefault("initial_agents", [])
        if not initial_agents:
            initial_agents.append({"name": "terminal_bench_agent", "tools": [tool_name], "skills": []})
        initial_agents[0].update(
            {
                "name": initial_agents[0].get("name", "terminal_bench_agent"),
                "domain": "root.terminal_bench",
                "instruction": agent_instruction,
                "tools": [tool_name],
                "skills": initial_agents[0].get("skills", []),
            }
        )
        return config

    def perform_task(
        self,
        instruction: str,
        session: TmuxSession,
        logging_dir: Path | None = None,
    ) -> AgentResult:
        rendered_instruction = self._render_instruction(instruction)
        started = time.perf_counter()
        bench_logger: Optional[BenchLogger] = None
        try:
            config = self._build_config(rendered_instruction, session, logging_dir, bench_logger=None)
            bench_logger = BenchLogger(config, config_path=self.config_path)
            config = self._build_config(rendered_instruction, session, logging_dir, bench_logger=bench_logger)
            if bench_logger.enabled:
                bench_logger.bad_cases_path.touch(exist_ok=True)
            bench_logger.event(
                "adapter_started",
                config_path=self.config_path,
                logging_dir=str(logging_dir) if logging_dir is not None else None,
                instruction_excerpt=excerpt(rendered_instruction),
            )
            bench_logger.event("workflow_started")
            workflow = WorkFlow(config, bench_logger=bench_logger)
            final_status = workflow.launch()
            final_status_value = final_status.value if isinstance(final_status, AgentStatus) else str(final_status)
            stats = workflow.get_statistics()
            response = workflow.get_task_response()
            response_payload = None
            if response is not None:
                response_payload = {
                    "result": getattr(response, "result", None),
                    "summary": getattr(response, "summary", None),
                    "output_excerpt": excerpt(getattr(response, "output", None)),
                }
            agent_stats = stats.get("agent_statistics", {})
            total_input_tokens = sum(item.get("total_input_tokens", 0) for item in agent_stats.values())
            total_output_tokens = sum(item.get("total_output_tokens", 0) for item in agent_stats.values())
            duration = time.perf_counter() - started
            success = final_status == AgentStatus.SUCCESS or final_status_value == AgentStatus.SUCCESS.value
            terminal_failure_mode = FailureMode.NONE if success else FailureMode.UNKNOWN
            bench_logger.event(
                "workflow_finished",
                status=final_status_value,
                duration_seconds=duration,
                statistics=stats,
                final_response=json_safe(response_payload),
            )
            if not success:
                bench_logger.bad_case(
                    "workflow_failed",
                    reason="final_status_not_success",
                    status=final_status_value,
                    statistics=stats,
                    final_response=json_safe(response_payload),
                )
            bench_logger.event(
                "adapter_returned",
                failure_mode=terminal_failure_mode,
                total_input_tokens=total_input_tokens,
                total_output_tokens=total_output_tokens,
                duration_seconds=duration,
            )
            bench_logger.finish_run(
                status=final_status_value,
                failure_mode=terminal_failure_mode,
                duration_seconds=duration,
                total_input_tokens=total_input_tokens,
                total_output_tokens=total_output_tokens,
                statistics=stats,
                final_response=json_safe(response_payload),
            )
            return AgentResult(
                total_input_tokens=total_input_tokens,
                total_output_tokens=total_output_tokens,
                failure_mode=terminal_failure_mode,
            )
        except Exception as exc:
            if bench_logger is not None:
                exception_payload = bench_logger.exception_payload(exc)
                bench_logger.event("adapter_exception", **exception_payload)
                bench_logger.bad_case("adapter_exception", reason="perform_task_exception", **exception_payload)
                bench_logger.finish_run(status="adapter_exception", failure_mode=FailureMode.UNKNOWN, exception=exception_payload)
            return AgentResult(failure_mode=FailureMode.UNKNOWN)
