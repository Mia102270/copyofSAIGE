---
name: progressive-message-fetching
description: Persist and retrieve structured cross-agent results on demand, with explicit evidence, integration status, and repository completion gates.
---

# Progressive Message Fetching

Use filesystem channels under `$REPO_ROOT/.mails/` for durable, context-light coordination. Tool messages may signal availability, but the file result is the integration record.

## Result Ownership

Each agent writes only to the path matching its task-tree position:

- root: `.mails/root/result.txt`
- depth-1 child: `.mails/root/<subtask>/result.txt`

Never overwrite another agent's result. Create the position directory when it does not exist. Additional evidence belongs beside that agent's `result.txt`.

Only durable, compact coordination evidence belongs under `.mails`. Virtual environments, dependency caches, extracted archives, copied workspaces, build trees, and test sandboxes must use an operating-system temporary directory outside the repository and be removed after use. A child must not make `.mails` recursively contain another project checkout or environment.

## Child Result Format

A child result starts with exactly one of:

```text
Status: success
Status: failure
Status: terminated
```

Then include these labeled fields:

```text
Scope: <what was and was not done>
Outputs: <files or findings>
Evidence: <commands and observable results>
Risks: <remaining uncertainty or none>
Dependencies: <inputs consumed or none>
```

Keep the report concise. A write-capable child must list every path it intentionally changed. A read-only child must state that it changed no source files.

## Progressive Fetching

- Fetch a child result when the root is ready to inspect or integrate that subtask, not all results preemptively.
- Wait only for results required by the next integration step.
- Do not push large context through coordination tools when it can be persisted as scoped evidence.
- A missing or malformed result is an incomplete subtask even if the tool reports that the child stopped.

## Root Integration Gate

Before writing `.mails/root/result.txt`, the root must have:

1. fetched every required child result;
2. inspected and accepted or rejected each contribution;
3. checked the requirement contract against the final tree;
4. run the repository-wide integration gate;
5. recorded unresolved failures honestly.

The integration gate is derived from the task specification and normally covers:

- packaging metadata exists and wheel plus source distribution build successfully;
- the wheel contents include the required modules, packages, resources, and entry points;
- a fresh virtual environment installs the built wheel without relying on an editable checkout;
- required modules and public symbols import from a clean interpreter launched outside the repository, with task-related `PYTHONPATH` entries removed;
- imported module paths resolve inside the fresh environment rather than the workspace or a preinstalled same-name package;
- third-party runtime imports are represented by dependency metadata, with optional dependencies guarded appropriately;
- repository self-tests pass;
- specified examples or CLI entry points receive a smoke check when applicable;
- platform-specific imports are lazy or guarded;
- generated artifacts and package data are included;
- no child-owned result is mistaken for root completion.

Do not access benchmark-hidden tests or the original repository. If a check cannot run, record it as a risk or failure rather than claiming it passed.

An editable install may be used during development, but it is not evidence for the final install or import checks. Do not repair the host interpreter by installing or downgrading dependencies and then treat that environment as proof of repository reproducibility. Express required versions or compatibility behavior in the repository and verify them in the fresh environment.

For Python repositories, retain concise evidence for the artifact build, wheel-content audit, fresh install, outside-repository import, dependency audit, self-tests, and applicable CLI smoke checks. A failed artifact, clean import, or required dependency check fails the integration gate even when workspace-local tests pass.

## Root Result Format

The final root result must start with a status and contain machine-readable summary fields:

```text
Status: success | failure | terminated
SAIGE-Delegation: real-agent
Contract-Agent: success | failure | terminated
Children-Spawned: <integer>
Children-Integrated: <integer>
Integration-Gate: passed | failed
Artifact-Build: passed | failed | not-applicable
Artifact-Audit: passed | failed | not-applicable
Clean-Install: passed | failed | not-applicable
Clean-Import: passed | failed | not-applicable
Dependency-Audit: passed | failed | not-applicable
Self-Tests: passed | failed | not-applicable
Contract-Review: passed | failed | not-applicable
Requirement-Coverage: complete | incomplete
Summary: <concise outcome>
Risks: <remaining uncertainty or none>
```

Use `Status: success` only when the integration gate passed and requirement coverage is complete. A capability failure, missing contract result, rejected required contribution, or failed repository-wide check makes the root status `failure`.
