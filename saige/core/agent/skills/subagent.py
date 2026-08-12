from typing import Callable

from saige.core.agent.skills import BaseSkill

class SubagentSkill(BaseSkill):
    """Skill for decomposing tasks into independent subtasks and orchestrating subagent workflows."""

    @classmethod
    def get_name(cls) -> str:
        return "subagent"

    @classmethod
    def get_description(cls) -> str:
        return "Analyzes task semantics, splits it into mutually independent subtasks, and orchestrates subagents in sequence."

    def get_implementation(self) -> Callable:
        def subagent(self) -> str:
            skill_prompt = """
            [Required Tools]
            1. pull_message
            2. create_agent
            3. activate_agent

            [Workflow]
            1. Semantic Modeling:
               Begin by analyzing the input task prompt to understand its intrinsic logic and dependencies. Model the task semantics to define clear, non-overlapping boundaries.
            
            2. Subtask Decomposition:
               Based on the semantic model, split the task into strictly mutually independent subtasks. Ensure each subagent can operate on isolated data and logic without interfering with or waiting on other subtasks.
            
            3. Sequential Subagent Creation:
               For each defined subtask, create a dedicated subagent using the underlying 'create_agent' tool. Subagents must be instantiated in the exact sequential order defined by the decomposition phase.
            
            4. Ordered Execution and Pending State:
               Once created, execute subagents strictly according to their creation order. After instantiation, subagents automatically enter a 'pending' state. They await subsequent activation or context updates.
            
            5. Dynamic Context Retrieval & Error Re-activation:
               Utilize the 'pull_message' tool to retrieve the latest outputs and status updates from child subagents, ensuring your orchestration operates on the most current information. 
               If a subagent fails, capture its error output and call the 'activate_agent' tool to inject refined instructions derived from the failure analysis, correcting its behavior in real-time.
            
            6. Recursive Decomposition:
               If a specific subtask remains too complex for a single subagent, configure the subagent to invoke the 'subagent' skill recursively. This creates an arbitrary-depth hierarchical task tree where child agents further split their own responsibilities.
            
            7. Status Handling:
               If 'activate_agent' encounters persistent failures and all attempts exhaust the maximum retry limit across all subagents, terminate the workflow and return a final status of 'failed'.
               If subagent is successfully created or activated, return a final status of 'waiting'. This signals the upper orchestrator that you are currently blocked, awaiting the aggregated results from its created child subagents.
            """
            
            combined_skill_str = (
                f"Skill Name: {self.__class__.get_name()}\n"
                f"Skill Description: {self.__class__.get_description()}\n"
                "---\n"
                f"{skill_prompt.strip()}"
            )
            
            return combined_skill_str.strip()

        return subagent