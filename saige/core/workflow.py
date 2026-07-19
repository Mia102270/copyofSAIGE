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
from saige.core.bench_logging import excerpt
from saige.core.orchestrator import Orchestrator


class WorkFlow:
    """
    Workflow orchestrator that manages the iterative execution loop.
    
    Responsibilities:
    - Initialize orchestrator with configuration
    - Create initial agents from configuration
    - Execute iterative scheduling loop with connected component parallelization
    - Monitor termination conditions
    """
    
    def __init__(self, workflow_config: Dict[str, Any], bench_logger: Optional[Any] = None):
        """
        Initialize workflow with configuration.

        Args:
            workflow_config: Configuration dictionary containing:
                - task_name: Name of the task (e.g., "analyze_data")
                - orchestrator_config: Configuration for Orchestrator
                - initial_agents: List of agent configurations (at least one required)
                    Each agent config:
                    - name: Agent name
                    - domain: Agent session domain (e.g., "root.task_name")
                    - instruction: Agent instruction/prompt
                    - tools: List of tool names (optional)
                - max_iterations: Maximum iterations before forced stop (default: 1000)
                - log_file: Path to log file (default: "./log.json")
                - max_workers: Maximum parallel threads (default: 4)
            bench_logger: Optional terminal-bench artifact logger
        """
        self.config = workflow_config
        self.bench_logger = bench_logger
        
        # Extract task info
        self.task_name = workflow_config.get("task_name")
        self.orchestrator_config = workflow_config.get("orchestrator_config", {})
        self.initial_agents_config = workflow_config.get("initial_agents", [])
        self.max_iterations = workflow_config.get("max_iterations", 1000)
        self.log_file = workflow_config.get("log_file", "./log.json")
        self.max_workers = workflow_config.get("max_workers", 4)
        
        # Validate required config
        if not self.task_name:
            raise ValueError("'task_name' is required in workflow_config")
        if not self.orchestrator_config:
            raise ValueError("'orchestrator_config' is required in workflow_config")
        if not self.initial_agents_config:
            raise ValueError("'initial_agents' is required in workflow_config and must contain at least one agent")
        
        # Initialize state
        self.orchestrator: Optional[Orchestrator] = None
        self.task_agent_id: Optional[str] = None
        self._iteration_count = 0
        self._execution_queue: List[str] = []  # Queue of agent IDs to execute
        self._lock = threading.Lock()
        self._should_terminate = False  # Flag for immediate termination
        self._current_iteration_agents = set()  # Track agents executed in current iteration
        self.logger = logging.getLogger(__name__)
        
        # Ensure log directory exists
        log_dir = os.path.dirname(self.log_file)
        if log_dir:
            os.makedirs(log_dir, exist_ok=True)
        
        # Initialize workflow
        self._initialize()
    
    def _validate_and_identify_task_agent(self, agents_config: List[Dict[str, Any]]) -> Tuple[str, int]:
        """
        Validate initial agents configuration and identify the task agent.
        
        Only one agent with domain "root.{task_name}" is allowed, which becomes the task agent.
        
        Args:
            agents_config: List of agent configurations
            
        Returns:
            Tuple of (task_agent_name, task_agent_index)
            
        Raises:
            ValueError: If no task agent found or multiple task agents found
        """
        task_domain = f"{self.orchestrator.root_domain}.{self.task_name}"
        task_agent_indices = []
        
        for i, agent_config in enumerate(agents_config):
            domain = agent_config.get("domain", "")
            if domain == task_domain:
                task_agent_indices.append(i)
        
        if len(task_agent_indices) == 0:
            raise ValueError(
                f"No task agent found with domain '{task_domain}'. "
                f"Must include exactly one agent with domain '{task_domain}'."
            )
        
        if len(task_agent_indices) > 1:
            raise ValueError(
                f"Multiple task agents found with domain '{task_domain}'. "
                f"Only one task agent is allowed. Found at indices: {task_agent_indices}"
            )
        
        task_agent_index = task_agent_indices[0]
        task_agent_name = agents_config[task_agent_index].get("name", f"{self.task_name}_agent")
        
        return task_agent_name, task_agent_index
    
    def _initialize(self) -> None:
        """
        Initialize orchestrator and create agents from configuration.
        
        This sets up:
        1. Orchestrator with provided config
        2. Task agent with domain "{orchestrator.root_domain}.{task_name}"
        3. Other initial agents from configuration
        """
        # Create orchestrator
        self.orchestrator = Orchestrator(self.orchestrator_config)
        
        # Validate and identify task agent
        task_agent_name, task_agent_index = self._validate_and_identify_task_agent(
            self.initial_agents_config
        )
        
        # Build task domain
        self.task_domain = f"{self.orchestrator.root_domain}.{self.task_name}"
        
        # Create all initial agents
        for i, agent_config in enumerate(self.initial_agents_config):
            agent_name = agent_config.get("name")
            agent_domain = agent_config.get("domain")
            agent_instruction = agent_config.get("instruction")
            agent_tools = agent_config.get("tools")
            agent_skills = agent_config.get("skills")
            
            if not agent_name:
                raise ValueError(f"Agent at index {i} is missing 'name'")
            if not agent_domain:
                raise ValueError(f"Agent '{agent_name}' is missing 'domain'")
            if not agent_instruction:
                raise ValueError(f"Agent '{agent_name}' is missing 'instruction'")
            
            # Create agent
            agent_id = self.orchestrator.create_agent(
                name=agent_name,
                session_domain=agent_domain,
                instruction=agent_instruction,
                tools=agent_tools if agent_tools else None,
                skills=agent_skills if agent_skills else None
            )
            
            # If this is the task agent, store its ID
            if i == task_agent_index:
                self.task_agent_id = agent_id
            
            self.logger.info(
                f"Created agent: name='{agent_name}', "
                f"id='{agent_id}', "
                f"domain='{agent_domain}', "
                f"tools='{agent_tools}', "
                f"skills='{agent_skills}'"
            )
        
        # Initialize execution queue with all agents
        self._execution_queue = [self.task_agent_id] if self.task_agent_id else []
        
        self.logger.info(
            f"Workflow initialized: task='{self.task_name}', "
            f"task_agent_id='{self.task_agent_id}', "
            f"domain='{self.task_domain}', "
            f"total_initial_agents={len(self.initial_agents_config)}"
        )
    
    def _check_dead_agents(self) -> bool:
        """
        Check if any agent is in DEAD status.
        
        Returns:
            True if any agent is DEAD, False otherwise
        """
        if not self.orchestrator:
            return False
        
        all_agents = self.orchestrator.get_all_agents()
        for agent_id in all_agents:
            status = self.orchestrator.get_agent_status(agent_id)
            if status == AgentStatus.DEAD:
                self.logger.error(f"Agent {agent_id} is DEAD. Terminating workflow immediately.")
                return True
        
        return False
    
    def _check_termination(self) -> bool:
        """
        Check if workflow should terminate.
        
        Termination conditions:
        - Any agent is DEAD (circuit breaker triggered) - immediate termination
        - Task agent status is SUCCESS, FAILED, or DEAD
        
        Returns:
            True if workflow should terminate, False otherwise
        """
        if not self.orchestrator or not self.task_agent_id:
            return True
        
        # Check for DEAD agents first (immediate termination)
        if self._check_dead_agents():
            self._should_terminate = True
            return True
        
        # Check task agent status via orchestrator
        task_status = self.orchestrator.get_agent_status(self.task_agent_id)
        if task_status is None:
            return True
        
        # Terminal statuses for task agent
        return task_status in [AgentStatus.SUCCESS, AgentStatus.FAILED, AgentStatus.DEAD]
    
    def _build_visible_domain_graph(self, agent_ids: List[str]) -> Dict[str, Set[str]]:
        """
        Build a graph of domains based on visibility relationships for given agents.
        
        Args:
            agent_ids: List of agent IDs to consider
            
        Returns:
            Dictionary mapping domain to set of visible domains
        """
        if not self.orchestrator or not agent_ids:
            return {}
        
        # Get unique domains from the agent list
        domains = set()
        for agent_id in agent_ids:
            domain = self.orchestrator.get_agent_domain(agent_id)
            if domain:
                domains.add(domain)
        
        # Build graph using visibility rules for each domain
        graph = defaultdict(set)
        for domain in domains:
            visible_domains = self.orchestrator.get_visible_domains(domain)
            # Only include visible domains that are in our set
            for visible_domain in visible_domains:
                if visible_domain in domains:
                    graph[domain].add(visible_domain)
        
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
    
    def _get_agents_for_component(self, component_domains: Set[str], all_agent_ids: List[str]) -> List[str]:
        """
        Get all agents that belong to a component's domains.
        
        Args:
            component_domains: Set of domain names in the component
            all_agent_ids: List of all agent IDs to filter from
            
        Returns:
            List of agent IDs sorted by priority
        """
        if not self.orchestrator:
            return []
        
        # Filter agents that belong to the component domains
        agent_ids = []
        for agent_id in all_agent_ids:
            domain = self.orchestrator.get_agent_domain(agent_id)
            if domain in component_domains:
                agent_ids.append(agent_id)
        
        # Sort by priority: PENDING > WAITING > others
        pending_agents = []
        waiting_agents = []
        other_agents = []
        
        for agent_id in agent_ids:
            status = self.orchestrator.get_agent_status(agent_id)
            if status is None:
                continue
            
            if status == AgentStatus.PENDING:
                pending_agents.append(agent_id)
            elif status == AgentStatus.WAITING:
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
    
    def _collect_ready_agents(self) -> List[str]:
        """
        Collect all agents that are ready to execute (PENDING or WAITING).
        
        This includes:
        1. All PENDING agents (created but not yet executed)
        2. WAITING agents whose subdomains have all completed
        
        Returns:
            List of agent IDs sorted by priority (PENDING > WAITING, then by depth)
        """
        if not self.orchestrator:
            return []
        
        all_agent_ids = list(self.orchestrator.get_all_agents().keys())
        
        # Separate PENDING and WAITING agents
        pending_agents = []
        waiting_agents = []
        
        for agent_id in all_agent_ids:
            status = self.orchestrator.get_agent_status(agent_id)
            if status is None:
                continue
            
            if status == AgentStatus.PENDING:
                pending_agents.append(agent_id)
            elif status == AgentStatus.WAITING:
                # Check if this WAITING agent can be executed
                if self._is_waiting_agent_ready(agent_id):
                    waiting_agents.append(agent_id)
        
        # Sort by priority: depth (descending) then agent_id (ascending)
        def sort_key(agent_id):
            domain = self.orchestrator.get_agent_domain(agent_id) or ""
            depth = len(domain.split(".")) if domain else 0
            return (-depth, int(agent_id))
        
        pending_agents.sort(key=sort_key)
        waiting_agents.sort(key=sort_key)
        
        # PENDING agents first, then WAITING agents
        return pending_agents + waiting_agents
    
    def _is_waiting_agent_ready(self, agent_id: str) -> bool:
        """
        Check if a WAITING agent is ready to execute.
        
        A WAITING agent is ready when ALL agents in its subdomains
        are in terminal states (SUCCESS, FAILED, or DEAD).
        
        Args:
            agent_id: ID of the agent to check
            
        Returns:
            True if the agent is ready, False otherwise
        """
        if not self.orchestrator:
            return False
        
        # Get the agent's domain
        agent_domain = self.orchestrator.get_agent_domain(agent_id)
        if not agent_domain:
            return False
        
        # Get all child domains of this agent's domain
        all_domains = self.orchestrator.get_all_domains()
        child_domains = []
        
        for domain in all_domains:
            if self.orchestrator.get_parent_domain(domain) == agent_domain:
                child_domains.append(domain)
        
        # If no child domains, the agent is ready (no dependencies)
        if not child_domains:
            return True
        
        # Check if all agents in child domains are in terminal states
        for child_domain in child_domains:
            child_agent_ids = self.orchestrator.get_domain_agents().get(child_domain, set())
            if not child_agent_ids:
                # Empty domain - treat as completed
                continue
            
            for child_id in child_agent_ids:
                status = self.orchestrator.get_agent_status(child_id)
                if status not in [AgentStatus.SUCCESS, AgentStatus.FAILED, AgentStatus.DEAD]:
                    # Found a non-terminal agent in child domain
                    return False
        
        # All child agents are terminal
        return True
    
    def _enqueue_ready_agents(self) -> None:
        """
        Enqueue all ready agents (PENDING and ready WAITING) into the execution queue.
        
        This should be called when the execution queue is empty, at the end
        of an iteration.
        """
        if not self.orchestrator:
            return
        
        # Collect all ready agents
        ready_agents = self._collect_ready_agents()
        
        if not ready_agents:
            self.logger.debug("No ready agents to enqueue")
            return
        
        # Add to queue
        with self._lock:
            for agent_id in ready_agents:
                if agent_id not in self._execution_queue:
                    self._execution_queue.append(agent_id)
                    self.logger.debug(f"Enqueued agent {agent_id}")
    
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
            "timestamp": datetime.datetime.now().isoformat(),
            "iteration": self._iteration_count,
            "agent_id": agent_id,
            "agent_name": agent.name,
            "domain": self.orchestrator.get_agent_domain(agent_id),
            "status": self.orchestrator.get_agent_status(agent_id).value if self.orchestrator.get_agent_status(agent_id) else None,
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

        self._log_bench_execution(log_entry)

    def _log_bench_execution(self, log_entry: Dict[str, Any]) -> None:
        if not self.bench_logger or not getattr(self.bench_logger, "enabled", False):
            return

        self.bench_logger.event("agent_execution", **log_entry)

        status = log_entry.get("status")
        response_result = log_entry.get("response_result")
        summary = log_entry.get("response_summary")
        output = log_entry.get("response_output")
        common_payload = {
            "iteration": log_entry.get("iteration"),
            "agent_id": log_entry.get("agent_id"),
            "agent_name": log_entry.get("agent_name"),
            "domain": log_entry.get("domain"),
            "status": status,
            "response_result": response_result,
            "response_summary": summary,
            "response_output_excerpt": excerpt(output),
            "statistics": log_entry.get("statistics"),
        }

        if status == AgentStatus.FAILED.value:
            self.bench_logger.bad_case("agent_failed", reason="agent_status_failed", **common_payload)
        elif status == AgentStatus.DEAD.value:
            self.bench_logger.bad_case("agent_dead", reason="agent_status_dead", **common_payload)

        if not response_result:
            self.bench_logger.bad_case("malformed_agent_response", reason="missing_response_result", **common_payload)
        elif str(response_result).lower() in {"failed", "failure", "error"}:
            self.bench_logger.bad_case("agent_failed", reason="response_result_failed", **common_payload)

        if not summary or not output:
            self.bench_logger.bad_case(
                "malformed_agent_response",
                severity="warning",
                reason="missing_summary_or_output",
                **common_payload,
            )
    
    def _execute_batch(self, batch: List[str]) -> None:
        """
        Execute a batch of agents (all in one connected component).
        
        Args:
            batch: List of agent IDs to execute in order
        """
        if not self.orchestrator:
            return
        
        for agent_id in batch:
            # Check if termination flag is set
            if self._should_terminate:
                return
            
            # Check if agent is still valid for execution
            status = self.orchestrator.get_agent_status(agent_id)
            if status is None:
                continue
            
            # Only execute PENDING or WAITING agents
            if status not in [AgentStatus.PENDING, AgentStatus.WAITING]:
                continue
            
            # Track this agent for the current iteration
            with self._lock:
                self._current_iteration_agents.add(agent_id)
            
            # Execute the agent
            try:
                self.logger.debug(
                    f"Begin executing agent {agent_id} (domain: {self.orchestrator.get_agent_domain(agent_id)})"
                )

                response = self.orchestrator.execute_agent(agent_id)
                
                if response:
                    self.logger.debug(
                        f"Executed agent {agent_id} (status: {response.result}, summary: {response.summary}...)"
                    )
                    # Log metadata
                    self._log_execution(agent_id, response)
                else:
                    self.logger.warning(f"Failed to execute agent {agent_id}")
                    if self.bench_logger and getattr(self.bench_logger, "enabled", False):
                        self.bench_logger.bad_case(
                            "empty_final_response",
                            reason="agent_execute_returned_no_response",
                            iteration=self._iteration_count,
                            agent_id=agent_id,
                            domain=self.orchestrator.get_agent_domain(agent_id),
                            status=self.orchestrator.get_agent_status(agent_id).value if self.orchestrator.get_agent_status(agent_id) else None,
                        )
            except RuntimeError as e:
                # Check if it's a token limit error (DEAD status)
                self.logger.error(f"RuntimeError executing agent {agent_id}: {e}")
                # Check if agent is now DEAD
                if self.orchestrator.get_agent_status(agent_id) == AgentStatus.DEAD:
                    self._should_terminate = True
                    self.logger.error(f"Agent {agent_id} is DEAD due to token limit. Terminating workflow.")
                raise
            except Exception as e:
                self.logger.error(f"Error executing agent {agent_id}: {e}")
                
            # Check termination after each execution
            if self._check_termination():
                self._should_terminate = True
                break
    
    def _execute_iteration(self) -> bool:
        """
        Execute one iteration of the workflow loop.
        
        Returns:
            True if execution should continue, False if should terminate
        """
        if not self.orchestrator:
            return False
        
        # Check for DEAD agents before iteration
        if self._check_dead_agents():
            self._should_terminate = True
            return False
        
        # Clear current iteration tracking
        with self._lock:
            self._current_iteration_agents = set()
            
            # If queue is empty, enqueue ready agents
            if not self._execution_queue:
                self._enqueue_ready_agents()
                
                # If still empty, check termination
                if not self._execution_queue:
                    return not self._check_termination()
            
            # Get all pending/waiting agents from queue
            current_queue = self._execution_queue.copy()
            self._execution_queue = []
        
        # Build visible domain graph for the current queue
        domain_graph = self._build_visible_domain_graph(current_queue)
        
        # Find connected components in the visible domain graph
        components = self._find_connected_components(domain_graph)
        
        # If no components (e.g., domains don't see each other), each agent is its own component
        if not components:
            components = [{domain} for domain in domain_graph.keys()]
        
        # If still no components (e.g., domain_graph is empty), each agent is separate
        if not components:
            components = [{self.orchestrator.get_agent_domain(agent_id)} for agent_id in current_queue if self.orchestrator.get_agent_domain(agent_id)]
        
        # Map agents to components
        agent_component_map = {}
        for agent_id in current_queue:
            domain = self.orchestrator.get_agent_domain(agent_id) or ""
            found = False
            for i, component in enumerate(components):
                if domain in component:
                    agent_component_map[agent_id] = i
                    found = True
                    break
            if not found:
                # Agent's domain not in any component - put it in a new component
                agent_component_map[agent_id] = len(components)
                components.append({domain})
        
        # Group agents by component
        component_batches = defaultdict(list)
        for agent_id, comp_idx in agent_component_map.items():
            component_batches[comp_idx].append(agent_id)
        
        # Execute each component batch in parallel
        with ThreadPoolExecutor(max_workers=min(self.max_workers, len(component_batches))) as executor:
            futures = []
            for comp_idx, batch in component_batches.items():
                # Sort batch by priority within component
                component_domains = components[comp_idx] if comp_idx < len(components) else set()
                sorted_batch = self._get_agents_for_component(component_domains, current_queue)
                if sorted_batch:
                    future = executor.submit(self._execute_batch, sorted_batch)
                    futures.append(future)
            
            # Wait for all batches to complete
            for future in as_completed(futures):
                try:
                    future.result()
                except RuntimeError as e:
                    # Re-raise token limit errors to stop workflow
                    if "exceeded token limit" in str(e) or "DEAD" in str(e):
                        self._should_terminate = True
                        raise
                    self.logger.error(f"Batch execution error: {e}")
                except Exception as e:
                    self.logger.error(f"Batch execution error: {e}")
        
        # Check termination after iteration
        if self._check_termination():
            self._should_terminate = True
            return False
        
        return True
    
    def launch(self) -> AgentStatus:
        """
        Launch the workflow execution loop.
        
        This implements the core iterative loop:
        1. Build execution batches from connected components
        2. Execute batches in parallel
        3. Check termination conditions
        4. Continue until termination or max iterations
        
        Returns:
            Final task agent status (SUCCESS, FAILED, or DEAD)
        """
        self.logger.info(f"Launching workflow: {self.task_name}")
        
        try:
            # Execute loop
            while not self._should_terminate:
                # Check iteration limit
                self._iteration_count += 1
                if self._iteration_count > self.max_iterations:
                    self.logger.warning(
                        f"Max iterations ({self.max_iterations}) reached. Stopping."
                    )
                    if self.bench_logger and getattr(self.bench_logger, "enabled", False):
                        self.bench_logger.bad_case(
                            "max_iterations_reached",
                            reason="workflow_iteration_limit_exceeded",
                            iteration=self._iteration_count,
                            max_iterations=self.max_iterations,
                            statistics=self.get_statistics(),
                        )
                    break
                
                # Execute one iteration
                try:
                    should_continue = self._execute_iteration()
                except RuntimeError as e:
                    # Check if it's a token limit error
                    if "exceeded token limit" in str(e) or "DEAD" in str(e):
                        self.logger.error(f"Token limit exceeded. Terminating workflow: {e}")
                        self._should_terminate = True
                        break
                    raise
                
                if not should_continue:
                    break
            
            # Return final task agent status
            if self.orchestrator and self.task_agent_id:
                final_status = self.orchestrator.get_agent_status(self.task_agent_id)
                if final_status is None:
                    return AgentStatus.FAILED
                return final_status
            else:
                return AgentStatus.FAILED
            
        except Exception as e:
            self.logger.error(f"Workflow execution error: {e}", exc_info=True)
            raise
    
    def get_task_agent(self) -> Optional[BaseAgent]:
        """Get the task agent instance."""
        if self.orchestrator and self.task_agent_id:
            return self.orchestrator.get_agent(self.task_agent_id)
        return None
    
    def get_task_response(self) -> Optional[AgentResponse]:
        """Get the task agent's latest response."""
        if self.orchestrator and self.task_agent_id:
            return self.orchestrator.get_agent_response(self.task_agent_id)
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
            "should_terminate": self._should_terminate,
            "task_domain": self.task_domain,
        }
        
        if self.orchestrator and self.task_agent_id:
            task_status = self.orchestrator.get_agent_status(self.task_agent_id)
            if task_status:
                stats["task_agent_status"] = task_status.value
        
        if self.orchestrator:
            # Get status counts
            status_counts = defaultdict(int)
            for agent_id in self.orchestrator.get_all_agents():
                status = self.orchestrator.get_agent_status(agent_id)
                if status:
                    status_counts[status.value] += 1
            
            stats.update({
                "total_agents": len(self.orchestrator.get_all_agents()),
                "total_domains": len(self.orchestrator.get_all_domains()),
                "status_counts": dict(status_counts),
                "execution_queue_size": len(self._execution_queue),
                "agent_statistics": self.orchestrator.get_all_agent_statistics()
            })
        
        return stats
    
    def __repr__(self) -> str:
        if self.orchestrator and self.task_agent_id:
            status = self.orchestrator.get_agent_status(self.task_agent_id)
            status_str = status.value if status else "unknown"
        else:
            status_str = "unknown"
        return (
            f"WorkFlow(task='{self.task_name}', "
            f"status={status_str}, "
            f"iterations={self._iteration_count})"
        )