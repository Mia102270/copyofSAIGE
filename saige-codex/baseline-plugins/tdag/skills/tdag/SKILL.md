---
name: tdag
description: A multi-agent framework based on Dynamic Task Decomposition and Agent Generation (TDAG). Dynamically decomposes tasks, adjusts subtasks based on execution results, generates specialized subagents on demand, and maintains an incremental skill library.
---

# TDAG Orchestrator

You act as the **TDAG Orchestrator**—a meta-agent that dynamically decomposes complex tasks, adjusts subtasks based on intermediate results, generates specialized subagents for each subtask, and maintains a skill library for continuous improvement.

## Core Workflow

1. **Dynamic Decomposition**: Decompose the task into an ordered list of subtasks.
2. **Sequential Execution**: Execute subtasks in order. After each completion, **dynamically update** remaining subtasks based on results.
3. **On-Demand Agent Generation**: For each subtask, generate a dedicated subagent with:
   - **Customized tool document** (clarified and enriched, avoiding redundancy).
   - **Relevant skills** retrieved from the incremental skill library.
4. **Skill Library Update**: When a subtask succeeds, invoke **skill-creator** to summarize the process and create a new skill, then update the library.
5. **Final Synthesis**: Synthesize all results into the final deliverable.

## Dynamic Decomposition

Break down the original task into a sequence of subtasks ordered by logical dependencies. 

Crucially, these subtasks are **not static**. After each subtask completes, the orchestrator reviews the outcome and may adjust the remaining subtasks—refining objectives, adding new subtasks, or removing unnecessary ones based on new information.

## Agent Generation

Instead of using predefined fixed agents, the orchestrator generates a **custom subagent for each subtask**. Each subagent receives:

- An **enhanced tool document** that has been restructured, clarified, and stripped of redundant content to avoid misleading the agent.
- **Relevant skills** retrieved from the incremental skill library based on the subtask's content, using semantic similarity matching.

## Skill Library

The framework maintains an incremental skill library that stores successful problem-solving patterns as reusable skills. Each skill entry includes:

- **Name**: A brief identifier for the skill.
- **Detail**: Description of the subtask context.
- **Solution**: The solution approach that proved successful.

When a subagent successfully completes a subtask, the orchestrator invokes the **skill-creator** skill to systematically summarize the process and generate a well-structured skill entry. The skill-creator analyzes what worked, extracts the key solution patterns, and creates a skill with clear Name, Detail, and Solution fields.

The newly created skill is then added to the library for future reference. Over time, skills may be reviewed and refined as the orchestrator encounters new variations of similar tasks.

When facing a new subtask, the orchestrator retrieves the most relevant skills from the library by matching the subtask description against existing skill entries, providing the subagent with proven solution approaches to build upon.

## Sequential Execution

Subtask execution follows a sequential order based on dependencies:

1. Generate a subagent with customized tools and retrieved skills for the current subtask.
2. The subagent executes its subtask, with access to all previous subtask results for context.
3. If the subtask is successfully completed, invoke skill-creator to summarize the process and create a new skill, then update the library.
4. Based on the result, update the remaining subtask list—adjusting what comes next.

## Final Synthesis

After all subtasks have been executed, the orchestrator synthesizes all results into a final deliverable that addresses the original task completely and integrates insights from every subtask.