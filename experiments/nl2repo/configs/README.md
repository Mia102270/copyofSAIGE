# Configuration Notes

The TOML files in this directory are frozen Codex profiles for the evaluated
methods.

- `codex-single.toml`: Single Agent profile
- `codex-saige.toml`: SAIGE profile

These profiles assume a local CC Switch model adapter. The model route and
catalog file are environment-specific; replace them with the values provided
by the deployed adapter.

`benchmark-version.txt` records the upstream NL2RepoBench commit used for
task metadata and evaluation.
