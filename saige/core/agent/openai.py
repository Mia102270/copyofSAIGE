from typing import Dict, List, Optional, Any, Type, Union, Callable
from dataclasses import dataclass, field
from datetime import datetime
import json
import re
import copy

from langchain.agents import create_agent
from langchain_openai import ChatOpenAI
from langchain.messages import HumanMessage, AIMessage, SystemMessage, ToolMessage
from langchain.agents.middleware import SummarizationMiddleware
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.base import BaseCheckpointSaver

from .tools import BaseTool
from .skills import BaseSkill
from .schema import AgentContext, AgentResponse, AgentStatus
from .base import BaseAgent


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
    
    def _get_new_messages(self, result: Dict[str, Any]) -> List[Any]:
        """
        Get only new messages from the result by comparing with last result.
        
        Returns:
            List of new messages added since last execution
        """
        messages = result.get("messages", [])
        
        # If no last result, all messages are new
        if self._last_result is None:
            return messages
        
        # Get last messages from previous result
        last_messages = self._last_result.get("messages", [])
        
        # Find the first message in current messages that's not in last messages
        # Compare by id if available, otherwise by content and type
        new_messages = []
        last_ids = {getattr(msg, 'id', None) for msg in last_messages}
        
        for msg in messages:
            msg_id = getattr(msg, 'id', None)
            if msg_id and msg_id not in last_ids:
                new_messages.append(msg)
            elif not msg_id:
                # Fallback: check if message is in last_messages by content
                is_new = True
                for last_msg in last_messages:
                    if (type(msg) == type(last_msg) and 
                        getattr(msg, 'content', '') == getattr(last_msg, 'content', '')):
                        is_new = False
                        break
                if is_new:
                    new_messages.append(msg)
        
        return new_messages
    
    def _extract_token_usage_from_result(self, result: Dict[str, Any]) -> Dict[str, int]:
        """
        Extract token usage from execution result, only counting new messages.
        
        Returns:
            Dictionary with input_tokens, output_tokens, total_tokens
        """
        tokens = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
        
        try:
            # Get only new messages
            new_messages = self._get_new_messages(result)
            
            for msg in new_messages:
                if hasattr(msg, 'usage_metadata'):
                    # Extract from usage_metadata
                    usage = msg.usage_metadata
                    tokens["input_tokens"] += usage.get("input_tokens", 0)
                    tokens["output_tokens"] += usage.get("output_tokens", 0)
                    tokens["total_tokens"] += usage.get("total_tokens", 0)
                elif hasattr(msg, 'response_metadata'):
                    # Fallback: extract from response_metadata
                    metadata = msg.response_metadata
                    if 'token_usage' in metadata:
                        token_usage = metadata['token_usage']
                        tokens["input_tokens"] += token_usage.get("prompt_tokens", 0)
                        tokens["output_tokens"] += token_usage.get("completion_tokens", 0)
                        tokens["total_tokens"] += token_usage.get("total_tokens", 0)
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
    
    def _extract_final_response(self, result: Dict[str, Any]) -> str:
        """
        Extract the final response from the result.
        
        Gets the last AIMessage content, handling tool calls appropriately.
        """
        messages = result.get("messages", [])
        
        # Find the last AIMessage
        for msg in reversed(messages):
            if isinstance(msg, AIMessage):
                content = msg.content
                # If content is empty but has tool_calls, it's a tool call message
                if not content and hasattr(msg, 'tool_calls') and msg.tool_calls:
                    # Return empty string, the final response will be from the tool result
                    return ""
                return content
            elif isinstance(msg, dict):
                # Handle dict format
                if msg.get("type") == "ai" or msg.get("role") == "assistant":
                    return msg.get("content", "")
        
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
            
            # Extract token usage from new messages only
            token_usage = self._extract_token_usage_from_result(result)
            
            # Extract final response
            final_content = self._extract_final_response(result)
            
            # Parse structured response
            parsed_response = self._parse_structured_response(final_content)
            
            # Determine result status from parsed response or default
            result_status = parsed_response.get("result", "success")
            
            final_response = AgentResponse(
                result=result_status,
                summary=parsed_response.get("summary", ""),
                output=parsed_response.get("output", final_content)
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
        
        finally:
            self.statistics.update(
                input_tokens=token_usage["input_tokens"],
                output_tokens=token_usage["output_tokens"],
                total_tokens=token_usage["total_tokens"]
            )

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