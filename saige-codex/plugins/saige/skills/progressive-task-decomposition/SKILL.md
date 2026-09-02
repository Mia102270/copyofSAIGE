---
name: progressive-task-decomposition
description: Decompose repository work progressively, delegate independent high-value subtasks, and integrate them through explicit contracts and acceptance checks.
---

# Progressive Task Decomposition

Treat the current task as a dynamically discovered execution tree. Delegate work only when doing so improves coverage, independence, or verification quality; the goal is better repository correctness, not a target agent count.

## Capability Gate

Before editing source files, inspect the tools actually available in the session. A configuration flag or this skill's presence is not evidence that delegation works.

- If no agent-creation tool is available, record a capability failure through `progressive-message-fetching` and stop. Never present a single-agent fallback as SAIGE.
- Maximum depth is 1. Only the root may create agents, and depth-1 agents must not create additional agents.

## Contract-First Start

After the root reads the task specification, create one read-only agent at position `root/contract` before implementation. Give it the original specification, not the root's proposed design. Its job is to write `.mails/root/contract/result.txt` with an independent checklist covering:

- required package layout and public API;
- behavioral invariants, errors, and edge cases;
- installation, import, dependency, and cross-platform constraints;
- ambiguous requirements and likely integration risks.

The contract agent writes only to its `.mails/` position. The root uses this independent result to plan implementation and final verification. This is the minimum real-agent treatment for a valid SAIGE run.

Turn the accepted checklist into a compact coverage matrix before implementation. For each externally observable requirement, track the public surface, normal behavior, boundary or error behavior, and the evidence that will verify it. Do not mark a requirement covered merely because a self-authored implementation test exercises the same assumption.

## Delegation Decisions

As implementation unfolds, delegate another subtask only when all of the following are true:

1. Its inputs and acceptance criteria are known now.
2. It can proceed without frequent synchronization with the root.
3. Its allowed write paths can be made disjoint from concurrent work, or it is read-only.
4. It covers meaningful core behavior, a substantial independent artifact, compatibility analysis, or adversarial verification.
5. The root can inspect and integrate its result before completion.

Good delegation classes include independent core modules, large deterministic resources, platform adapters, compatibility matrices, and black-box audits derived from the original specification.

Avoid delegating trivial metadata, documentation, a single command invocation, or tests derived only from the root's implementation assumptions when higher-value work is available. Do not create agents merely to satisfy the treatment condition beyond the contract agent.

Keep coupled architecture, shared invariants, conflict resolution, and final integration with the root. With limited concurrency, prefer one high-value child over several shallow children.

## Independent Review

After implementation is integrated but before completion, create a read-only reviewer at `root/packaging` when the task produces an installable Python repository. Give it the original specification and the final workspace, without the root's expected diagnosis. It audits:

- build-system and package discovery configuration;
- runtime imports against declared dependencies;
- wheel and source-distribution contents, including package data;
- installation into a fresh environment and imports from outside the repository;
- entry points and platform-sensitive import behavior when required.

The reviewer may write only its concise report and small text evidence beneath `.mails/root/packaging/`. It must create virtual environments, extracted artifacts, copied project trees, wheel caches, and other bulky or recursive temporary data outside the repository with the operating system's temporary-directory facility, and remove those temporary paths when done. Never place an environment or project copy under `.mails` or any generated package directory.

For behavior-heavy tasks, use a read-only `root/contract-review` agent when one independent review can materially test the highest-risk invariants, public API, state transitions, or error semantics. Prefer this reviewer over delegating more implementation. Reviewers must report minimal reproductions and evidence, not edit source. The root fixes general root causes, reruns the affected checks, and then runs the full integration gate.

Do not use benchmark-hidden tests, the original repository, or task-specific knowledge unavailable from the specification. Independent review is a check against the contract, not a hidden-test guessing exercise.

## Failure Clustering

When checks fail, group failures by likely shared cause before editing: packaging/import, dependency declaration, public API, state initialization, argument propagation, error semantics, compatibility, or platform behavior. Fix the smallest shared cause, run its minimal reproduction, then the affected group, then the repository gate. Repeating an unchanged full test command is not progress; switch to a more independent check after two unchanged results.

## Sub-Agent Contract

Every delegated prompt must state:

```text
Goal: <one independently verifiable outcome>
Position: root/<subtask>
Mode: read-only | write
Allowed paths: <exclusive paths, or .mails-only>
Inputs: <specification and dependencies>
Acceptance criteria: <observable checks>
Evidence required: <tests, audit notes, or generated artifacts>
Stop condition: <explicit completion or blocker signal>
Recursion: do not create further agents
```

Do not prescribe implementation details that would destroy the child's independence unless they are required interfaces. For verification agents, provide the original requirements and observable surface rather than the root's expected answer.

## Integration

A child `Status: success` means its scoped contract is ready for review, not that the repository is correct.

For every child result, the root must:

1. fetch the result only when integration is ready;
2. inspect the claimed files or evidence;
3. run relevant checks from the workspace;
4. resolve overlap and interface mismatches;
5. record accepted or rejected integration in the root result.

The root alone owns the final repository-wide integration gate and completion decision.
