from typing import Dict, List, Optional, Any
from langchain.tools import tool

from saige.core.orchestrator import Orchestrator
from saige.core.agent.tools import BaseTool
from saige.core.agent.schema import AgentStatus


class PullMessageTool(BaseTool):
    """Tool for pulling messages/information from other agents."""
    
    @classmethod
    def get_name(cls) -> str:
        return "pull_message"
    
    @classmethod
    def get_description(cls) -> str:
        """Return the tool description as a string with parameter definition."""
        return f"""Pull information from other visible agents.

This tool allows an agent to retrieve information from other agents in visible domains.
The information can be retrieved in two formats:
- Full output: Complete response from the target agent
- Summary: Brief summary of the target agent's response
You can only pull messages from agents that are visible to you.

Args:
    agent_ids_full (list[str], optional): List of agent IDs to pull full outputs from
    agent_ids_summary (list[str], optional): List of agent IDs to pull summaries from

Returns:
    str: Formatted message containing the pulled information from all requested agents.
"""
    
    def __init__(self, orchestrator: Orchestrator, agent_id: str):
        """
        Initialize the pull message tool.
        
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
    
    def _is_agent_visible(self, target_agent_id: str) -> bool:
        """
        Check if a target agent is visible from the current agent's domain.
        
        Args:
            target_agent_id: ID of the target agent to check
            
        Returns:
            True if the target agent is visible, False otherwise
        """
        if not self.orchestrator:
            return False
        
        # Get current agent's domain
        current_domain = self.orchestrator.get_agent_domain(self.agent_id)
        if current_domain is None:
            return False
        
        # Get all visible agents from current domain
        visible_agents = self.orchestrator.get_visible_agents(current_domain)
        
        return target_agent_id in visible_agents
    
    def _get_agent_info(self, target_agent_id: str, include_output: bool = True, include_summary: bool = False) -> str:
        """
        Get formatted information from a target agent.
        
        Args:
            target_agent_id: ID of the target agent
            include_output: Whether to include the full output
            include_summary: Whether to include the summary
            
        Returns:
            Formatted string with agent information
        """
        # Get the agent instance
        agent = self.orchestrator.get_agent(target_agent_id)
        if agent is None:
            return f"⚠️ Agent '{target_agent_id}' not found"
        
        # Get the agent's latest response
        response = self.orchestrator.get_agent_response(target_agent_id)
        if response is None:
            return f"⚠️ Agent '{target_agent_id}' has no response yet"
        
        # Get agent info
        agent_name = agent.name
        agent_domain = self.orchestrator.get_agent_domain(target_agent_id) or "unknown"
        agent_status = self.orchestrator.get_agent_status(target_agent_id)
        status_str = agent_status.value if agent_status else "unknown"
        
        # Build info string
        lines = []
        lines.append(f"Agent ID: {target_agent_id}")
        lines.append(f"Name: {agent_name}")
        lines.append(f"Domain: {agent_domain}")
        lines.append(f"Status: {status_str}")
        
        if include_output and response.output:
            lines.append(f"Output: {response.output}")
        
        if include_summary and response.summary:
            lines.append(f"Summary: {response.summary}")
        
        return "\n".join(lines)
    
    def get_implementation(self):
        """Return the tool implementation wrapped with LangChain @tool decorator."""
        
        @tool(self.__class__.get_name(), description=self.__class__.get_description())
        def pull_message(
            agent_ids_full: Optional[list[str]] = None,
            agent_ids_summary: Optional[list[str]] = None
        ) -> str:
            try:
                # Initialize result parts
                result_parts = []
                error_messages = []
                
                # Collect all agent IDs to check for duplicates
                all_requested_ids = set()
                if agent_ids_full:
                    all_requested_ids.update(agent_ids_full)
                if agent_ids_summary:
                    all_requested_ids.update(agent_ids_summary)
                
                # Check if any agent IDs were provided
                if not all_requested_ids:
                    return "⚠️ No agent IDs provided. Please specify agent_ids_full and/or agent_ids_summary."
                
                # Validate each agent and check visibility
                invalid_agents = []
                invisible_agents = []
                for target_id in all_requested_ids:
                    # Check if agent exists
                    agent = self.orchestrator.get_agent(target_id)
                    if agent is None:
                        invalid_agents.append(target_id)
                        continue
                    
                    # Check if agent is visible
                    if not self._is_agent_visible(target_id):
                        invisible_agents.append(target_id)
                        continue
                
                # Report invalid agents
                if invalid_agents:
                    error_messages.append(f"❌ Agents not found: {', '.join(invalid_agents)}")
                
                # Report invisible agents
                if invisible_agents:
                    error_messages.append(
                        f"❌ Agents not visible from domain '{self.orchestrator.get_agent_domain(self.agent_id)}': "
                        f"{', '.join(invisible_agents)}"
                    )
                
                if error_messages:
                    return "\n".join(error_messages)
                
                # Pull full outputs
                if agent_ids_full:
                    result_parts.append("=== Full Outputs ===")
                    for target_id in agent_ids_full:
                        if target_id == self.agent_id:
                            result_parts.append(f"\n⚠️ Cannot pull message from self (agent {self.agent_id})")
                            continue
                        
                        info = self._get_agent_info(target_id, include_output=True, include_summary=False)
                        result_parts.append(info)
                
                # Pull summaries
                if agent_ids_summary:
                    result_parts.append("=== Summaries ===")
                    for target_id in agent_ids_summary:
                        if target_id == self.agent_id:
                            result_parts.append(f"\n⚠️ Cannot pull message from self (agent {self.agent_id})")
                            continue
                        
                        info = self._get_agent_info(target_id, include_output=False, include_summary=True)
                        result_parts.append(info)
                
                return "\n".join(result_parts) if result_parts else "No information retrieved."
                
            except ValueError as e:
                return f"❌ Validation error: {str(e)}"
            except PermissionError as e:
                return f"❌ Permission error: {str(e)}"
            except Exception as e:
                return f"❌ Error pulling messages: {str(e)}"
        
        return pull_message