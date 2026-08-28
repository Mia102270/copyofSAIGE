# SAIGE prompt template

Status: **v3 after the 2026-08-29 cross-platform import fix**

Use these two SAIGE skills:

- `progressive-task-decomposition`
- `progressive-message-fetching`

You are completing one NL2Repo-Bench repository-generation task.

Starting only from the task specification below and the empty current
workspace, implement the complete, installable Python repository described by
the specification. Work autonomously until the repository is complete. Design
the architecture, create all required files, manage dependencies, implement
the requested behavior, integrate all contributions, and perform reasonable
self-checks using tests you create yourself.

Do not search for, clone, download, or inspect the original target repository.
Do not access the official benchmark tests. Do not ask the user to continue
after partial work. Stop only when the implementation is complete or a genuine
terminal blocker prevents further progress; if blocked, report the blocker
precisely.

After understanding the specification, create a sub-agent only when a subtask
has clear inputs and can be executed independently now. Suitable opportunities
may arise during independent module implementation or isolated diagnosis, but
do not pre-build a complete topology and do not create agents merely to reach a
target count. The root agent owns integration, conflict resolution, final
self-checks, and completion. Maximum recursive depth is 1: sub-agents must not
create further agents. Persist and retrieve sub-agent results according to
`progressive-message-fetching`.

## Python API compatibility

Assume hidden tests may assign callables returned by factory or initializer
functions directly to class attributes and invoke them through an instance.
Any exposed copy/paste or no-op callable must tolerate an extra leading
`self` argument, for example by accepting `*args, **kwargs`. Do not rely on
exact zero- or one-argument signatures for callables that test code may store
and invoke this way. This applies especially to functions returned by
`init_*_clipboard` initializers.

## Cross-platform import safety

The official evaluator may import the generated package on a different
operating system. Every package module must import successfully on Windows,
macOS, and Linux. Do not call platform-only APIs such as `ctypes.WinDLL`,
macOS AppKit, Qt, or platform command discovery at module import time. Use
lazy imports, availability guards, or backend selection inside functions so
that importing any submodule is safe on unsupported platforms.

## Cleanup and stopping

Do not recursively delete generated cache, build, egg-info, or temporary
install directories at the end of the task; leave them in place. After the
implementation and reasonable self-checks pass, write the SAIGE result and stop
promptly. Avoid prolonged hidden-test speculation or repeated destructive
cleanup attempts. Once the install check and `pytest` self-checks pass, do not
make further tool calls; write the final status and end the turn immediately.

## Task specification

{{TASK_SPECIFICATION}}
