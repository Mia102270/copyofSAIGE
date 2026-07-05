import os
import sys
import yaml
import logging
from typing import Dict, Any

from saige.core.workflow import WorkFlow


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
    # Check if config file exists
    if not os.path.exists(config_path):
        raise FileNotFoundError(f"Configuration file not found: {config_path}")
    
    # Load YAML file
    with open(config_path, 'r', encoding='utf-8') as f:
        config = yaml.safe_load(f)
    
    if not config:
        raise ValueError(f"Empty or invalid configuration in {config_path}")
    
    # Inject environment variables into config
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
        # Check if string contains environment variable placeholder
        if config.startswith('{') and config.endswith('}'):
            # Extract environment variable name
            env_var_name = config[1:-1]
            # Get from environment or keep as is if not found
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


def main():
    """Main entry point."""
    try:
        # Setup logging
        setup_logging("INFO")
        logger = logging.getLogger(__name__)
        
        # Load configuration
        logger.info("Loading configuration from config.yaml...")
        config = load_config("config.yaml")
        
        # Print configuration summary (hide sensitive data)
        logger.info(f"Task: {config.get('task_name')}")
        logger.info(f"Max iterations: {config.get('max_iterations')}")
        logger.info(f"Orchestrator platform: {config.get('orchestrator_config', {}).get('platform')}")
        logger.info(f"Agent model: {config.get('orchestrator_config', {}).get('agent_config', {}).get('model')}")
        
        # Create and launch workflow
        logger.info("Initializing workflow...")
        workflow = WorkFlow(config)
        
        logger.info("Launching workflow...")
        final_status = workflow.launch()
        
        # Print results
        logger.info(f"Workflow completed with status: {final_status.value}")
        
        # Get and print statistics
        stats = workflow.get_statistics()
        logger.info(f"Statistics: {stats}")
        
        # Get root agent response if available
        response = workflow.get_root_response()
        if response and response.result:
            print("\n" + "="*60)
            print("FINAL RESPONSE:")
            print("="*60)
            print(response.result)
            print("="*60)
        
        # Exit with appropriate code
        sys.exit(0 if final_status.value == "SUCCESS" else 1)
        
    except FileNotFoundError as e:
        logging.error(f"Configuration error: {e}")
        sys.exit(1)
    except yaml.YAMLError as e:
        logging.error(f"YAML parsing error: {e}")
        sys.exit(1)
    except ValueError as e:
        logging.error(f"Configuration validation error: {e}")
        sys.exit(1)
    except Exception as e:
        logging.error(f"Unexpected error: {e}", exc_info=True)
        sys.exit(1)


if __name__ == "__main__":
    main()