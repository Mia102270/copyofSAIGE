---
name: incremental-node-generation
description: Decompose a task into a dynamic task tree by delegating independent subtasks to new sub-agents. Use when a task should be split for multi-agent work, subtasks need context isolation, or recursion depth and dependency control are required.
---

# Incremental Node Generation

Model the current goal as a node in a dynamic task tree. Generate child nodes only when needed; never pre-build the entire subtree up front.

## Procedure

1. Analyze the task goal and the skills available to you.
2. Predict the execution trajectory and identify nodes whose dependencies are satisfied by another agent's final result alone (single-step dependency, no full history required).
3. Model each such node as an independent subtask and delegate it to a new sub-agent, isolating its context physically or logically.

## Delegation contract

When delegating, explicitly specify:

- The skill set the sub-agent is allowed to use.
- The other agents' task flows the sub-agent depends on.

Sub-agents follow these instructions strictly, producing a clear, controllable workflow.

## Recursion rules

- If a running subtask needs finer-grained decomposition, its sub-agent may invoke this skill recursively.
- Hard stop: at recursion depth `max_depth - 1`, the sub-agent must disable this skill and must not invoke it again.

## Deadlock handling

- Monitor delegated sub-agents for deadlock or circular dependency.
- On detection, proactively terminate the affected sub-agent.

## Constraints

- Do not pre-generate the whole task tree at start; early prediction errors must not shift the entire execution path.
- Do not delegate nodes that require full historical context; keep those in your own context.
