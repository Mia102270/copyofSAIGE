---
name: progressive-message-fetching
description: Manage cross-agent communication through filesystem channels. Fetch results on demand as execution progresses. Keep interactions explicit and context-light.
---

# Progressive Message Fetching

Coordinate information flow between agents via filesystem-based asynchronous channels under `$REPO_ROOT/.mails/`. Fetch only what you need, when you need it. Avoid pushing context to others unless absolutely required.

## Result Persistence

After completing work, write `result.txt` to `$REPO_ROOT/.mails/path/to/task`, where the path mirrors your position in the task tree (e.g., `.mails/root/task-A/task-B/result.txt`). Include:

- A brief description of what you did.
- A concise summary of key outputs.
- References to dependencies you used (if any).

## Write Permission

- Write only to the `.mails/` path that corresponds to your own task.
- Never modify or overwrite files written by other agents.

## Progressive Fetching

- Do not fetch all dependency results upfront. Retrieve only when a specific piece of information is needed for the current step.
- If a subtask depends on another agent's result, wait until the required data becomes available before proceeding.

## Context Hygiene

- Do not push context to other agents through tool calls unless strictly necessary.
- Prefer the file-based channel for all cross-agent information exchange.

## Final Response to Parent

- When responding to your parent agent, return only a concise summary with the task status (e.g., success, failure, terminated).