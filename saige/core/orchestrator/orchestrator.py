from typing import Dict, List, Optional, Set, Tuple, Any
from collections import defaultdict
import importlib
import inspect

from saige.core.agent.base import BaseAgent
from saige.core.agent.schema import AgentContext, AgentResponse, AgentStatus
from saige.core.agent.instructions.base import BASE_INSTRUCTION


class Orchestrator:
    """
    Orchestrator manages session domains and agents.
    
    Responsibilities:
    - Maintain session domain to agent mapping
    - Create and activate agents
    - Execute agents with context
    - Calculate matching scores within visible domains
    - Manage agent status and retry counts
    - Monitor token usage and enforce limits
    
    Session domains are flat named strings (e.g., "root.task.plan").
    """
    
    # Agent class registry for dynamic loading
    _AGENT_CLASSES = {
        "openai": "saige.core.agent.openai.OpenaiAgent",
        # "anthropic": "saige.core.agent.anthropic_agent.AnthropicAgent",
        # "gemini": "saige.core.agent.gemini_agent.GeminiAgent",
    }
    
    def __init__(self, config: Dict[str, Any]):
        """
        Initialize orchestrator with configuration.
        
        Args:
            config: Configuration dictionary containing:
                - platform: Agent platform to use (default: "openai")
                - max_retries: Maximum retry attempts for all agents (default: 10)
                - max_total_tokens: Maximum total tokens allowed per agent (default: None, no limit)
                - agent_config: Dictionary with agent-specific configuration
                    - model: Model name
                    - api_key: API key
                    - base_url: Optional base URL
                    - temperature: Temperature for generation (default: 0.0)
                    - Additional platform-specific parameters
                - Additional orchestrator-specific parameters
        """
        self.config = config
        
        # Extract config with defaults
        self.root_domain = "root"  # Default root domain
        self.platform = config.get("platform", "openai")
        self.max_retries = config.get("max_retries", 10)
        self.max_total_tokens = config.get("max_total_tokens", None)  # None means no limit
        
        # Get agent configuration
        self.agent_config = config.get("agent_config", {})
        self.runtime_tools = config.get("runtime_tools", {})

        # Validate required agent config
        if not self.agent_config.get("model"):
            raise ValueError("'model' is required in agent_config")
        if self.platform == "openai" and not self.agent_config.get("api_key"):
            raise ValueError("'api_key' is required in agent_config")
        
        # Base instruction
        self.base_instruction = BASE_INSTRUCTION
        
        # Auto-increment counter for agent IDs
        self._agent_counter = 0
        
        # agent_id -> session_domain mapping
        self._agent_domains: Dict[str, str] = {}
        
        # session_domain -> set of agent_ids
        self._domain_agents: Dict[str, Set[str]] = defaultdict(set)
        
        # agent_id -> Agent instance
        self._agent_index: Dict[str, BaseAgent] = {}
        
        # agent_id -> stored context (persisted instruction + messages)
        self._agent_contexts: Dict[str, AgentContext] = {}
        
        # agent_id -> list of stored responses (maintains history)
        self._agent_responses: Dict[str, List[AgentResponse]] = defaultdict(list)
        
        # agent_id -> current status (managed by orchestrator)
        self._agent_status: Dict[str, AgentStatus] = {}
        
        # agent_id -> retry count (managed by orchestrator)
        self._agent_retry_counts: Dict[str, int] = {}
        
        # Track response lengths for each receiver-publisher pair
        # receiver_id -> {publisher_id: last_seen_response_count}
        # This tracks how many responses each receiver has seen from each publisher
        self._receiver_publisher_response_counts: Dict[str, Dict[str, int]] = {}
    
    def _get_agent_class(self) -> type:
        """
        Dynamically import and return the agent class based on platform.
        
        Returns:
            Agent class type
            
        Raises:
            ValueError: If platform is not supported
        """
        if self.platform not in self._AGENT_CLASSES:
            supported = ", ".join(self._AGENT_CLASSES.keys())
            raise ValueError(
                f"Unsupported platform '{self.platform}'. "
                f"Supported platforms: {supported}"
            )
        
        module_path, class_name = self._AGENT_CLASSES[self.platform].rsplit(".", 1)
        module = importlib.import_module(module_path)
        agent_class = getattr(module, class_name)
        
        return agent_class
    
    def _get_agent_domain(self, agent_id: str) -> Optional[str]:
        """
        Get the session domain of an agent.
        
        Args:
            agent_id: ID of the agent
            
        Returns:
            Session domain name, or None if not found
        """
        return self._agent_domains.get(agent_id)

    def _instantiate_tool(self, tool_class: type, agent_id: str):
        """
        Instantiate a tool, passing orchestrator context when the tool requires it.

        System coordination tools such as create_agent, activate_agent, and
        pull_message need access to the orchestrator and owning agent. Simple
        standalone tools such as shell can still be constructed without context.
        """
        init_signature = inspect.signature(tool_class.__init__)
        parameter_names = set(init_signature.parameters.keys())

        if {"orchestrator", "agent_id"}.issubset(parameter_names):
            return tool_class(orchestrator=self, agent_id=agent_id)

        return tool_class()
    
    def create_agent(
        self,
        name: str,
        session_domain: str,
        instruction: Optional[str] = None,
        tools: Optional[List[str]] = None,
        skills: Optional[List[str]] = None,
    ) -> str:
        """
        Create a new agent with auto-generated ID.
        
        Args:
            name: Agent name
            session_domain: Fully qualified session domain name (e.g., "root.task.plan")
            instruction: Agent instruction (merged with base_instruction)
            tools: List of tool names
            skills: List of skill names
            
        Returns:
            The auto-generated agent ID (e.g., "001")
        """
        # Generate agent ID
        self._agent_counter += 1
        agent_id = f"{self._agent_counter:03d}"  # 001, 002, 003, ...
        
        # Merge base instruction with custom instruction
        merged_instruction = self.base_instruction
        if instruction:
            merged_instruction = self.base_instruction + instruction
        
        from saige.core.agent.tools import get_tool_class_by_name
        from saige.core.agent.skills import get_skill_class_by_name

        # Instantiate tools
        tool_instances = []
        if tools:
            for tool_name in tools:
                runtime_tool = self.runtime_tools.get(tool_name)
                if runtime_tool is not None:
                    tool_instances.append(runtime_tool)
                    continue

                tool_class = get_tool_class_by_name(tool_name)
                if tool_class:
                    tool_instance = self._instantiate_tool(tool_class, agent_id)
                    tool_instances.append(tool_instance)

        # Instantiate skills (parallel to tools logic)
        skill_instances = []
        if skills:
            for skill_name in skills:
                skill_class = get_skill_class_by_name(skill_name)
                if skill_class:
                    skill_instance = skill_class()
                    skill_instances.append(skill_instance)

        # Get agent class dynamically
        agent_class = self._get_agent_class()
        
        # Build agent parameters from agent_config + overrides
        agent_params = {
            "agent_id": agent_id,
            "name": name,
            "instruction": merged_instruction,
            "tools": tool_instances,
            "skills": skill_instances,  # Add skills to agent params
        }
        
        # Copy all fields from agent_config
        agent_params.update(self.agent_config)
        
        # Create agent instance
        agent = agent_class(**agent_params)
        
        # Store agent domain mapping
        self._agent_domains[agent_id] = session_domain
        
        # Add to domain mapping
        self._domain_agents[session_domain].add(agent_id)
        
        # Add to global index
        self._agent_index[agent_id] = agent
        
        # Persist agent context with instruction
        self._agent_contexts[agent_id] = AgentContext(
            instruction=merged_instruction,
            root_message="",
            new_message=None
        )

        self._agent_responses[agent_id] = []  # Initialize empty response history
        
        # Initialize receiver-publisher tracking for this agent
        self._receiver_publisher_response_counts[agent_id] = {}
        
        # Initialize agent status and retry count
        self._agent_status[agent_id] = AgentStatus.PENDING
        self._agent_retry_counts[agent_id] = 0
        
        return agent_id
    
    def activate_agent(
        self,
        agent_id: str,
        new_message: str,
    ) -> Optional[BaseAgent]:
        """
        Activate an existing agent with new message context.
        
        Args:
            agent_id: ID of the agent to activate
            new_message: New message to inject into the agent's context
            
        Returns:
            The activated agent, or None if not found
        """
        agent = self._agent_index.get(agent_id)
        if agent is None:
            return None
        
        # Check if agent can be retried
        if not self.can_retry(agent_id):
            raise RuntimeError(f"Agent '{agent_id}' has exceeded max retries ({self.max_retries})")
        
        # Reset agent state for retry
        self.reset_for_retry(agent_id)
        
        # Update context with new message (preserve instruction and root_message)
        if agent_id in self._agent_contexts:
            self._agent_contexts[agent_id].new_message = new_message
        
        return agent
    
    def get_agent_instruction(self, agent_id: str) -> Optional[str]:
        """
        Get the persisted instruction of an agent.
        
        Args:
            agent_id: ID of the agent
            
        Returns:
            The agent's instruction, or None if not found
        """
        context = self._agent_contexts.get(agent_id)
        if context is None:
            return None
        return context.instruction
    
    def _update_receiver_publisher_counts(self, receiver_id: str, publisher_ids: List[str]) -> None:
        """
        Update the response count tracking for a receiver seeing publishers.
        
        Args:
            receiver_id: ID of the receiver agent
            publisher_ids: List of publisher agent IDs that are visible
        """
        if receiver_id not in self._receiver_publisher_response_counts:
            self._receiver_publisher_response_counts[receiver_id] = {}
        
        for publisher_id in publisher_ids:
            # Store the current response count of the publisher
            current_count = len(self._agent_responses.get(publisher_id, []))
            self._receiver_publisher_response_counts[receiver_id][publisher_id] = current_count
    
    def _has_agent_updated_for_receiver(self, receiver_id: str, publisher_id: str) -> bool:
        """
        Check if a publisher has been updated since the receiver last saw it.
        
        Args:
            receiver_id: ID of the receiver agent
            publisher_id: ID of the publisher agent
            
        Returns:
            True if publisher has new responses since receiver last checked
        """
        # Get the last seen count for this receiver-publisher pair
        receiver_counts = self._receiver_publisher_response_counts.get(receiver_id, {})
        last_seen_count = receiver_counts.get(publisher_id, 0)
        
        # Get current response count
        current_count = len(self._agent_responses.get(publisher_id, []))
        
        # Check if there are new responses
        return current_count > last_seen_count
    
    # unsupport for matching score logic for now, just return visible agents with their status
    # def _build_root_message(self, agent_id: str) -> str:
    #     """
    #     Build root domain system message with visible agent info and matching scores.
        
    #     Args:
    #         agent_id: ID of the receiving agent
            
    #     Returns:
    #         Formatted root domain system message string
    #     """
    #     receiver = self._agent_index.get(agent_id)
    #     if receiver is None:
    #         return ""
        
    #     # Get receiver's session domain
    #     receiver_domain = self._get_agent_domain(agent_id)
    #     if receiver_domain is None:
    #         return ""
        
    #     # Get visible agents
    #     visible_agents = self.get_visible_agents(receiver_domain)
        
    #     # Calculate matching scores
    #     scores = self.calculate_matching_scores(agent_id)
        
    #     # Build message parts
    #     lines = []
        
    #     # Collect agent info
    #     agent_infos = []
    #     publisher_ids = []
        
    #     for pub_id, agent in visible_agents.items():
    #         if pub_id == agent_id:
    #             continue
            
    #         publisher_ids.append(pub_id)
    #         score = scores.get(pub_id, 0.0)
            
    #         # Check if publisher has been updated for this receiver
    #         is_updated = self._has_agent_updated_for_receiver(agent_id, pub_id)
            
    #         # Get publisher's domain
    #         pub_domain = self._get_agent_domain(pub_id)
            
    #         agent_infos.append({
    #             "id": pub_id,
    #             "name": agent.name,
    #             "domain": pub_domain,
    #             "matching_score": score,
    #             "is_updated": is_updated
    #         })
        
    #     # Update the receiver-publisher tracking with current response counts
    #     self._update_receiver_publisher_counts(agent_id, publisher_ids)
        
    #     # Sort by matching score descending
    #     agent_infos.sort(key=lambda x: x["matching_score"], reverse=True)
        
    #     # Format each agent
    #     for info in agent_infos:
    #         updated_flag = "[updated]" if info["is_updated"] else "[existing]"
    #         lines.append(
    #             f"{updated_flag} name: {info['name']}, "
    #             f"id: {info['id']}, "
    #             f"domain: {info['domain']}, "
    #             f"matching_score: {info['matching_score']:.3f}"
    #         )
        
    #     return "\n".join(lines)

    def _build_root_message(self, agent_id: str) -> str:
        """
        Build root domain system message with visible agent info.
        
        This is a test version without matching score logic.
        
        Args:
            agent_id: ID of the receiving agent
            
        Returns:
            Formatted root domain system message string
        """
        receiver = self._agent_index.get(agent_id)
        if receiver is None:
            return ""
        
        # Get receiver's session domain
        receiver_domain = self._get_agent_domain(agent_id)
        if receiver_domain is None:
            return ""
        
        # Get visible agents
        visible_agents = self.get_visible_agents(receiver_domain)
        
        # Build message parts
        lines = []
        
        # Collect agent info
        agent_infos = []
        publisher_ids = []
        
        for pub_id, agent in visible_agents.items():
            if pub_id == agent_id:
                continue
            
            publisher_ids.append(pub_id)
            
            # Check if publisher has been updated for this receiver
            is_updated = self._has_agent_updated_for_receiver(agent_id, pub_id)
            
            # Get publisher's domain
            pub_domain = self._get_agent_domain(pub_id)
            
            # Get publisher's status
            pub_status = self._agent_status.get(pub_id, AgentStatus.PENDING)
            
            agent_infos.append({
                "id": pub_id,
                "name": agent.name,
                "domain": pub_domain,
                "status": pub_status.value,
                "is_updated": is_updated
            })
        
        # Update the receiver-publisher tracking with current response counts
        self._update_receiver_publisher_counts(agent_id, publisher_ids)
        
        # Sort by agent_id for consistent ordering
        agent_infos.sort(key=lambda x: int(x["id"]))
        
        # Format each agent
        for info in agent_infos:
            updated_flag = "[updated]" if info["is_updated"] else "[existing]"
            lines.append(
                f"{updated_flag} name: {info['name']}, "
                f"id: {info['id']}, "
                f"domain: {info['domain']}, "
                f"status: {info['status']}"
            )
        
        return "\n".join(lines)
    
    def _check_token_limit(self, agent_id: str) -> bool:
        """
        Check if an agent has exceeded the token limit.
        
        Args:
            agent_id: ID of the agent to check
            
        Returns:
            True if token limit is exceeded, False otherwise
            
        Raises:
            RuntimeError: If agent exceeds token limit and is marked DEAD
        """
        # If no limit is set, always return False (not exceeded)
        if self.max_total_tokens is None:
            return False
        
        # Get agent statistics
        stats = self.get_agent_statistics(agent_id)
        if stats is None:
            return False
        
        # Get total tokens used
        total_tokens = stats.get("total_tokens", 0)
        
        # Check if limit is exceeded
        if total_tokens > self.max_total_tokens:
            # Mark agent as DEAD
            self.set_agent_status(agent_id, AgentStatus.DEAD)
            # Raise exception to trigger circuit breaker
            raise RuntimeError(
                f"Agent '{agent_id}' has exceeded token limit. "
                f"Total tokens: {total_tokens}, Limit: {self.max_total_tokens}"
            )
        
        return False
    
    def execute_agent(self, agent_id: str) -> Optional[AgentResponse]:
        """
        Execute an agent with its stored context.
        
        Root message is automatically built before execution.
        
        Args:
            agent_id: ID of the agent to execute
            
        Returns:
            The agent's response or None if not found
            
        Raises:
            RuntimeError: If agent exceeds token limit
        """
        agent = self._agent_index.get(agent_id)
        if agent is None:
            return None
        
        # Check if agent is DEAD before execution
        if self.get_agent_status(agent_id) == AgentStatus.DEAD:
            raise RuntimeError(f"Agent '{agent_id}' is DEAD and cannot be executed")
        
        # Update status to RUNNING
        self.set_agent_status(agent_id, AgentStatus.RUNNING)

        # Get or create context
        context = self._agent_contexts.get(agent_id)
        
        # Build and set root message dynamically
        context.root_message = self._build_root_message(agent_id)
        
        # Execute
        try:
            response = agent.execute(context)
            
            # Update status based on response
            if response.result == "waiting":
                self.set_agent_status(agent_id, AgentStatus.WAITING)
            else:
                # Map result to status
                status_map = {
                    "success": AgentStatus.SUCCESS,
                    "failed": AgentStatus.FAILED,
                    "waiting": AgentStatus.WAITING,
                }
                self.set_agent_status(agent_id, status_map.get(response.result))
            
            # Store response
            self._agent_responses[agent_id].append(response)
            
            # Check token limit after execution
            self._check_token_limit(agent_id)
            
            return response
            
        except Exception as e:
            # Handle execution error
            self.set_agent_status(agent_id, AgentStatus.FAILED)
            
            error_response = AgentResponse(
                result="error",
                summary="Execution error",
                output=f"Error: {str(e)}"
            )
            self._agent_responses[agent_id].append(error_response)
            return error_response
    
    def get_agent_response(self, agent_id: str) -> Optional[AgentResponse]:
        """Get the last response of an agent."""
        responses = self._agent_responses.get(agent_id)
        if responses:
            return responses[-1]
        return None
    
    def get_agent_response_history(self, agent_id: str) -> List[AgentResponse]:
        """Get the full response history of an agent."""
        return self._agent_responses.get(agent_id, [])
    
    def get_agent_context(self, agent_id: str) -> Optional[AgentContext]:
        """Get the full persisted context of an agent."""
        return self._agent_contexts.get(agent_id)
    
    def get_agent_domain(self, agent_id: str) -> Optional[str]:
        """Get the session domain of an agent."""
        return self._agent_domains.get(agent_id)
    
    def get_visible_domains(
        self,
        session_domain: str
    ) -> Set[str]:
        """
        Get all visible domain names for a given session domain.
        
        Visibility rules:
        - Self domain
        - Root domain
        - Parent domain (if exists)
        - Sibling domains (same parent)
        - First-level child domains
        
        Args:
            session_domain: Fully qualified session domain name
            
        Returns:
            Set of visible domain names
        """
        visible = set()
        visible.add(session_domain)  # Self
        visible.add(self.root_domain)  # Root
        
        if session_domain != self.root_domain:
            # Get parent
            parent = self.get_parent_domain(session_domain)
            if parent:
                visible.add(parent)  # Parent
                
                # Siblings (domains with same parent)
                for domain in self._domain_agents.keys():
                    if self.get_parent_domain(domain) == parent:
                        visible.add(domain)
            
            # First-level children
            for domain in self._domain_agents.keys():
                if self.get_parent_domain(domain) == session_domain:
                    visible.add(domain)
        
        return visible
    
    def get_visible_agents(
        self,
        session_domain: str
    ) -> Dict[str, BaseAgent]:
        """
        Get all visible agents for a given session domain.
        
        Args:
            session_domain: Fully qualified session domain name
            
        Returns:
            Dict of agent_id -> Agent instance
        """
        visible_domains = self.get_visible_domains(session_domain)
        
        agents = {}
        for domain in visible_domains:
            for agent_id in self._domain_agents.get(domain, set()):
                agent = self._agent_index.get(agent_id)
                if agent:
                    agents[agent_id] = agent
        
        return agents
    
    def calculate_matching_scores(
        self,
        receiver_agent_id: str
    ) -> Dict[str, float]:
        """
        Calculate matching scores between receiver and all visible publishers.
        
        Uses semantic similarity between publisher's response summary and 
        receiver's instruction.
        
        S_ij = MI_ij * (1 - H_i_output) * (1 - H_j_input)
        
        Args:
            receiver_agent_id: ID of the receiving agent
            
        Returns:
            Dict of publisher_id -> matching score
        """
        from .utils import compute_matching_score
        
        receiver = self._agent_index.get(receiver_agent_id)
        if receiver is None:
            return {}
        
        # Get receiver's domain
        receiver_domain = self._get_agent_domain(receiver_agent_id)
        if receiver_domain is None:
            return {}
        
        # Get receiver's instruction from persisted context
        receiver_context = self._agent_contexts.get(receiver_agent_id)
        if receiver_context is None:
            return {}
        
        receiver_instruction = receiver_context.instruction
        
        # Get visible agents
        visible_agents = self.get_visible_agents(receiver_domain)
        
        scores = {}
        for publisher_agent_id, publisher in visible_agents.items():
            # Skip self
            if publisher_agent_id == receiver_agent_id:
                continue
            
            # Get publisher's last response
            pub_response = self.get_agent_response(publisher_agent_id)
            if pub_response is None:
                continue
            
            publisher_summary = pub_response.summary
            
            # Compute matching score
            score = compute_matching_score(
                publisher_summary,
                receiver_instruction
            )
            
            if score > 0:
                scores[publisher_agent_id] = score
        
        return scores
    
    def get_agent(self, agent_id: str) -> Optional[BaseAgent]:
        """Get an agent by ID."""
        return self._agent_index.get(agent_id)
    
    def get_agents_by_domain(self, session_domain: str) -> List[BaseAgent]:
        """Get all agents in a specific domain."""
        agents = []
        for agent_id in self._domain_agents.get(session_domain, set()):
            agent = self._agent_index.get(agent_id)
            if agent:
                agents.append(agent)
        return agents
    
    def get_all_agents(self) -> Dict[str, BaseAgent]:
        """Get all registered agents."""
        return dict(self._agent_index)
    
    def get_domain_agents(self) -> Dict[str, Set[str]]:
        """Get all domain to agent mappings."""
        return dict(self._domain_agents)
    
    def get_all_domains(self) -> Set[str]:
        """Get all registered domains."""
        return set(self._domain_agents.keys())
    
    def get_agent_statistics(self, agent_id: str) -> Optional[Dict[str, Any]]:
        """Get statistics for a specific agent."""
        agent = self._agent_index.get(agent_id)
        if agent is None:
            return None
        
        stats = {}
        if hasattr(agent, 'get_statistics'):
            stats.update(agent.get_statistics())
        
        return stats
    
    def get_all_agent_statistics(self) -> Dict[str, Dict[str, Any]]:
        """Get statistics for all agents."""
        stats = {}
        for agent_id, agent in self._agent_index.items():
            if hasattr(agent, 'get_statistics'):
                stats[agent_id] = agent.get_statistics()
        return stats
    
    def get_receiver_publisher_counts(self) -> Dict[str, Dict[str, int]]:
        """
        Get the receiver-publisher response count tracking matrix.
        
        Returns:
            Dictionary mapping receiver_id -> {publisher_id: last_seen_response_count}
        """
        return dict(self._receiver_publisher_response_counts)
    
    def get_agent_status(self, agent_id: str) -> Optional[AgentStatus]:
        """Get the current status of an agent."""
        return self._agent_status.get(agent_id)
    
    def set_agent_status(self, agent_id: str, status: AgentStatus):
        """Set the current status of an agent."""
        self._agent_status[agent_id] = status
    
    def get_agent_retry_count(self, agent_id: str) -> Optional[int]:
        """Get the retry count of an agent."""
        return self._agent_retry_counts.get(agent_id)
    
    def can_retry(self, agent_id: str) -> bool:
        """Check if an agent can be retried."""
        retry_count = self._agent_retry_counts.get(agent_id, 0)
        return retry_count < self.max_retries
    
    def reset_for_retry(self, agent_id: str):
        """Reset agent state for retry (increment retry count, set status to PENDING)."""
        if agent_id in self._agent_retry_counts:
            self._agent_retry_counts[agent_id] += 1
        self.set_agent_status(agent_id, AgentStatus.PENDING)
    
    def get_agent_state(self, agent_id: str) -> Optional[Dict[str, Any]]:
        """Get full state information for an agent."""
        if agent_id not in self._agent_index:
            return None
        
        return {
            "status": self.get_agent_status(agent_id),
            "retry_count": self.get_agent_retry_count(agent_id),
            "max_retries": self.max_retries,
            "domain": self._agent_domains.get(agent_id),
            "response_count": len(self._agent_responses.get(agent_id, [])),
        }
    
    def get_parent_domain(self, domain: str) -> Optional[str]:
        """Get parent domain name."""
        if domain == self.root_domain or "." not in domain:
            return None
        
        # Remove last component
        parts = domain.split(".")
        return ".".join(parts[:-1])
    
    def _get_depth(self, domain: str) -> int:
        """Get depth of a domain in the hierarchy."""
        if domain == self.root_domain:
            return 0
        return len(domain.split(".")) - 1
    
    def __repr__(self) -> str:
        return (
            f"Orchestrator(agents={len(self._agent_index)}, "
            f"domains={len(self._domain_agents)}, "
            f"platform={self.platform})"
        )
