import argparse
import logging
import os
import sys
from pathlib import Path
from typing import Any, Dict, Optional

import yaml

from saige.core.agent.schema import AgentStatus
from saige.core.bench_logging import BenchLogger, excerpt, json_safe
from saige.core.workflow import WorkFlow


def resolve_config_path(config_path: Optional[str] = None) -> str:
    if config_path:
        return config_path

    env_config = os.environ.get("SAIGE_CONFIG")
    if env_config:
        return env_config

    for candidate in ("config.yaml", "saige/config.yaml"):
        if os.path.exists(candidate):
            return candidate

    return "config.yaml"


def load_config(config_path: str = "config.yaml") -> Dict[str, Any]:
    """
    Load configuration from YAML file and inject environment variables.

    Args:
        config_path: Path to the YAML configuration file

    Returns:
        Configuration dictionary with environment variables injected

    Raises:
        FileNotFoundError: If config file doesn't exist
        yaml.YAMLError: If config file is malformed
    """
    if not os.path.exists(config_path):
        raise FileNotFoundError(f"Configuration file not found: {config_path}")

    with open(config_path, 'r', encoding='utf-8') as f:
        config = yaml.safe_load(f)

    if not config:
        raise ValueError(f"Empty or invalid configuration in {config_path}")

    config = inject_env_vars(config)

    return config


def inject_env_vars(config: Dict[str, Any]) -> Dict[str, Any]:
    """
    Recursively inject environment variables into configuration.

    Replaces placeholders like {ENV_VAR_NAME} with actual environment variable values.

    Args:
        config: Configuration dictionary (can be nested)

    Returns:
        Configuration with environment variables injected
    """
    if isinstance(config, dict):
        return {k: inject_env_vars(v) for k, v in config.items()}
    elif isinstance(config, list):
        return [inject_env_vars(item) for item in config]
    elif isinstance(config, str):
        if config.startswith('{') and config.endswith('}'):
            env_var_name = config[1:-1]
            return os.environ.get(env_var_name, config)
        return config
    else:
        return config


def setup_logging(level: str = "INFO") -> None:
    """
    Setup logging configuration.

    Args:
        level: Logging level (DEBUG, INFO, WARNING, ERROR)
    """
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run a SAIGE workflow.")
    parser.add_argument("--config", default=None, help="Path to workflow config YAML file")
    return parser.parse_args()


def build_response_payload(response: Any) -> Optional[Dict[str, Any]]:
    if response is None:
        return None
    return {
        "result": getattr(response, "result", None),
        "summary": getattr(response, "summary", None),
        "output": getattr(response, "output", None),
    }


def finish_with_exception(bench_logger: BenchLogger, error: BaseException, exit_code: int, status: str) -> None:
    exception_payload = bench_logger.exception_payload(error)
    bench_logger.event("run_exception", status=status, exit_code=exit_code, **exception_payload)
    bench_logger.bad_case("workflow_exception", reason=status, **exception_payload)
    bench_logger.finish_run(
        status=status,
        exit_code=exit_code,
        exception=exception_payload,
    )


def main() -> int:
    args = parse_args()
    setup_logging("INFO")
    logger = logging.getLogger(__name__)
    config_path = resolve_config_path(args.config)
    bench_logger: Optional[BenchLogger] = None

    try:
        logger.info(f"Loading configuration from {config_path}...")
        config = load_config(config_path)
        bench_logger = BenchLogger(config, config_path=str(Path(config_path).resolve()))
        bench_logger.event("run_started", config_path=str(Path(config_path).resolve()))

        logger.info(f"Task: {config.get('task_name')}")
        logger.info(f"Max iterations: {config.get('max_iterations')}")
        logger.info(f"Orchestrator platform: {config.get('orchestrator_config', {}).get('platform')}")
        logger.info(f"Agent model: {config.get('orchestrator_config', {}).get('agent_config', {}).get('model')}")

        logger.info("Initializing workflow...")
        workflow = WorkFlow(config, bench_logger=bench_logger)

        logger.info("Launching workflow...")
        final_status = workflow.launch()
        final_status_value = final_status.value if isinstance(final_status, AgentStatus) else str(final_status)
        success = final_status == AgentStatus.SUCCESS or final_status_value == AgentStatus.SUCCESS.value
        exit_code = 0 if success else 1

        logger.info(f"Workflow completed with status: {final_status_value}")

        stats = workflow.get_statistics()
        logger.info(f"Statistics: {stats}")

        response = workflow.get_task_response()
        response_payload = build_response_payload(response)
        if response and response.result:
            print("\n" + "="*60)
            print("FINAL RESPONSE:")
            print("="*60)
            print(response.result)
            print("="*60)

        if not success:
            bench_logger.bad_case(
                "workflow_failed",
                reason="final_status_not_success",
                status=final_status_value,
                statistics=stats,
                final_response={
                    **(response_payload or {}),
                    "output_excerpt": excerpt(response.output if response else None),
                },
            )
        elif response_payload is None:
            bench_logger.bad_case("empty_final_response", severity="warning", reason="missing_task_response")
        elif not response_payload.get("summary") or not response_payload.get("output"):
            bench_logger.bad_case(
                "malformed_agent_response",
                severity="warning",
                reason="missing_summary_or_output",
                final_response=response_payload,
            )

        bench_logger.event("run_finished", status=final_status_value, exit_code=exit_code)
        bench_logger.finish_run(
            status=final_status_value,
            exit_code=exit_code,
            log_file=config.get("log_file"),
            statistics=stats,
            final_response=json_safe(response_payload),
        )
        return exit_code

    except FileNotFoundError as e:
        logging.error(f"Configuration error: {e}")
        if bench_logger is None:
            bench_logger = BenchLogger({"task_name": None}, config_path=str(Path(config_path).resolve()))
        finish_with_exception(bench_logger, e, 1, "config_error")
        return 1
    except yaml.YAMLError as e:
        logging.error(f"YAML parsing error: {e}")
        if bench_logger is None:
            bench_logger = BenchLogger({"task_name": None}, config_path=str(Path(config_path).resolve()))
        finish_with_exception(bench_logger, e, 1, "config_error")
        return 1
    except ValueError as e:
        logging.error(f"Configuration validation error: {e}")
        if bench_logger is None:
            bench_logger = BenchLogger({"task_name": None}, config_path=str(Path(config_path).resolve()))
        finish_with_exception(bench_logger, e, 1, "config_error")
        return 1
    except Exception as e:
        logging.error(f"Unexpected error: {e}", exc_info=True)
        if bench_logger is None:
            bench_logger = BenchLogger({"task_name": None}, config_path=str(Path(config_path).resolve()))
        finish_with_exception(bench_logger, e, 1, "error")
        return 1


if __name__ == "__main__":
    sys.exit(main())
