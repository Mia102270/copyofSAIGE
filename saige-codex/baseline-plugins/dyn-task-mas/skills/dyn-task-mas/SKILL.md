---
name: dyn-task-mas
description: Dynamic Multi-Agent System that decomposes complex tasks, assigns sub-tasks to parallel worker agents, and uses semantic matching to route contextual information between workers during execution.
---

# Dynamic Task Multi-Agent System

Execute complex tasks through dynamic multi-agent collaboration. **You** (the main session agent) act as the leader—you decompose the user query into parallel sub-tasks, spawn dedicated workers, and orchestrate semantic context routing between workers.

## Core Workflow

1. **Decompose**: Break the user query into independent sub-tasks.
2. **Spawn Workers**: Create a worker agent for each sub-task via `spawn_agent`.
3. **Monitor & Route**: Monitor worker completions, perform semantic matching, and forward relevant context to other workers.
4. **Execute Dynamically**: Workers run as their dependencies are satisfied.
5. **Aggregate**: Collect and synthesize all outputs to complete the overall task.

## Task Decomposition

Decompose the user query into a structured list of self-contained, non-overlapping sub-tasks.

## Workers

Spawn one worker per sub-task with the goal of completing that sub-task. Workers operate in parallel. Each worker uses its own isolated directory:

```
$REPO_ROOT/<agent_nickname>/
```

## Context Routing

Do not simply wait for all workers to finish-actively manage information flow:

- When a worker completes its sub-task, you receive the completion message.
- Evaluate the semantic relevance of the completed work to other workers' sub-tasks.
- If relevant, send the context to the appropriate worker(s) via `send_input`, allowing them to incorporate new information into their ongoing work.
- Workers do not communicate directly—all routing is handled by you.

## Result Aggregation

After all workers complete, synthesize their outputs into a cohesive final output that addresses the original task. Each worker's result contributes to completing the overall task.

## Recursion Control

- **Only you delegate** to workers.
- Workers do not spawn sub-agents.