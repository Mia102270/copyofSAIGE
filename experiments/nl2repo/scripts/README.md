# Experiment scripts

Available utilities:

- `catalog_tasks.py`: validates the four required metadata files for every task
  and writes a CSV manifest without assigning unsupported difficulty labels.
- `run_codex_task.ps1`: renders a frozen prompt, starts an isolated Codex home, monitors SAIGE mail results, supports pytest-idle early stop via `-IdleStopSeconds`,
  captures JSONL/stderr, and enforces the configured generation timeout. Formal
  runs require a VS Code integrated terminal and explicitly set
  `approval_policy="never"` plus the built-in `default_permissions=":workspace"`
  profile at both the isolated-config and `exec` invocation layers; automatic
  Guardian approval is not part of the experiment protocol.
- `test_experiment_host.ps1`: verifies that the command is running from a VS
  Code integrated terminal, records the exact CLI binary/version/hash, checks
  the required CLI flags, and confirms that the local CC Switch route is
  listening before a paid model run starts.
- `test_vscode_write_smoke.ps1`: performs one minimal model-backed file-write
  test from a VS Code terminal. It fails unless the exact file is created and
  stderr contains none of `CreateRestrictedToken`, `read-only sandbox`, or
  `Guardian`. It checks elevated Windows sandbox provisioning before contacting
  the model, so an incomplete setup does not consume another model request. A
  Codex exit code of zero alone is not treated as success.

Remaining utilities:

- prepare a clean task workspace from an NL2Repo specification;
- map the completed workspace into the official evaluator;
- preserve test output and normalized metadata;
- collect and aggregate root/sub-agent token usage without cross-run mixing;
- sanitize trajectory material before team archival.

Scripts will be implemented only after the official evaluator paths and the
local Codex/CC Switch execution method have been verified.
