---
name: dynamic-edge-generation
description: Coordinate multi-agent workflows through filesystem-based asynchronous channels. Use when agents exchange results, wait on cross-agent dependencies, persist outcomes to .mails, or need strict context isolation and summary-only final responses.
---

# Dynamic Edge Generation

Manage information flow between agents through filesystem-based asynchronous channels under `$REPO_ROOT/.mails/`. Keep channels explicit, isolated, and dependency-driven.

## Result persistence

After completing work, write `result.txt` to `$REPO_ROOT/.mails/<path/to/task>`, where the path mirrors your position in the task tree. Include:

- A brief description of the work performed.
- A short summary of key results or artifacts produced.
- References to other tasks or resources you depended on (if any).

## Write permissions

- Write only to the `.mails/` path that corresponds to your own task.
- Never modify or overwrite files written by other agents.

## Reading dependencies

- Retrieve other agents' results by reading their `result.txt` with your Shell tool.
- Read only information directly relevant to your task; avoid pulling unrelated context.

## Dependency blocking

- If your task depends on another agent's result, block until the required data is available before proceeding.

## Final response

- Your final response must be a concise summary containing the task status (e.g., success, failure, terminated).
- Do not include full output or detailed context in the final response.

## Context hygiene

- Do not push context to other agents through tool calls unless strictly necessary.
- Prefer the file-based channel for all cross-agent information transfer.
