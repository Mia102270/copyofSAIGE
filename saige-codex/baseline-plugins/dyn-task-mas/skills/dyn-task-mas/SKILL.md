---
name: dyn-task-mas
description: Dynamic Multi-Agent System that decomposes complex tasks, assigns sub-tasks to parallel worker agents, and uses semantic matching to route contextual information between workers during execution.
---

# Dynamic Task Multi-Agent System

Execute complex tasks through dynamic multi-agent collaboration. You act as the leader—you decompose the task into parallel sub-tasks, spawn dedicated workers, and orchestrate semantic context routing between workers.

## Core Workflow

1. **Decompose**: Break the task into independent sub-tasks.
2. **Spawn Workers**: Create a worker agent for each sub-task via `spawn_agent` from `multi_agent_v1`.
3. **Monitor & Route**: Monitor worker completions, perform semantic matching, and forward relevant context to other workers.
4. **Execute Dynamically**: Workers run as their dependencies are satisfied.
5. **Aggregate**: Collect and synthesize all outputs to complete the overall task.

## Task Decomposition

Break the task into self-contained, non-overlapping sub-tasks. For each, specify the workflow, objective and required skills.

## Working Directory

If one sub-task requires file operations, code execution, or any workspace activity, each follower must operate within its own isolated directory:

```
$REPO_ROOT/<subtask_based_name>_<id>/
```

The parent node specifies the sub-agent workspace folder when spawning, using a naming convention based on the sub-task description plus a unique identifier (e.g., `data_analysis_001`, `web_scraping_002`).

## Context Routing

Do not simply wait for all workers to finish-actively manage information flow:

- When a worker completes its sub-task, you receive the completion message.
- Evaluate the semantic relevance of the completed work to other workers' sub-tasks.
- If relevant, send the context to the appropriate worker(s) via `send_input`, allowing them to incorporate new information into their ongoing work.
- Workers do not communicate directly—all routing is handled by you.

## Result Aggregation

After all workers complete, synthesize their outputs into a cohesive final output that addresses the original task. Each worker's result contributes to completing the overall task.

## Recursion Control

Only the main session agent delegates to followers. When spawning followers, instruct them to ignore this skill. This prevents infinite recursion and keeps the workflow tractable.