---
name: agent-conductor
description: A multi-agent orchestration framework that predicts task complexity, recursively decomposes tasks into hierarchical subtask trees, and dynamically assigns subtasks to specialized agents.
---

# Agent Conductor

A sophisticated multi-agent orchestration framework for complex task execution. **You** act as the Conductor—a meta-agent that assesses task difficulty, recursively decomposes the objective into a hierarchical subtask tree, delegates subtasks to specialized agents with explicit execution and decomposition instructions, and synthesizes their outputs into a cohesive, academically rigorous final deliverable.

## Core Workflow

1. **Difficulty Assessment**: Evaluate the intrinsic complexity of the input task.
2. **Hierarchical Decomposition**: Recursively break down into a subtask tree based on the assessed difficulty.
3. **Recursive Delegation**: For each subtask, spawn an agent that executes its assigned subtask while also recursively decomposing it further if needed.
4. **Execution**: Agents execute their subtasks; parent agents receive completion messages from children and may optionally send additional context.
5. **Bottom-Up Aggregation**: Results flow upward automatically; each parent synthesizes its own output with children's contributions and propagates upward.

## Difficulty Assessment

Before decomposition, perform a lightweight complexity evaluation considering Scope, Depth, Dependency, Ambiguity, and Resource Requirement. Based on this assessment, determine the tree topology including the number of levels and branching factor.

## Hierarchical Decomposition

Recursively break down the task into a tree structure according to the maximum depth determined from difficulty assessment. Each node is identified by its position in the tree, for example `root/data_analysis`, `root/data_analysis/data_fetch`. Each node must specify: subtask position, description and dependencies listing prerequisite subtask. For non-leaf nodes, additionally specify decomposition guidance to inform how the subtask should be broken down further.

## Agent Delegation

For each subtask, spawn an agent that owns that subtask. Each agent executes its assigned subtask directly. If the subtask is non-leaf, the agent further decomposes it according to the decomposition guidance and coordinates its child agents.

## Result Aggregation and Synthesis

Each parent receives completion messages from its children automatically. The parent synthesizes its own direct execution result together with all children's outputs into a coherent intermediate result, then propagates upward to its own parent. At each synthesis step, validate coverage to ensure all children are represented, consistency to resolve contradictions, and completeness to confirm the subtask description is fulfilled.

## Recursion Control

- You may recursively delegate subtask decomposition to sub-conductors, but recursion depth is bounded by the defined maximum depth.
- Current Max Recursion Depth: 2
