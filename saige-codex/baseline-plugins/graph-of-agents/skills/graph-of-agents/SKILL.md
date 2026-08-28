# Graph of Agents

Execute multi-agent collaboration using a leader-follower graph architecture. The leader broadcasts the same task to multiple follower agents, collects their responses, and synthesizes the final output. Each follower works on the same goal from its own perspective, enabling diverse insights.

## Core Workflow

1. **Broadcast**: Use `spawn_agent` from `multi_agent_v1` to create multiple follower agents, each receiving the same task.
2. **Collect Initial Responses**: Use `wait_agent` to collect each follower's independent output.
3. **Refinement**: Request clarifications, expansions, or conflict resolution from specific followers via `send_input`.
4. **Synthesize**: Combine all responses into a final answer using pooling strategies.

## Broadcasting the Task

When spawning each follower, provide the same goal with a self-contained instruction:
Each follower returns a concise response directly—no file writing is required.

## Working Directory

If the task requires file operations, code execution, or any workspace activity, each follower must operate within its own isolated directory:

```
$REPO_ROOT/<subtask_based_name>_<id>/
```

The parent node specifies the sub-agent workspace folder when spawning, using a naming convention based on the sub-task description plus a unique identifier (e.g., `data_analysis_001`, `web_scraping_002`).

## Message Passing for Refinement

The leader can iteratively refine follower responses:

- **Clarification**: Ask a follower to elaborate on ambiguous points.
- **Expansion**: Request deeper analysis on specific aspects.
- **Conflict Resolution**: When responses disagree, ask conflicting followers to revisit their answers with additional context.

After refinement, collect updated responses and close agents that are no longer needed.

## Response Collection & Synthesis

### Collection
- Wait for all followers to complete.
- Each follower returns a result containing status and final message.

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
3. Synthesize a final answer incorporating the strongest elements.

## Recursion Control

Only the main session agent delegates to followers. When spawning followers, instruct them to ignore this skill. This prevents infinite recursion and keeps the workflow tractable.