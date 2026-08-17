from typing import Callable

from saige.langchain.core.agent.skills import BaseSkill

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
            
            6. Recursive Decomposition with Complexity Assessment:
               Before delegating a subtask, evaluate:
               - **Context Complexity**: The volume and interdependence of information required.
               - **Attachment Complexity**: The size and intricacy of associated tools, skills, and attached files.
               
               Trigger recursion (create subagent with the ability to create subagents) when the subtask exhibits characteristics of **long-horizon tasks** (requiring extensive multi-step planning and execution) or **extended context** (exceeding the agent's effective context window capacity). Otherwise, the subagent executes directly without spawning children, focusing strictly on its own bounded responsibility.
            
            7. Focused Self-Contained Execution:
               Once a subagent receives a subtask without triggering recursion (or after its recursive children have been fully decomposed), it must focus exclusively on executing its assigned portion. It shall not re-analyze the global task or interfere with sibling subagents.
            
            8. Status Handling:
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