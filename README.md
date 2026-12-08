<p align="center">
  <a href="https://github.com/klappe-pm/stratarc"><img src="https://raw.githubusercontent.com/klappe-pm/stratarc/main/.github/stratarc-banner.svg" alt="A terminal window: stratarc sync is typed, the stratarc wordmark appears, and each runtime is checked off" width="760"></a>
</p>

<h1 align="center">stratarc</h1>

<p align="center">
  One agent configuration source, rendered into any agent runtime you use.
</p>

<p align="center">
  <a href="https://pypi.org/project/stratarc/"><img src="https://img.shields.io/pypi/v/stratarc?style=flat-square&color=3ddc84&labelColor=162233&label=PyPI" alt="PyPI version"></a>
  <a href="https://pypi.org/project/stratarc/"><img src="https://img.shields.io/pypi/pyversions/stratarc?style=flat-square&color=5aa9ff&labelColor=162233&label=Python" alt="Python versions"></a>
  <a href="https://github.com/klappe-pm/stratarc/tags"><img src="https://img.shields.io/github/v/tag/klappe-pm/stratarc?style=flat-square&color=3ddc84&labelColor=162233&label=release" alt="Latest release"></a>
  <a href="https://github.com/klappe-pm/stratarc/blob/main/LICENSE"><img src="https://img.shields.io/github/license/klappe-pm/stratarc?style=flat-square&color=5aa9ff&labelColor=162233&label=license" alt="MIT license"></a>
  <a href="https://github.com/klappe-pm/stratarc/blob/main/pyproject.toml"><img src="https://img.shields.io/badge/dependencies-none-3ddc84?style=flat-square&labelColor=162233" alt="No runtime dependencies"></a>
  <a href="https://github.com/klappe-pm/stratarc/blob/main/docs/README.md"><img src="https://img.shields.io/badge/runtimes-6-5aa9ff?style=flat-square&labelColor=162233" alt="Six supported runtimes"></a>
</p>

<p align="center">
  <a href="#installation">Installation</a> ·
  <a href="#quick-start">Quick Start</a> ·
  <a href="#how-it-works">How It Works</a> ·
  <a href="#commands">Commands</a> ·
  <a href="https://github.com/klappe-pm/stratarc/blob/main/docs/README.md">Docs</a> ·
  <a href="#contributing">Contributing</a>
</p>

---

If you use more than one coding agent, you already know the problem. Claude Code wants a `CLAUDE.md` and a `settings.json`. Codex wants `AGENTS.md`. Gemini CLI, Cursor, OpenCode and Antigravity CLI each want their own layout, their own hook format and their own idea of what a rule or a skill looks like. You end up with five copies of the same instructions, and they drift apart the moment you stop paying attention.

Stratarc gives you one place to write it all down. You keep a single source tree of instructions, rules, hooks, skills, commands, agents and permissions. Stratarc compiles that tree into the native format of any runtime you enable and deploys it into the right directory. Edit once, sync, and every agent receives as much of that configuration as its runtime can express. Where a runtime has no equivalent (Cursor takes no skills, commands or agents, for one), nothing is invented: the [runtimes reference](https://github.com/klappe-pm/stratarc/blob/main/docs/reference/runtimes/README.md) lists what each runtime receives and what it does not.

## Why Stratarc?

| Without Stratarc | With Stratarc |
| --- | --- |
| Edit five config files, forget one, and the runtimes diverge | Edit one source, sync once, and every runtime gets the parts it supports |
| Copy rules between runtimes and fix the formatting by hand | Write a rule once; each adapter renders the runtime's own format |
| No record of what is deployed where | The control plane lists every item and the runtimes and projects it reaches |
| Hand-merge project config into global settings | Project configuration is delivered from the same source tree |
| Locked to the runtimes a tool ships with | Bring your own runtime with one Python file |

## Who This Is For

- Developers using two or more AI coding agents who want them to behave the same way.
- Teams standardizing agent configuration across members, with the source tree kept in git.
- Anyone tired of copying rules between runtimes.
- Anyone who wants to try a new agent without rewriting their setup.

## Highlights

- **Any runtime, one source.** Claude Code, Codex, Gemini CLI, Cursor, OpenCode and Antigravity CLI are all rendered from the same tree; enable the ones you use.
- **Everything agents read.** Instructions, rules, hooks, skills, commands, subagents and permissions, each translated into the form the runtime expects.
- **Safe by default.** `diff` and `check` show exactly what would change before `sync` writes anything, and Stratarc writes only files it owns, merging into shared settings files without touching keys it does not own.
- **Validated before deploy.** The source root's hook registry and component manifest are checked against the contracts in the bundled JSON Schemas, and the rest against the engine's own rules, before every run writes anything.
- **Projects too.** Managed project checkouts receive their configuration alongside the user-level runtime directories.
- **Bring your own runtime.** A runtime Stratarc does not ship with is one Python file in your source root; `stratarc adapter new` writes the starting point, and it is managed like the rest.
- **Nothing to install but Python.** Pure standard library at runtime, no dependencies.

## Installation

Stratarc needs Python 3.11 or newer. [pipx](https://pipx.pypa.io/) is the easiest way to get a command-line tool onto your path:

```bash
pipx install stratarc
```

Or pin a tagged release straight from GitHub, here 0.6.0, the newest release published to PyPI:

```bash
pipx install git+https://github.com/klappe-pm/stratarc@v0.6.0
```

The docs on the default branch describe the code there, which can be ahead of the newest release (see Unreleased in the [changelog](CHANGELOG.md)); install from `git+https://github.com/klappe-pm/stratarc` without a tag to match them exactly.

Then check the install and see which runtimes Stratarc found on your machine:

```bash
stratarc doctor
```

## Quick Start

Scaffold a source root wherever you like to keep it:

```bash
stratarc init ~/stratarc-source
```

Open `~/stratarc-source/stratarc.toml` and enable the runtimes you use. Then fill in the rules, skills and hooks under the same directory; every file the scaffold writes is commented, so it shows you where each piece goes.

Preview what a deploy would change. `diff` is read only, so run it as often as you like:

```bash
cd ~/stratarc-source && stratarc diff
```

When the diff looks right, write it out to the enabled runtimes that are installed:

```bash
cd ~/stratarc-source && stratarc sync
```

That is the whole loop. From here on, changing your agent setup means editing one tree and running `sync`.

## How It Works

A source root is an ordinary directory. This is roughly what `stratarc init` gives you:

```text
stratarc-source/
├── stratarc.toml        which runtimes are enabled and where they live
├── AGENTS.md            shared instructions any runtime receives
├── rules/               one Markdown file per rule, plus tiers.json
├── hooks/               hook scripts and hooks.json, the hook registry
├── skills/              one folder per skill
├── commands/            slash commands
├── agents/              subagent definitions
├── permissions.json     the single permission policy
├── components.json      MCP servers, plugins and other external components
├── projects/roots/      control-plane.md and per-project configuration overrides
└── templates/project/   the starting point for a new project
```

A source root made by Stratarc 0.3 keeps `control-plane.md` at the top and the project overrides in `projects-root/`; the `[layout]` table in `stratarc.toml` says which a root uses.

On `sync`, Stratarc validates the tree, hands it to one adapter per enabled runtime, and each adapter renders the files that runtime expects into its target directory.

```mermaid
flowchart LR
    source["Source root"] --> validate["Validate against the JSON Schemas and engine rules"]
    validate --> adapters["One adapter per enabled runtime renders its files"]
    adapters --> check["diff and check compare, and write nothing"]
    check --> sync["sync writes each installed runtime's native files"]
    sync --> claude["Claude Code: ~/.claude"]
    sync --> codex["Codex: ~/.codex"]
    sync --> gemini["Gemini CLI: ~/.gemini"]
    sync --> cursor["Cursor: ~/.cursor"]
    sync --> opencode["OpenCode: ~/.config/opencode"]
    sync --> agy["Antigravity CLI: ~/.gemini/antigravity-cli"]
```

The targets above are the defaults; `stratarc.toml` moves them. The table lists what each runtime receives:

| Runtime | Target | Receives |
| --- | --- | --- |
| Claude Code | `~/.claude` | `CLAUDE.md`, `settings.json`, hooks, skills, commands, agents |
| Codex | `~/.codex` | `AGENTS.md`, `config.toml`, rules, hooks, skills, prompts |
| Gemini CLI | `~/.gemini` | `GEMINI.md`, `settings.json`, policies, hooks, skills |
| Cursor | `~/.cursor` | rules, hooks, `hooks.json`, `mcp.json` |
| OpenCode | `~/.config/opencode` | `AGENTS.md`, `opencode.jsonc`, rules, hooks, skills |
| Antigravity CLI | `~/.gemini/antigravity-cli` | skills, `settings.json` model |

The runtime directories are generated output. Change the source, run `sync`, and they are rebuilt. `sync --verify` proves that what is on disk matches what the adapters render; it does not prove that a runtime loads and enforces them. Each adapter records the newest runtime version it was tested against, and `stratarc adapter status` compares that with the version you have installed.

A complete worked example lives in [examples/notes-cli](https://github.com/klappe-pm/stratarc/tree/main/examples/notes-cli): a small source root beside the exact output each runtime receives from it.

## Commands

| Command | What it does |
| --- | --- |
| `stratarc setup` | Walks through creating a source root, choosing runtimes and the first deploy. |
| `stratarc init TARGET` | Scaffolds a new source root from the bundled template. |
| `stratarc doctor` | Reports the health of the install without changing anything. |
| `stratarc validate` | Checks the source root's hook registry and component manifest against the bundled schema contracts, and the rest against the engine's rules. |
| `stratarc diff` | Prints what a sync would change and writes nothing. |
| `stratarc check` | Compares each runtime directory with the source and exits 6 when anything is stale. |
| `stratarc sync` | Renders the source root into the enabled runtimes and managed projects. |
| `stratarc prune` | Removes files a runtime holds that the source no longer produces. |
| `stratarc reconcile` | Refreshes `control-plane.md`, the table that records which item reaches which scope. |
| `stratarc projects` | Delivers each project's configuration from the project configuration directory (`projects/roots/` in a new source root) into its checkout. `sync` runs it for you. |
| `stratarc gen-rules-digest` | Renders the rules digest, or embeds and checks it inside hand-authored instruction files. |
| `stratarc components` | Validates `components.json` and, with `--list`, prints what it declares. |
| `stratarc drift` | Reports where project checkouts differ from what the control plane delivers. |
| `stratarc workflows` | Checks and shows the optional workflow module configuration. |
| `stratarc adapter` | Lists the adapters, and writes the starting point for a runtime of your own. |

Running `stratarc` with no arguments starts a guided setup the first time; after that it shows the status of the install and the commands to run next. `stratarc help COMMAND` shows one command's help, the same as `stratarc COMMAND --help`.

Every command accepts `--help` and `--json`. The [CLI reference](https://github.com/klappe-pm/stratarc/blob/main/docs/reference/cli.md) covers the full surface, including exit statuses and the JSON envelope, and the [command reference](https://github.com/klappe-pm/stratarc/blob/main/docs/reference/generated/commands.md) lists every command and option, generated from the parser.

## Documentation

The docs live in one tree under `docs/`, following the [Diátaxis](https://diataxis.fr/) layout: tutorials, how-to guides, reference and explanation.

- **Using it:** start with [getting started](https://github.com/klappe-pm/stratarc/blob/main/docs/tutorials/getting-started.md), then browse the rest of [docs](https://github.com/klappe-pm/stratarc/blob/main/docs/README.md).
- **Hacking on it:** start with [first contribution](https://github.com/klappe-pm/stratarc/blob/main/docs/tutorials/first-contribution.md), which sits in the same tree.
- **What ships:** the [changelog](https://github.com/klappe-pm/stratarc/blob/main/CHANGELOG.md).

## Contributing

Contributions are welcome. Read [CONTRIBUTING.md](https://github.com/klappe-pm/stratarc/blob/main/CONTRIBUTING.md) first; it will save you a round trip. If you are stuck or have found a bug, [SUPPORT.md](https://github.com/klappe-pm/stratarc/blob/main/SUPPORT.md) says where to ask and where to file an issue.

## Security

Please report vulnerabilities privately as described in [SECURITY.md](https://github.com/klappe-pm/stratarc/blob/main/SECURITY.md) rather than opening a public issue.

## License

Stratarc is released under the [MIT License](https://github.com/klappe-pm/stratarc/blob/main/LICENSE).
