# SAIGE prompt template

Status: **v6**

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

Before editing the repository, verify that an agent-creation tool such as
`spawn_agent` is actually present in the current session. Do not infer availability
from a configuration flag or from the presence of a skill. If no such tool is
available, write `.mails/root/result.txt` with `Status: failure` and a precise
capability diagnosis, then stop without implementing the repository. Such a run is
invalid as a SAIGE observation and must never silently degrade to Single.

After understanding the specification, follow the skills' contract-first flow:
create one read-only contract agent from the original specification before
editing source files. Its independent API, behavior, installation, and risk
checklist is the minimum real-agent SAIGE treatment. Then delegate additional
work only when it is a ready, high-value, independently verifiable subtask with
explicit path ownership. Do not use trivial documentation, metadata, or a lone
test command as a substitute for meaningful decomposition.

The root owns architecture, integration, conflict resolution, and the final
repository-wide gate. A child success is not repository completion. Maximum
recursive depth is 1: sub-agents must not create further agents. Persist,
inspect, and integrate results according to `progressive-message-fetching`.

Maintain a contract coverage matrix from the independent contract result. For
installable Python repositories, use a read-only packaging reviewer after
integration. For behavior-heavy work, prefer an independent contract reviewer
over shallow module splitting when it can challenge public API, state, error,
and compatibility assumptions. Cluster failures by shared root cause before
editing and validate the minimal cause before rerunning the full gate.
Reviewer reports under `.mails` must remain small and textual. Put virtual
environments, extracted artifacts, copied workspaces, caches, and test sandboxes
in an operating-system temporary directory outside the repository, and remove
them after the check.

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
install directories at the end of the task; leave them in place. After
implementation, run the artifact-based clean installation and outside-
repository import checks in the integration gate defined by
`progressive-message-fetching`, reconcile it with the independent contract,
and write the structured root result. Avoid prolonged hidden-test speculation
or repeated destructive cleanup attempts. Once the integration gate passes,
write the final status and end the turn immediately.

## Task specification

{{TASK_SPECIFICATION}}
