from abc import ABC, abstractmethod
from typing import Dict, List, Optional, Any, Type, Union

from .tools import BaseTool
from .skills import BaseSkill
from .schema import AgentContext, AgentResponse, AgentStatus


class BaseAgent(ABC):
    """Base agent class."""
    
    def __init__(
        self,
        agent_id: str,
        name: str,
        model: str,
        instruction: Optional[str] = None,
        tools: Optional[List[BaseTool]] = None,
        skills: Optional[List[BaseSkill]] = None,
        **kwargs
    ):
        # Core attributes
        self.agent_id = agent_id
        self.name = name
        self.model = model
        self.instruction = instruction
        self.tools = [tool.get_implementation() for tool in tools] if tools else []
        self.skills = [skill.get_implementation() for skill in skills] if skills else []
        self.kwargs = kwargs
        
        self._agent = None
        self._last_response: Optional[Any] = None
        self._last_result: Optional[Dict[str, Any]] = None  # Persist full invoke result

        # Initialize agent
        self._init_agent()
        
    @abstractmethod    
    def _init_agent(self):
        """Initialize the LangChain agent."""
        pass
    
    @abstractmethod
    def execute(self, context: AgentContext) -> AgentResponse:
        """Execute agent with context."""
        pass
    
    def get_response(self) -> Optional[Any]:
        """Get the last execution response."""
        return self._last_response
    
    def __repr__(self) -> str:
        return f"OpenaiAgent(id={self.agent_id}, name={self.name})"