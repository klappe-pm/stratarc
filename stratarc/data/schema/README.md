# schema

`hooks.schema.json` validates `hooks/hooks.json`, the canonical hook registry: each of the nine canonical events maps to a list of hook groups, each group carries an optional tool `matcher` and a non-empty list of command hooks with an optional timeout in seconds. The `hook-registry` check in `stratarc/validate.py` enforces the same contract with the standard library on every `validate`, `sync`, `check` and `diff`, and the tests hold the two in agreement.

`permissions.schema.json` validates `permissions.json`, the single permission policy every adapter translates: `schemaVersion` 1, the `allow`, `deny` and `ask` rule lists, the writable runtime directories, the Codex approval policy, network and shell environment settings, and the auto-mode guidance block. Unknown top-level keys are accepted, matching the engine's loader.

`components.schema.json` validates `components.json`, the manifest of external components: MCP servers, plugins, foreign hook groups, third-party skills and dependencies, plus per-runtime settings. Checks that need code, such as unique entry names and the token-shaped value scan, are listed in the schema's `$comment`.

`drift.schema.json` validates `drift.json`, the definition of what counts as drift: rule severities, waivers and tiers. `stratarc/drift_definition.py` enforces the same contract with the standard library before every drift report, and the tests hold the two in agreement. `drift-report.schema.json` describes what `stratarc drift --format json` prints.
