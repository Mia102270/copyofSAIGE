---
name: progressive-message-fetching
description: Manage cross-agent communication through filesystem channels. Fetch results on demand as execution progresses. Keep interactions explicit and context-light.
---

# Progressive Message Fetching

Coordinate information flow between agents via filesystem-based asynchronous channels under `$REPO_ROOT/.mails/`. Fetch only what you need, when you need it. Avoid pushing context to others unless absolutely required.

## Result Persistence

After completing work, write `result.txt` to `$REPO_ROOT/.mails/<task-tree-path>`, where the path mirrors your position in the task tree (e.g., `.mails/root/data-analysis/data-fetch`). Include:

- A brief description of what you did.
- A concise summary of key outputs.
- References to dependencies you used (if any).

For additional artifacts (e.g., images, charts), write them to the same directory with descriptive filenames.

When writing to the target path, check whether the directory exists. If the path already exists, use it as-is. If it does not exist, create the full directory tree before writing the file.

## Write Permission

- Write only to the `.mails/` path that corresponds to your own task.
- Never modify or overwrite files written by other agents.

## Progressive Fetching

- Do not fetch all dependency results upfront. Retrieve only when a specific piece of information is needed for the current step.
- If a subtask depends on another agent's result, wait until the required data becomes available before proceeding.

## Context Hygiene

- Do not push context to other agents through tool calls unless strictly necessary.
- Prefer the file-based channel for all cross-agent information exchange.
- When responding to your parent agent, return only a concise summary with the task status (e.g., success, failure, terminated).