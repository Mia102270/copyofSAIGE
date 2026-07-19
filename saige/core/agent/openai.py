from typing import Dict, List, Optional, Any, Type, Union, Callable
from dataclasses import dataclass, field
from datetime import datetime
import json
import re
import copy
import logging

from langchain.agents import create_agent
from langchain_openai import ChatOpenAI
from langchain.messages import HumanMessage, AIMessage, ToolMessage
from langchain.agents.middleware import SummarizationMiddleware, after_model
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.base import BaseCheckpointSaver

from .tools import BaseTool
from .skills import BaseSkill
from .schema import AgentContext, AgentResponse, AgentStatus
from .base import BaseAgent

# Configure logger
logger = logging.getLogger(__name__)


@dataclass
class AgentStatistics:
    """Statistics for agent execution."""
    total_calls: int = 0
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    total_tokens: int = 0
    
    def update(self, input_tokens: int, output_tokens: int, total_tokens: int):
        self.total_calls += 1
        self.total_input_tokens += input_tokens
        self.total_output_tokens += output_tokens
        self.total_tokens += total_tokens
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "total_calls": self.total_calls,
            "total_input_tokens": self.total_input_tokens,
            "total_output_tokens": self.total_output_tokens,
            "total_tokens": self.total_tokens
        }


class LoggingMiddleware:
    """
    Middleware for logging all message types and tracking token usage.
    Logs:
    - User messages (HumanMessage)
    - AI responses (AIMessage content)
    - Tool calls (AIMessage tool_calls)
    - Tool results (ToolMessage)
    - Token usage statistics
    """
    
    def __init__(self, agent_instance):
        """Initialize with reference to the agent for statistics updates."""
        self.agent = agent_instance
        self._current_tool_calls = []
        self._tool_results = {}
    
    def log_messages(self, state, runtime):
        """
        Log all messages and track token usage.
        This middleware runs after each model invocation.
        """
        messages = state.get("messages", [])
        if not messages:
            return None
        
        # Get the last message
        last_msg = messages[-1]
        
        # Log based on message type
        if isinstance(last_msg, HumanMessage):
            self._log_human_message(last_msg)
        
        elif isinstance(last_msg, AIMessage):
            self._log_ai_message(last_msg)
            self._track_token_usage(last_msg)
            self._log_tool_calls(last_msg)
        
        elif isinstance(last_msg, ToolMessage):
            self._log_tool_result(last_msg)
        
        return None
    
    def _log_human_message(self, message: HumanMessage):
        """Log human/user message."""
        content = message.content
        logger.info(f"👤 User Message: {content[:500]}{'...' if len(content) > 500 else ''}")
    
    def _log_ai_message(self, message: AIMessage):
        """Log AI message content."""
        content = message.content
        if content:
            logger.info(f"🤖 AI Response: {content[:500]}{'...' if len(content) > 500 else ''}")
    
    def _track_token_usage(self, message: AIMessage):
        """Track token usage from AIMessage metadata."""
        if hasattr(message, 'usage_metadata'):
            usage = message.usage_metadata
            input_tokens = usage.get("input_tokens", 0)
            output_tokens = usage.get("output_tokens", 0)
            total_tokens = usage.get("total_tokens", 0)
            
            # Update statistics
            self.agent.statistics.update(input_tokens, output_tokens, total_tokens)
            
            logger.info(f"📊 Token Usage: input={input_tokens}, output={output_tokens}, total={total_tokens}")
    
    def _log_tool_calls(self, message: AIMessage):
        """Log tool calls from AIMessage."""
        if hasattr(message, 'tool_calls') and message.tool_calls:
            tool_calls = message.tool_calls
            self._current_tool_calls = tool_calls
            
            for tool_call in tool_calls:
                tool_name = tool_call.get('name', 'unknown')
                tool_args = tool_call.get('args', {})
                tool_id = tool_call.get('id', 'unknown')
                
                logger.info(f"🔧 Tool Call: {tool_name}")
                logger.info(f"   Arguments: {json.dumps(tool_args, ensure_ascii=False)}")
                logger.info(f"   Tool ID: {tool_id}")
                
                # Store for matching with results
                self._tool_results[tool_id] = {
                    "name": tool_name,
                    "args": tool_args,
                    "result": None
                }
    
    def _log_tool_result(self, message: ToolMessage):
        """Log tool result."""
        tool_name = getattr(message, 'name', 'unknown')
        content = message.content
        tool_call_id = getattr(message, 'tool_call_id', 'unknown')
        
        logger.info(f"📊 Tool Result: {tool_name}")
        logger.info(f"   Result: {content[:500]}{'...' if len(content) > 500 else ''}")
        
        # Update stored result
        if tool_call_id in self._tool_results:
            self._tool_results[tool_call_id]["result"] = content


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
        skills: Optional[List[BaseSkill]] = None,
        temperature: float = 0.0,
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
        self.skills = [skill.get_implementation() for skill in skills] if skills else []
        
        # Agent state - removed status, retry_count, max_retries
        self._agent = None
        self._final_response: Optional[AgentResponse] = None
        self._last_result: Optional[Dict[str, Any]] = None  # Persist full invoke result
        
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
        
        # Add logging middleware (replaces ToolLoggingMiddleware)
        logging_middleware = LoggingMiddleware(self)

        @after_model
        def log_messages(state, runtime):
            return logging_middleware.log_messages(state, runtime)

        middleware.append(log_messages)
        
        # Combine base instruction with skills
        instruction_with_skills = self.instruction or ""
        if self.skills:
            skills_text = "\n".join(self.skills)
            instruction_with_skills = f"{instruction_with_skills}\n\n# Available Skills\n{skills_text}".strip()
        
        # Build agent
        agent_kwargs = {
            "model": llm,
            "tools": self.tools,
            "checkpointer": self.checkpointer,
            "system_prompt": instruction_with_skills,
        }
        
        if middleware:
            agent_kwargs["middleware"] = middleware
        
        agent_kwargs.update(self.kwargs)
        self._agent = create_agent(**agent_kwargs)
    
    def _parse_structured_response(self, content: str) -> Dict[str, Any]:
        """Parse JSON response from content."""
        if not content:
            return {}
        
        try:
            json_match = re.search(r'\{.*\}', content, re.DOTALL)
            if json_match:
                return json.loads(json_match.group())
        except (json.JSONDecodeError, AttributeError):
            pass
        
        return {}  # Return empty dict instead of raw_output

    def _extract_final_response(self, result: Dict[str, Any]) -> str:
        """
        Extract the final response from the result.
        """
        messages = result.get("messages", [])
        if not messages:
            return ""
        
        # Get the last message
        msg = messages[-1]
        
        # If it's an AIMessage, return its content
        if isinstance(msg, AIMessage):
            return msg.content or ""
        
        # Return empty string for any other case
        return ""
            
    def get_trajectory(self) -> str:
        """
        Get the execution trajectory from the last result.
        
        Returns:
            String representation of the execution trajectory
        """
        if self._last_result is None:
            return "No execution trajectory available."
        
        messages = self._last_result.get("messages", [])
        trajectory_lines = []
        
        for msg in messages:
            if isinstance(msg, HumanMessage):
                trajectory_lines.append(f"[User] {msg.content}")
            
            elif isinstance(msg, AIMessage):
                content = msg.content
                tool_calls = getattr(msg, 'tool_calls', [])
                
                if tool_calls:
                    # Tool call message
                    for tool_call in tool_calls:
                        tool_name = tool_call.get('name', 'unknown')
                        tool_args = tool_call.get('args', {})
                        trajectory_lines.append(f"[AI Tool Call] {tool_name}({json.dumps(tool_args, ensure_ascii=False)})")
                elif content:
                    # Regular message
                    trajectory_lines.append(f"[AI] {content}")
            
            elif isinstance(msg, ToolMessage):
                tool_name = getattr(msg, 'name', 'unknown')
                content = msg.content
                trajectory_lines.append(f"[Tool Result] {tool_name}: {content}")
            
            elif isinstance(msg, dict):
                # Handle dict format
                msg_type = msg.get("type") or msg.get("role")
                content = msg.get("content", "")
                
                if msg_type == "human" or msg_type == "user":
                    trajectory_lines.append(f"[User] {content}")
                elif msg_type == "ai" or msg_type == "assistant":
                    tool_calls = msg.get("tool_calls", [])
                    if tool_calls:
                        for tool_call in tool_calls:
                            tool_name = tool_call.get('name', 'unknown')
                            tool_args = tool_call.get('args', {})
                            trajectory_lines.append(f"[AI Tool Call] {tool_name}({json.dumps(tool_args, ensure_ascii=False)})")
                    elif content:
                        trajectory_lines.append(f"[AI] {content}")
                elif msg_type == "tool":
                    tool_name = msg.get("name", "unknown")
                    trajectory_lines.append(f"[Tool Result] {tool_name}: {content}")
        
        return "\n".join(trajectory_lines)
    
    def execute(self, context: AgentContext) -> AgentResponse:
        """Execute agent with context."""
        token_usage = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
        
        try:
            # Build message
            content = context.root_message
            if context.new_message:
                content += f"\n{context.new_message}"
            
            # Execute with thread_id
            config = {"configurable": {"thread_id": self.agent_id}}
            result = self._agent.invoke(
                {"messages": [{"role": "user", "content": content}]},
                config=config
            )
            
            # Persist the full result
            self._last_result = result
            
            # Extract final response
            final_content = self._extract_final_response(result)
            
            # Parse structured response
            parsed_response = self._parse_structured_response(final_content)
            
            final_response = AgentResponse(
                result=parsed_response.get("result"),
                summary=parsed_response.get("summary"),
                output=parsed_response.get("output")
            )
            
            self._final_response = final_response
            
            return final_response
            
        except Exception as e:
            error_response = AgentResponse(
                result="failed",
                summary="Error occurred during execution",
                output=f"Error: {str(e)}"
            )
            self._final_response = error_response
            return error_response

    def get_statistics(self) -> Dict[str, Any]:
        """Get agent statistics."""
        return self.statistics.to_dict()
    
    def get_response(self) -> Optional[AgentResponse]:
        """Get last execution response."""
        return self._final_response
    
    def get_last_result(self) -> Optional[Dict[str, Any]]:
        """Get the last full execution result."""
        return self._last_result
    
    def __repr__(self) -> str:
        return f"OpenaiAgent(id={self.agent_id}, name={self.name})"