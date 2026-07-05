from typing import Dict, List, Optional, Any, Type, Union, Callable
from dataclasses import dataclass, field
from datetime import datetime
import json
import re

from langchain.agents import create_agent
from langchain_openai import ChatOpenAI
from langchain.messages import HumanMessage, AIMessage, SystemMessage, ToolMessage
from langchain.agents.middleware import SummarizationMiddleware
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.base import BaseCheckpointSaver

from .tools import BaseTool
from .schema import AgentContext, AgentResponse, AgentStatus
from .base import BaseAgent


@dataclass
class AgentStatistics:
    """Statistics for agent execution."""
    total_calls: int = 0
    total_prompt_tokens: int = 0
    total_completion_tokens: int = 0
    total_tokens: int = 0
    
    def update(self, prompt_tokens: int, completion_tokens: int, total_tokens: int):
        self.total_calls += 1
        self.total_prompt_tokens += prompt_tokens
        self.total_completion_tokens += completion_tokens
        self.total_tokens += total_tokens
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "total_calls": self.total_calls,
            "total_prompt_tokens": self.total_prompt_tokens,
            "total_completion_tokens": self.total_completion_tokens,
            "total_tokens": self.total_tokens
        }


class OpenaiAgent(BaseAgent):
    """OpenAI Agent with memory and statistics tracking."""
    
    def __init__(
        self,
        agent_id: str,
        name: str,
        model: str,
        api_key: str,
        base_url: Optional[str] = None,
        instruction: Optional[str] = None,
        tools: Optional[List[BaseTool]] = None,
        temperature: float = 0.0,
        max_retries: int = 3,
        checkpointer: Optional[BaseCheckpointSaver] = None,
        summarization_config: Optional[Dict[str, Any]] = None,
        **kwargs
    ):
        # Core attributes
        self.agent_id = agent_id
        self.name = name
        self.model = model
        self.api_key = api_key
        self.base_url = base_url
        self.temperature = temperature
        self.kwargs = kwargs
        
        # Build instruction and tools from constants
        self.instruction = instruction
        self.tools = [tool.get_implementation() for tool in tools] if tools else []
        
        # Agent state
        self.status = AgentStatus.PENDING
        self.retry_count = 0
        self.max_retries = max_retries
        self._agent = None
        self._last_response: Optional[AgentResponse] = None
        
        # Statistics
        self.statistics = AgentStatistics()
        
        # Checkpointer and summarization
        self.checkpointer = checkpointer or InMemorySaver()
        self.summarization_config = summarization_config or {
            "trigger": [("messages", 15)],
            "keep": ("messages", 5)
        }
        
        # Initialize agent
        self._init_agent()
    
    def _init_agent(self):
        """Initialize LangChain agent with memory and summarization."""
        # Initialize model
        llm = ChatOpenAI(
            model=self.model,
            api_key=self.api_key,
            base_url=self.base_url,
            temperature=self.temperature,
        )
        
        # Build middleware
        middleware = []
        if self.summarization_config:
            try:
                middleware.append(
                    SummarizationMiddleware(
                        model=llm,
                        trigger=self.summarization_config["trigger"],
                        keep=self.summarization_config["keep"]
                    )
                )
            except ImportError:
                pass
        
        # Build agent
        agent_kwargs = {
            "model": llm,
            "tools": self.tools,
            "checkpointer": self.checkpointer,
            "system_prompt": self.instruction,
        }
        
        if middleware:
            agent_kwargs["middleware"] = middleware
        
        agent_kwargs.update(self.kwargs)
        self._agent = create_agent(**agent_kwargs)
    
    def _extract_token_usage(self, result: Dict[str, Any]) -> Dict[str, int]:
        """Extract token usage from execution result."""
        tokens = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
        
        try:
            for msg in result.get("messages", []):
                if hasattr(msg, 'response_metadata'):
                    metadata = msg.response_metadata
                    tokens["prompt_tokens"] += metadata.get("prompt_tokens", 0)
                    tokens["completion_tokens"] += metadata.get("completion_tokens", 0)
                    tokens["total_tokens"] += metadata.get("total_tokens", 0)
        except (AttributeError, KeyError, TypeError):
            pass
        
        return tokens
    
    def _parse_structured_response(self, content: str) -> Dict[str, Any]:
        """Parse JSON response from content."""
        try:
            json_match = re.search(r'\{.*\}', content, re.DOTALL)
            if json_match:
                return json.loads(json_match.group())
        except (json.JSONDecodeError, AttributeError):
            pass
        
        return {"raw_output": content}
    
    def execute(self, context: AgentContext) -> AgentResponse:
        """Execute agent with context."""
        self.status = AgentStatus.RUNNING
        token_usage = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
        
        try:
            # Build message
            content = context.root_message
            if context.new_message:
                content += f"\n{context.new_message}"
            
            # Execute with thread_id
            config = {"configurable": {"thread_id": self.agent_id}}
            response = self._agent.invoke(
                {"messages": [{"role": "user", "content": content}]},
                config=config
            )
            
            # Extract tokens
            token_usage = self._extract_token_usage(response)
            
            # Extract response
            messages = response.get("messages", [])
            if messages and isinstance(messages[-1], AIMessage):
                last_response = messages[-1].content
            elif messages and isinstance(messages[-1], dict):
                last_response = messages[-1].get("content", "")
            else:
                last_response = str(response)
            
            # Parse and build response
            self._last_response = self._parse_structured_response(last_response)
            
            self.status = self._last_response.result
            return response
            
        except Exception as e:
            self.status = AgentStatus.FAILED
            error_response = AgentResponse(
                result="failed",
                summary="Error occurred during execution",
                output=f"Error: {str(e)}"
            )
            self._last_response = error_response
            return error_response
        
        finally:
            self.statistics.update(
                prompt_tokens=token_usage["prompt_tokens"],
                completion_tokens=token_usage["completion_tokens"],
                total_tokens=token_usage["total_tokens"]
            )

    def get_status(self) -> AgentStatus:
        """Get current agent status."""
        return self.status

    def set_status(self, status: AgentStatus):
        """Set agent status."""
        self.status = status

    def get_statistics(self) -> Dict[str, Any]:
        """Get agent statistics."""
        return self.statistics.to_dict()
    
    def can_retry(self) -> bool:
        """Check if agent can be retried."""
        return self.retry_count < self.max_retries
    
    def reset_for_retry(self):
        """Reset agent state for retry."""
        self.status = AgentStatus.PENDING
        self.retry_count += 1
    
    def get_response(self) -> Optional[AgentResponse]:
        """Get last execution response."""
        return self._last_response
    
    def __repr__(self) -> str:
        return f"OpenaiAgent(id={self.agent_id}, name={self.name}, domain={self.session_domain}, status={self.status.value})"