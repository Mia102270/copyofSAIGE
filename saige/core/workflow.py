from typing import Dict, List, Optional, Set, Tuple, Any
import logging

from saige.core.agent.base import BaseAgent
from saige.core.agent.schema import AgentContext, AgentResponse, AgentStatus
from saige.core.orchestrator import Orchestrator


class WorkFlow:
    """
    Workflow orchestrator that manages the iterative execution loop.
    
    Responsibilities:
    - Initialize orchestrator with configuration
    - Create initial agent with task instruction
    - Execute iterative scheduling loop
    - Monitor termination conditions
    """
    
    def __init__(self, workflow_config: Dict[str, Any]):
        """
        Initialize workflow with configuration.
        
        Args:
            workflow_config: Configuration dictionary containing:
                - task_name: Name of the task (e.g., "analyze_data")
                - task_description: Description of the task
                - orchestrator_config: Configuration for Orchestrator
                - max_iterations: Maximum iterations before forced stop (default: 1000)
        """
        self.config = workflow_config
        
        # Extract task info
        self.task_name = workflow_config.get("task_name")
        self.task_description = workflow_config.get("task_description")
        self.orchestrator_config = workflow_config.get("orchestrator_config", {})
        self.max_iterations = workflow_config.get("max_iterations", 1000)
        
        # Validate required config
        if not self.task_name:
            raise ValueError("'task_name' is required in workflow_config")
        if not self.task_description:
            raise ValueError("'task_description' is required in workflow_config")
        if not self.orchestrator_config:
            raise ValueError("'orchestrator_config' is required in workflow_config")
        
        # Initialize state
        self.orchestrator: Optional[Orchestrator] = None
        self.root_agent_id: Optional[str] = None
        self._iteration_count = 0
        self.logger = logging.getLogger(__name__)
        
        # Initialize workflow
        self._initialize()
    
    def _initialize(self) -> None:
        """
        Initialize orchestrator and create root agent.
        
        This sets up:
        1. Orchestrator with provided config
        2. Root agent with task instruction in domain "root.{task_name}"
        """
        # Create orchestrator
        self.orchestrator = Orchestrator(self.orchestrator_config)
        
        # Build root domain
        root_domain = f"root.{self.task_name}"
        
        # Create root agent with task description as instruction
        # Agent ID will be auto-generated as "001", "002", etc.
        self.root_agent_id = self.orchestrator.create_agent(
            name=f"{self.task_name}_agent",
            session_domain=root_domain,
            instruction=self.task_description
        )
        
        self.logger.info(
            f"Workflow initialized: task='{self.task_name}', "
            f"root_agent_id='{self.root_agent_id}', "
            f"domain='{root_domain}'"
        )
    
    def _check_termination(self) -> bool:
        """
        Check if workflow should terminate.
        
        Termination condition:
        - Root agent status is SUCCESS or FAILED
        
        Returns:
            True if workflow should terminate, False otherwise
        """
        if not self.orchestrator or not self.root_agent_id:
            return True
        
        # Get root agent
        root_agent = self.orchestrator.get_agent(self.root_agent_id)
        if root_agent is None:
            return True
        
        # Check root agent status
        status = root_agent.status
        return status in [AgentStatus.SUCCESS, AgentStatus.FAILED]
    
    def _check_subdomain_completion(self) -> None:
        """
        Check if all agents in subdomains have completed.
        
        If all agents in a subdomain are in terminal states (SUCCESS or FAILED),
        the parent domain agent should be reactivated.
        """
        if not self.orchestrator:
            return
        
        # Get all agents by domain
        domain_agents = self.orchestrator.get_domain_agents()
        
        # Track which domains need reactivation
        domains_to_activate = set()
        
        # Check each domain
        for domain, agent_ids in domain_agents.items():
            # Skip root domain
            if domain == self.orchestrator.root_domain:
                continue
            
            # Check if all agents in this domain are terminal
            all_terminal = True
            for agent_id in agent_ids:
                agent = self.orchestrator.get_agent(agent_id)
                if agent and agent.status not in [AgentStatus.SUCCESS, AgentStatus.FAILED]:
                    all_terminal = False
                    break
            
            # If all terminal, the parent domain agent should be reactivated
            if all_terminal and agent_ids:
                parent_domain = self.orchestrator._get_parent_domain(domain)
                if parent_domain:
                    domains_to_activate.add(parent_domain)
        
        # Reactivate agents in domains that need it
        for domain in domains_to_activate:
            agents = self.orchestrator.get_agents_by_domain(domain)
            for agent in agents:
                # Reactivate with a message about subdomain completion
                agent_id = agent.agent_id
                message = f"All agents in subdomain completed. Review their outputs."
                self.orchestrator.activate_agent(agent_id, message)
                self.logger.debug(f"Reactivated agent {agent_id} in domain {domain}")
    
    def _get_next_agent(self) -> Optional[str]:
        """
        Get the next agent to execute from the orchestrator.
        
        Priority:
        1. PENDING agents (depth descending, then creation order)
        2. RUNNING agents (depth descending, then creation order)
        
        Returns:
            Agent ID of the next agent to execute, or None if none available
        """
        if not self.orchestrator:
            return None
        
        # Get all agents
        all_agents = self.orchestrator.get_all_agents()
        
        # Separate by status
        pending_agents = []
        running_agents = []
        
        for agent_id, agent in all_agents.items():
            if agent.status == AgentStatus.PENDING:
                pending_agents.append(agent_id)
            elif agent.status == AgentStatus.RUNNING:
                running_agents.append(agent_id)
        
        # Sort PENDING agents by domain depth (descending) then creation order
        pending_agents.sort(
            key=lambda agent_id: (
                -self.orchestrator._get_depth(
                    self.orchestrator.get_agent_domain(agent_id) or ""
                ),
                int(agent_id)  # Agent ID is sequential: "001", "002", ...
            )
        )
        
        # Sort RUNNING agents similarly
        running_agents.sort(
            key=lambda agent_id: (
                -self.orchestrator._get_depth(
                    self.orchestrator.get_agent_domain(agent_id) or ""
                ),
                int(agent_id)  # Creation order
            )
        )
        
        # Return first pending if available, else first running
        if pending_agents:
            return pending_agents[0]
        elif running_agents:
            return running_agents[0]
        
        return None
    
    def _execute_iteration(self) -> bool:
        """
        Execute one iteration of the workflow loop.
        
        Returns:
            True if execution should continue, False if should terminate
        """
        if not self.orchestrator:
            return False
        
        # Check subdomain completion first
        self._check_subdomain_completion()
        
        # Get next agent to execute
        agent_id = self._get_next_agent()
        if agent_id is None:
            # No agents to execute, check termination
            return not self._check_termination()
        
        # Execute the agent
        response = self.orchestrator.execute_agent(agent_id)
        
        if response:
            self.logger.debug(
                f"Executed agent {agent_id} (status: {response.result[:50]}...)"
            )
        else:
            self.logger.warning(f"Failed to execute agent {agent_id}")
        
        # Check termination after execution
        return not self._check_termination()
    
    def launch(self) -> AgentStatus:
        """
        Launch the workflow execution loop.
        
        This implements the core iterative loop:
        1. Get next agent from orchestrator
        2. Execute agent
        3. Check termination conditions
        4. Continue until termination or max iterations
        
        Returns:
            Final root agent status (SUCCESS or FAILED)
        """
        self.logger.info(f"Launching workflow: {self.task_name}")
        
        try:
            # Execute loop
            while True:
                # Check iteration limit
                self._iteration_count += 1
                if self._iteration_count > self.max_iterations:
                    self.logger.warning(
                        f"Max iterations ({self.max_iterations}) reached. Stopping."
                    )
                    break
                
                # Execute one iteration
                should_continue = self._execute_iteration()
                
                if not should_continue:
                    break
            
            # Return final root agent status
            root_agent = self.get_root_agent()
            if root_agent:
                return root_agent.status
            else:
                return AgentStatus.FAILED
            
        except Exception as e:
            self.logger.error(f"Workflow execution error: {e}", exc_info=True)
            raise
    
    def get_root_agent(self) -> Optional[BaseAgent]:
        """Get the root agent instance."""
        if self.orchestrator and self.root_agent_id:
            return self.orchestrator.get_agent(self.root_agent_id)
        return None
    
    def get_root_response(self) -> Optional[AgentResponse]:
        """Get the root agent's latest response."""
        if self.orchestrator and self.root_agent_id:
            return self.orchestrator.get_agent_response(self.root_agent_id)
        return None
    
    def get_orchestrator(self) -> Optional[Orchestrator]:
        """Get the orchestrator instance."""
        return self.orchestrator
    
    def get_statistics(self) -> Dict[str, Any]:
        """
        Get workflow statistics.
        
        Returns:
            Dictionary with workflow statistics
        """
        stats = {
            "task_name": self.task_name,
            "iteration_count": self._iteration_count,
            "max_iterations": self.max_iterations,
        }
        
        root_agent = self.get_root_agent()
        if root_agent:
            stats["root_agent_status"] = root_agent.status.value
        
        if self.orchestrator:
            stats.update({
                "total_agents": len(self.orchestrator.get_all_agents()),
                "total_domains": len(self.orchestrator.get_all_domains()),
                "agent_statistics": self.orchestrator.get_all_agent_statistics()
            })
        
        return stats
    
    def __repr__(self) -> str:
        root_agent = self.get_root_agent()
        status = root_agent.status.value if root_agent else "unknown"
        return (
            f"WorkFlow(task='{self.task_name}', "
            f"status={status}, "
            f"iterations={self._iteration_count})"
        )