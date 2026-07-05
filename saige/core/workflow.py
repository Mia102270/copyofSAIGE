from typing import Dict, List, Optional, Set, Tuple, Any
import logging
import json
import os
import datetime
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
import threading

from saige.core.agent.base import BaseAgent
from saige.core.agent.schema import AgentContext, AgentResponse, AgentStatus
from saige.core.orchestrator import Orchestrator


class WorkFlow:
    """
    Workflow orchestrator that manages the iterative execution loop.
    
    Responsibilities:
    - Initialize orchestrator with configuration
    - Create initial agent with task instruction
    - Execute iterative scheduling loop with connected component parallelization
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
                - log_file: Path to log file
                - max_workers: Maximum parallel threads (default: 4)
        """
        self.config = workflow_config
        
        # Extract task info
        self.task_name = workflow_config.get("task_name")
        self.task_description = workflow_config.get("task_description")
        self.orchestrator_config = workflow_config.get("orchestrator_config", {})
        self.max_iterations = workflow_config.get("max_iterations", 1000)
        self.log_file = workflow_config.get("log_file", "./log.json")
        self.max_workers = workflow_config.get("max_workers", 4)
        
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
        self._execution_queue: List[str] = []  # Queue of agent IDs to execute
        self._lock = threading.Lock()
        self.logger = logging.getLogger(__name__)
        
        # Ensure log directory exists
        log_dir = os.path.dirname(self.log_file)
        if log_dir:
            os.makedirs(log_dir, exist_ok=True)
        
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
        self.root_agent_id = self.orchestrator.create_agent(
            name=f"{self.task_name}_agent",
            session_domain=root_domain,
            instruction=self.task_description
        )
        
        # Initialize execution queue with root agent
        self._execution_queue = [self.root_agent_id]
        
        self.logger.info(
            f"Workflow initialized: task='{self.task_name}', "
            f"root_agent_id='{self.root_agent_id}', "
            f"domain='{root_domain}'"
        )
    
    def _check_termination(self) -> bool:
        """
        Check if workflow should terminate.
        
        Termination conditions:
        - Root agent status is SUCCESS, FAILED, or DEAD
        - Any agent status is DEAD (circuit breaker triggered)
        
        Returns:
            True if workflow should terminate, False otherwise
        """
        if not self.orchestrator or not self.root_agent_id:
            return True
        
        # Check all agents for DEAD status
        all_agents = self.orchestrator.get_all_agents()
        for agent_id, agent in all_agents.items():
            if agent.status == AgentStatus.DEAD:
                self.logger.error(f"Agent {agent_id} is DEAD. Terminating workflow.")
                return True
        
        # Check root agent status
        root_agent = self.orchestrator.get_agent(self.root_agent_id)
        if root_agent is None:
            return True
        
        # Check root agent status
        status = root_agent.status
        return status in [AgentStatus.SUCCESS, AgentStatus.FAILED, AgentStatus.DEAD]
    
    def _get_parent_domain(self, domain: str) -> Optional[str]:
        """Get parent domain name."""
        if not domain or "." not in domain:
            return None
        parts = domain.split(".")
        return ".".join(parts[:-1])
    
    def _build_domain_graph(self) -> Dict[str, Set[str]]:
        """
        Build a graph of domains based on visibility relationships.
        
        Returns:
            Dictionary mapping domain to set of connected domains
        """
        if not self.orchestrator:
            return {}
        
        all_domains = self.orchestrator.get_all_domains()
        graph = defaultdict(set)
        
        for domain in all_domains:
            # Get visible domains for this domain
            visible_domains = self.orchestrator.get_visible_domains(domain)
            graph[domain].update(visible_domains)
        
        return dict(graph)
    
    def _find_connected_components(self, domain_graph: Dict[str, Set[str]]) -> List[Set[str]]:
        """
        Find connected components in the domain graph.
        
        Args:
            domain_graph: Domain adjacency graph
            
        Returns:
            List of sets of domain names, each set representing a connected component
        """
        visited = set()
        components = []
        
        for domain in domain_graph:
            if domain in visited:
                continue
            
            # BFS to find connected component
            component = set()
            queue = [domain]
            visited.add(domain)
            
            while queue:
                current = queue.pop(0)
                component.add(current)
                
                for neighbor in domain_graph.get(current, set()):
                    if neighbor not in visited:
                        visited.add(neighbor)
                        queue.append(neighbor)
            
            components.append(component)
        
        return components
    
    def _get_agents_for_component(self, component_domains: Set[str]) -> List[str]:
        """
        Get all agents that belong to a component's domains.
        
        Args:
            component_domains: Set of domain names in the component
            
        Returns:
            List of agent IDs sorted by priority
        """
        if not self.orchestrator:
            return []
        
        agents = []
        for domain in component_domains:
            domain_agents = self.orchestrator.get_domain_agents().get(domain, set())
            agents.extend(domain_agents)
        
        # Deduplicate
        agent_ids = list(set(agents))
        
        # Sort by priority: PENDING > WAITING > others
        pending_agents = []
        waiting_agents = []
        other_agents = []
        
        for agent_id in agent_ids:
            agent = self.orchestrator.get_agent(agent_id)
            if agent is None:
                continue
            
            if agent.status == AgentStatus.PENDING:
                pending_agents.append(agent_id)
            elif agent.status == AgentStatus.WAITING:
                waiting_agents.append(agent_id)
            else:
                other_agents.append(agent_id)
        
        # Sort each group by depth (descending) then agent_id (ascending)
        def sort_key(agent_id):
            domain = self.orchestrator.get_agent_domain(agent_id) or ""
            depth = len(domain.split(".")) if domain else 0
            return (-depth, int(agent_id))
        
        pending_agents.sort(key=sort_key)
        waiting_agents.sort(key=sort_key)
        other_agents.sort(key=sort_key)
        
        # Combine: PENDING first, then WAITING, then others
        return pending_agents + waiting_agents + other_agents
    
    def _build_execution_batches(self) -> List[List[str]]:
        """
        Build batches of agents to execute in parallel.
        
        Each batch represents one connected component, with agents sorted by priority.
        
        Returns:
            List of batches, each batch is a list of agent IDs
        """
        if not self.orchestrator:
            return []
        
        # Build domain graph
        domain_graph = self._build_domain_graph()
        
        # Find connected components
        components = self._find_connected_components(domain_graph)
        
        # For each component, get agents
        batches = []
        for component in components:
            agents = self._get_agents_for_component(component)
            if agents:
                batches.append(agents)
        
        return batches
    
    def _check_subdomain_completion_and_enqueue(self) -> None:
        """
        Check if all agents in subdomains have completed.
        
        If all agents in a subdomain are in terminal states (SUCCESS or FAILED),
        the parent domain agent (if WAITING) should be enqueued.
        """
        if not self.orchestrator:
            return
        
        # Get all agents by domain
        domain_agents = self.orchestrator.get_domain_agents()
        
        # Track which domains need enqueue
        domains_to_enqueue = set()
        
        # Check each domain
        for domain, agent_ids in domain_agents.items():
            # Skip root domain
            if domain == self.orchestrator.root_domain:
                continue
            
            # Check if all agents in this domain are terminal
            all_terminal = True
            for agent_id in agent_ids:
                agent = self.orchestrator.get_agent(agent_id)
                if agent and agent.status not in [AgentStatus.SUCCESS, AgentStatus.FAILED, AgentStatus.DEAD]:
                    all_terminal = False
                    break
            
            # If all terminal, check parent domain agents
            if all_terminal and agent_ids:
                parent_domain = self._get_parent_domain(domain)
                if parent_domain:
                    # Get agents in parent domain that are WAITING
                    parent_agents = self.orchestrator.get_agents_by_domain(parent_domain)
                    for agent in parent_agents:
                        if agent.status == AgentStatus.WAITING:
                            domains_to_enqueue.add(parent_domain)
        
        # Enqueue WAITING agents in domains that need it
        with self._lock:
            for domain in domains_to_enqueue:
                agents = self.orchestrator.get_agents_by_domain(domain)
                for agent in agents:
                    if agent.status == AgentStatus.WAITING and agent.agent_id not in self._execution_queue:
                        self._execution_queue.append(agent.agent_id)
                        self.logger.debug(f"Enqueued agent {agent.agent_id} from domain {domain} (WAITING)")
    
    def _log_execution(self, agent_id: str, response: AgentResponse) -> None:
        """
        Log agent execution metadata to JSON file.
        
        Args:
            agent_id: ID of the executed agent
            response: Agent response
        """
        agent = self.orchestrator.get_agent(agent_id)
        if agent is None:
            return
        
        log_entry = {
            "timestamp": datetime.now().isoformat(),
            "iteration": self._iteration_count,
            "agent_id": agent_id,
            "agent_name": agent.name,
            "domain": self.orchestrator.get_agent_domain(agent_id),
            "response_result": response.result,
            "response_summary": response.summary,
            "response_output": response.output,
            "statistics": self.orchestrator.get_agent_statistics(agent_id)
        }
        
        try:
            # Read existing log
            existing_logs = []
            if os.path.exists(self.log_file):
                with open(self.log_file, 'r') as f:
                    try:
                        existing_logs = json.load(f)
                        if not isinstance(existing_logs, list):
                            existing_logs = []
                    except json.JSONDecodeError:
                        existing_logs = []
            
            # Append new entry
            existing_logs.append(log_entry)
            
            # Write back
            with open(self.log_file, 'w') as f:
                json.dump(existing_logs, f, indent=2)
                
        except Exception as e:
            self.logger.warning(f"Failed to write log: {e}")
    
    def _execute_batch(self, batch: List[str]) -> None:
        """
        Execute a batch of agents (all in one connected component).
        
        Args:
            batch: List of agent IDs to execute in order
        """
        if not self.orchestrator:
            return
        
        for agent_id in batch:
            # Check if agent is still valid for execution
            agent = self.orchestrator.get_agent(agent_id)
            if agent is None:
                continue
            
            # Only execute PENDING or WAITING agents
            if agent.status not in [AgentStatus.PENDING, AgentStatus.WAITING]:
                continue
            
            # Execute the agent
            try:
                response = self.orchestrator.execute_agent(agent_id)
                
                if response:
                    self.logger.debug(
                        f"Executed agent {agent_id} (status: {response.result[:50]}...)"
                    )
                    # Log metadata
                    self._log_execution(agent_id, response)
                else:
                    self.logger.warning(f"Failed to execute agent {agent_id}")
                    
            except Exception as e:
                self.logger.error(f"Error executing agent {agent_id}: {e}")
                
            # Check termination after each execution
            if self._check_termination():
                break
    
    def _execute_iteration(self) -> bool:
        """
        Execute one iteration of the workflow loop.
        
        Returns:
            True if execution should continue, False if should terminate
        """
        if not self.orchestrator:
            return False
        
        # Check subdomain completion and enqueue waiting agents
        self._check_subdomain_completion_and_enqueue()
        
        # Build execution batches from current execution queue
        with self._lock:
            if not self._execution_queue:
                # If queue is empty, check if we can enqueue more
                self._check_subdomain_completion_and_enqueue()
                if not self._execution_queue:
                    # No agents to execute, check termination
                    return not self._check_termination()
            
            # Get all pending/waiting agents from queue
            current_queue = self._execution_queue.copy()
            self._execution_queue = []
        
        # Build batches from current queue
        # Group by connected components
        domain_graph = self._build_domain_graph()
        components = self._find_connected_components(domain_graph)
        
        # Map agent IDs to components
        agent_component_map = {}
        for agent_id in current_queue:
            agent = self.orchestrator.get_agent(agent_id)
            if agent is None:
                continue
            
            domain = self.orchestrator.get_agent_domain(agent_id) or ""
            for i, component in enumerate(components):
                if domain in component:
                    agent_component_map[agent_id] = i
                    break
        
        # Group agents by component
        component_batches = defaultdict(list)
        for agent_id, comp_idx in agent_component_map.items():
            component_batches[comp_idx].append(agent_id)
        
        # Execute each component batch in parallel
        with ThreadPoolExecutor(max_workers=min(self.max_workers, len(component_batches))) as executor:
            futures = []
            for comp_idx, batch in component_batches.items():
                # Sort batch by priority within component
                sorted_batch = self._get_agents_for_component(components[comp_idx])
                # Filter to only agents in current queue
                filtered_batch = [aid for aid in sorted_batch if aid in current_queue]
                if filtered_batch:
                    future = executor.submit(self._execute_batch, filtered_batch)
                    futures.append(future)
            
            # Wait for all batches to complete
            for future in as_completed(futures):
                try:
                    future.result()
                except Exception as e:
                    self.logger.error(f"Batch execution error: {e}")
        
        # Check termination after iteration
        return not self._check_termination()
    
    def launch(self) -> AgentStatus:
        """
        Launch the workflow execution loop.
        
        This implements the core iterative loop:
        1. Build execution batches from connected components
        2. Execute batches in parallel
        3. Check termination conditions
        4. Continue until termination or max iterations
        
        Returns:
            Final root agent status (SUCCESS, FAILED, or DEAD)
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
            "log_file": self.log_file,
        }
        
        root_agent = self.get_root_agent()
        if root_agent:
            stats["root_agent_status"] = root_agent.status.value
        
        if self.orchestrator:
            # Get status counts
            status_counts = defaultdict(int)
            for agent in self.orchestrator.get_all_agents().values():
                status_counts[agent.status.value] += 1
            
            stats.update({
                "total_agents": len(self.orchestrator.get_all_agents()),
                "total_domains": len(self.orchestrator.get_all_domains()),
                "status_counts": dict(status_counts),
                "execution_queue_size": len(self._execution_queue),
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