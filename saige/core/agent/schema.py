from enum import Enum
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any, Type, Union


class AgentStatus(Enum):
    """Agent lifecycle states"""
    PENDING = "pending"
    RUNNING = "running"
    SUCCESS = "success"
    FAILED = "failed"
    WAITING = "waiting"
    DEAD = "dead"


@dataclass
class AgentContext:
    """
    Runtime context passed to Agent during execution.
    """
    instruction: str                            # Instruction for the agent
    root_message: str                          # Root system message
    new_message: Optional[str] = None          # Only passed on reactivation

@dataclass
class AgentResponse:
    """
    Structured response from Agent execution.
    """
    status: str                # Execution status
    summary: str               # Brief summary
    output: str                # Full output