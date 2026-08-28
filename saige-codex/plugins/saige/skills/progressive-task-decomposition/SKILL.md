---
name: progressive-task-decomposition
description: Break down a task incrementally during execution. Delegate only ready-to-run subtasks to sub-agents.
---

# Progressive Task Decomposition

Treat the current task as a node in an execution tree. Do not build the entire tree upfront. Decompose step by step as the task unfolds.

## Core Logic

1. Analyze the current task goal and available skills. Identify subtasks that can be executed independently.
2. Decompose progressively: only split off subtasks that are ready to run now.
3. If a subtask only needs a single-step dependency, use `spawn_agent` delegate it to a new sub-agent.
4. Keep tasks that require ongoing coordination in your own scope to maintain a clean logical flow.

## Delegation

When delegating a subtask, provide the sub-agent with a clear, concise, and accurate instruction that covers its goal, scope, dependencies, and any constraints. The instruction must enable the sub-agent to execute autonomously without needing to refer back to the parent's context.

## Recursion Control

- A sub-agent may recursively decompose its own subtask if needed.
- **Depth limit**: If the current depth is one level below the maximum, the sub-agent must be instructed to **ignore this skill** and work only with its assigned capabilities.
- Current Maximum Depth = 1

## Sub-Agent Instruction Template

Every sub-agent receives structured instructions:

```
Goal: <objective>
Allowed skills: <list>
Dependencies: <what to wait for>
Stop condition: <explicit signal>
Position: root/<task>/<subtask>
```

Note that Position Tracks the agent's location in the execution tree. For example:

Main agent: root (Depth = 0)
Sub-agent root/data_analysis (Depth = 1)
Sub-sub-agent: root/data_analysis/data_fetch (Depth = 2)

