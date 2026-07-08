from typing import Dict, List, Optional, Any
from langchain.tools import tool

from saige.core.orchestrator import Orchestrator
from saige.core.agent.tools import BaseTool, get_all_tool_names
from saige.core.agent.skills import get_all_skill_names
from saige.core.agent.schema import AgentStatus

class CreateAgentTool(BaseTool):
    """Tool for creating a new agent in the orchestrator."""
    
    @classmethod
    def get_name(cls) -> str:
        return "create_agent"
    
    @classmethod
    def get_description(cls) -> str:
        """Return the tool description as a string with parameter definition."""
        return f"""Create a new agent in the system.

This tool creates a new agent with a unique ID that can be used for task execution.
Agents are autonomous workers that can execute specific instructions and use tools.
Your final result and status will be automatically set to "waiting".

The new agent's session domain must be a sub-domain of your current domain.

Args:
    name (str): Name of the agent (e.g., "Planner", "Executor")
    session_domain (str): Session domain for the agent - must be a sub-domain of your current domain
    instruction (str, optional): Custom instruction for the agent
    tools (str, optional): List of tool names to give the agent, you can only assign tools that are registered in your context.
    skills (str, optional): List of skill names to give the agent, you can only assign skills that are registered in your context.

Returns:
    str: The created agent ID (e.g., "001") or error message.
"""

    def __init__(self, orchestrator: Orchestrator, agent_id: str):
        """
        Initialize the create agent tool.
        
        Args:
            orchestrator: Orchestrator instance to manage agents
            agent_id: ID of the agent that owns this tool
            
        Raises:
            ValueError: If agent_id is not found in orchestrator
        """
        self.orchestrator = orchestrator
        self.agent_id = agent_id
        
        # Validate that the agent exists
        if self.orchestrator.get_agent(agent_id) is None:
            raise ValueError(f"Agent '{agent_id}' not found in orchestrator")
    
    def get_implementation(self):
        """Return the tool implementation wrapped with LangChain @tool decorator."""
        
        @tool(self.__class__.get_name(), description=self.__class__.get_description())
        def create_agent(
            name: str,
            session_domain: str,
            instruction: Optional[str] = None,
            tools: Optional[list[str]] = None,
            skills: Optional[list[str]] = None
        ) -> str:
            try:
                # Set current agent to waiting state while creating a new agent
                self.orchestrator.set_agent_status(self.agent_id, AgentStatus.WAITING)
                
                # Get current agent's domain
                current_domain = self.orchestrator.get_agent_domain(self.agent_id)
                if current_domain is None:
                    raise ValueError(f"Current agent '{self.agent_id}' has no domain assigned")
                
                # Validate that session_domain is a sub-domain of current domain
                if not session_domain.startswith(current_domain + "."):
                    raise PermissionError(
                        f"New agent must be in a sub-domain of current domain '{current_domain}'."
                    )
                
                # Validate that all requested tools are registered
                registered_tools = get_all_tool_names()
                if tools:
                    invalid_tools = [tool for tool in tools if tool not in registered_tools]
                    if invalid_tools:
                        raise ValueError(f"Invalid tools requested: {', '.join(invalid_tools)}. Available tools: {', '.join(registered_tools)}")
                
                # Validate that all requested skills are registered
                registered_skills = get_all_skill_names()
                if skills:
                    invalid_skills = [skill for skill in skills if skill not in registered_skills]
                    if invalid_skills:
                        raise ValueError(f"Invalid skills requested: {', '.join(invalid_skills)}. Available skills: {', '.join(registered_skills)}")
                
                # Create agent with both tools and skills
                agent_id = self.orchestrator.create_agent(
                    name=name,
                    session_domain=session_domain,
                    instruction=instruction,
                    tools=tools,
                    skills=skills  # Pass skills to orchestrator
                )
                
                return f"✅ Agent created successfully\nAgent ID: {agent_id}\nName: {name}\nDomain: {session_domain}"
                
            except ValueError as e:
                return f"❌ Validation error: {str(e)}"
            except PermissionError as e:
                return f"❌ Permission error: {str(e)}"
            except Exception as e:
                return f"❌ Error creating agent: {str(e)}"
        
        return create_agent