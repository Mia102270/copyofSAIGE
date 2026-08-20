---
name: graph-of-agents
description: Leader broadcasts a task to multiple follower agents, collects their independent responses, and synthesizes a final answer. Supports iterative refinement via message passing between leader and followers.
---

# Graph of Agents

Execute multi-agent collaboration using a leader-follower graph architecture. The **leader** (the main session agent) broadcasts the same task to multiple **follower agents**, collects their responses, and synthesizes the final output. Each follower works on the same goal from its own perspective, enabling diverse insights.

## Core Workflow

1. **Broadcast**: Distribute the same task to multiple follower agents.
2. **Collect Initial Responses**: Wait for each follower's independent output.
3. **Refinement**: Request clarifications, expansions, or conflict resolution from specific followers.
4. **Synthesize**: Combine all responses into a final answer using pooling strategies.

## Broadcasting the Task

When spawning each follower, provide the same goal with a self-contained instruction:

```
Goal: <same task for all followers>
Context: <shared background information>
Instruction: <clear, complete task description>
```

Each follower returns a concise response directly—no file writing is required.

## Working Directory

If the task requires file operations, code execution, or any workspace activity, each follower must operate within its own isolated directory:

```
$REPO_ROOT/<agent_nickname>/
```

This ensures clean separation of work between followers and prevents cross-contamination of outputs. The leader does not write to follower directories.

## Message Passing for Refinement

The leader can iteratively refine follower responses:

- **Clarification**: Ask a follower to elaborate on ambiguous points.
- **Expansion**: Request deeper analysis on specific aspects.
- **Conflict Resolution**: When responses disagree, ask conflicting followers to revisit their answers with additional context.

## Response Collection & Synthesis

### Collection
- Await all followers to complete.
- Each follower returns a result containing status and message.

### Synthesis Strategies

After collecting all responses, the leader synthesizes the final answer. Two pooling approaches are supported:

#### 1. Max-Pooling
Prioritize the response from the most influential/relevant follower:
- Identify the agent with strongest performance.
- Use its refined response as the final output.

#### 2. Mean-Pooling
Balance contributions from all selected followers:
- Aggregate all responses using weighted averaging based on performance.
- Pass the aggregated response through the leader for final synthesis.

### Synthesis Process
1. Review each follower's output for key insights.
2. Identify common themes, disagreements, or unique contributions.
3. If conflicts arise, send refinement requests to specific followers to revisit their answers.
4. Synthesize a final answer incorporating the strongest elements.

## Recursion Control

- **Only the leader delegates** to followers. This prevents infinite recursion and keeps the workflow tractable.