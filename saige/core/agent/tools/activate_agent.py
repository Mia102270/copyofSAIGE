from typing import Dict, List, Optional, Any
from langchain.tools import tool

from saige.core.orchestrator import Orchestrator
from saige.core.agent.tools import BaseTool
from saige.core.agent.schema import AgentStatus


class ActivateAgentTool(BaseTool):
    """Tool for activating an agent with a new message."""

    @classmethod
    def get_name(cls) -> str:
        return "activate_agent"
    
    @classmethod
    def get_description(cls) -> str:
        """Return the tool description as a string with parameter definition."""
        return f"""Activate an existing agent with a new message.

This tool wakes up an agent and provides it with new input for execution.
The agent will process the message and can execute its assigned tasks.
Your final result and status will be automatically set to "waiting".

You can only activate agents that are in:
- Sub-domains of your current session domain (children)
- Sibling domains (same parent domain)
- Your own domain

Args:
    agent_id (str): ID of the agent to activate (e.g., "001")
    new_message (str): New message/task to give the agent

Returns:
    str: Activation status and agent info, or error message.
"""
    
    def __init__(self, orchestrator: Orchestrator, agent_id: str):
        """
        Initialize the activate agent tool.
        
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
    
    def _is_allowed_domain(self, target_domain: str) -> bool:
        """
        Check if the target domain is accessible from the current agent's domain.
        
        Allowed:
        - Current agent's own domain
        - Sub-domains (children)
        - Sibling domains (same parent)
        
        Not allowed:
        - Parent domains
        - Domains outside the current hierarchy
        """
        # Get current agent's domain
        current_domain = self.orchestrator.get_agent_domain(self.agent_id)
        if current_domain is None:
            return False
        
        # If same domain, allowed
        if target_domain == current_domain:
            return True
        
        # Check if target is a sub-domain (child) of current domain
        if target_domain.startswith(current_domain + "."):
            return True
        
        # Check if target is a sibling domain (same parent)
        current_parent = self.orchestrator._get_parent_domain(current_domain)
        target_parent = self.orchestrator._get_parent_domain(target_domain)
        
        if current_parent is not None and current_parent == target_parent:
            return True
        
        return False
    
    def get_implementation(self):
        """Return the tool implementation wrapped with LangChain @tool decorator."""
        
        @tool(self.__class__.get_name(), description=self.__class__.get_description())
        def activate_agent(agent_id: str, new_message: str) -> str:
            try:
                # Set current agent to waiting state while activating a new agent
                self.orchestrator.set_agent_status(self.agent_id, AgentStatus.WAITING)
                
                # Check if target agent exists
                target_agent = self.orchestrator.get_agent(agent_id)
                if target_agent is None:
                    raise ValueError(f"Agent '{agent_id}' not found")
                
                # Check domain permissions
                target_domain = self.orchestrator.get_agent_domain(agent_id)
                if target_domain is None:
                    raise ValueError(f"Agent '{agent_id}' has no domain assigned")
                
                if not self._is_allowed_domain(target_domain):
                    raise PermissionError(
                        f"Cannot activate agent '{agent_id}' in domain '{target_domain}'. Only sub-domains, sibling domains, and same domain are allowed."
                    )
                
                # Activate agent
                agent = self.orchestrator.activate_agent(agent_id, new_message)
                
                if agent is None:
                    raise RuntimeError(f"Failed to activate agent '{agent_id}'")
                
                # Get agent info
                agent_name = agent.name
                agent_domain = self.orchestrator.get_agent_domain(agent_id)
                
                return f"✅ Agent activated successfully\nAgent ID: {agent_id}\nName: {agent_name}\nDomain: {agent_domain}"
                
            except ValueError as e:
                return f"❌ Validation error: {str(e)}"
            except PermissionError as e:
                return f"❌ Permission error: {str(e)}"
            except RuntimeError as e:
                return f"❌ Runtime error: {str(e)}"
            except Exception as e:
                return f"❌ Error activating agent: {str(e)}"
        
        return activate_agent