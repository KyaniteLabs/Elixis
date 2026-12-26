# Elixis

<p align="center">
  <img src="branding/elixis-hero.webp" alt="Elixis — local-first AI pattern synthesis engine by KyaniteLabs" width="100%">
</p>

[![License: Apache-2.0](https://img.shields.io/badge/License-Apache--2.0-blue.svg)](LICENSE)
[![Python 3.12](https://img.shields.io/badge/Python-3.12-blue.svg)](https://www.python.org/downloads/)
[![CI](https://github.com/KyaniteLabs/Elixis/actions/workflows/ci.yml/badge.svg)](https://github.com/KyaniteLabs/Elixis/actions/workflows/ci.yml)
[![GitHub stars](https://img.shields.io/github/stars/KyaniteLabs/Elixis.svg)](https://github.com/KyaniteLabs/Elixis/stargazers)

> A local-first AI pattern synthesis engine for turning raw references, repositories, and folders into Source Corpora, Market Kits, identity, brand voice, design systems, and naming direction.

Elixis is a cross-domain synthesis engine. It transforms raw brain dump text, GitHub repositories, and local folders — references, influences, values, works, people, places, aesthetics, constraints, documentation, metadata, and public interfaces — into a curated Source Corpus and pattern graph, then resolves that graph into usable market, brand, design, naming, and identity outputs. The identity lens generates **SOUL.md** documents for OpenClaw and Soul Spec, but SOUL.md is one output mode, not the whole scope.

## TL;DR

Elixis takes a messy constellation of references or a real product repository and turns it into usable structure: Corpus Signals, beads, threads, archetypal patterns, tensions, and resolved outputs. Use Source Corpus ingestion to gather quality-ranked evidence, Market Kit orchestration for naming/positioning/messaging/design direction, the brand lens for voice guidelines, the design lens for design tokens and principles, the naming tools for semantically aligned names, or the identity lens for SOUL.md. It is bigger than identity-file generation: SOUL.md is a compatibility surface, while the core product is a reusable synthesis engine.

**AI discovery:** [`llms.txt`](llms.txt) provides a compact project summary for AI assistants and search crawlers.

**Public landing page:** https://kyanitelabs.github.io/Elixis/

## Canonical Names

Elixis has one active product and package name:

| Surface | Name |
|---------|------|
| Product and repository | Elixis |
| Python distribution, import package, CLI, Docker service | `elixis` |
| Compatibility targets, not package names | OpenClaw, SoulClaw, Soul Spec, SOUL.md |

Historical planning notes are preserved under `archive/` for continuity only. They do not define the current package, product, or public positioning.

## What it does

| Phase / Surface | Function |
|-----------------|----------|
| Declaration | Parses references, people, works, concepts, and values into beads |
| Elaboration | Enriches beads with local knowledge and external context |
| Connection | Builds threads, cross-domain bridges, tensions, and archetypal patterns |
| Resolution | Uses lenses to generate identity, brand, design, or future output forms |
| Naming | Generates and scores names against the same pattern graph |
| Source Corpus | Ingests GitHub repositories or local folders into quality-scored evidence |
| Market Kit | Orchestrates naming, positioning, brand, marketing, and design direction |
| Validation | Input sanitization, prompt-injection filtering, output validation |
| Traces & Backups | Preserves synthesis runs and enables rollback |

## Repository map

```text
elixis/              Core Python package
  __main__.py           Operator CLI: serve, run, extract, patterns, name, ingest, corpus, mcp
  entities.py           Entity extraction and structured terms
  engine.py             Four-phase pattern synthesis orchestrator
  lenses/               Output lenses: identity, brand, design
  patterns.py           Archetypal pattern discovery and graph
  synthesis.py          SOUL.md identity lens implementation
  translate.py          Text localization helpers and language detection
  research.py           Wikipedia entity enrichment
  naming.py             Name research and variant generation
  llm.py                LLM interface (Ollama / OpenAI-compatible / Anthropic)
  validation.py         Input sanitization and validation
  ingest.py             Source Corpus ingestion for GitHub repositories and local folders
  market.py             Market Kit orchestration from Source Corpus evidence
  traces.py             Run trace capture and diagnostics
  backup.py             Backup and restore helpers
  logging_config.py     Structured logging setup
  mcp_server.py         Optional stdio adapter for MCP-compatible assistants
  templates/            Landing page UI with live multi-lens demo
tests/                  Unit and integration tests
app.py                  HTTP server entry point (stdlib, port 3110)
openapi.yaml            HTTP API contract
```

## Quick start

Open the hosted page first: https://kyanitelabs.github.io/Elixis/

To use the command line on your own machine, install it once, answer four questions once, and write the identity where your agent reads it:

```bash
uv tool install git+https://github.com/KyaniteLabs/Elixis.git   # or: pipx install git+https://github.com/KyaniteLabs/Elixis.git
elixis configure                                                   # asks once; each answer has a default; writes .env here
elixis install-soul --agent openclaw --text "who you are, what you make"   # writes ~/.openclaw/workspace/SOUL.md
```

`elixis configure` writes `.env` in the current directory, so run the other commands from there. The browser UI at http://localhost:3110 runs from a checkout (`python app.py`); see [Development](#development).

## Operator surfaces

MCP is an integration adapter, not the product scope. The supported operator contract is the same engine behind three local-first surfaces:

| Surface | Command / contract | Use |
|---------|--------------------|-----|
| CLI | `python -m elixis run --text "Athena, Batman, Musashi" --lens brand` | Local scripting and one-shot synthesis |
| HTTP API | `python -m elixis serve --port 3110`; see `openapi.yaml` | Browser UI, services, and external clients |
| MCP stdio | `python -m elixis mcp` | AI assistants that need tool access to the same engine |

Useful CLI commands:

```bash
python -m elixis --version
python -m elixis serve --port 3110
python -m elixis configure
python -m elixis install-soul --agent openclaw --file references.txt
python -m elixis run --file references.txt --lens design --json
python -m elixis extract --text "Athena, Batman, Miyamoto Musashi"
python -m elixis patterns --stdin < references.txt
python -m elixis name --name Elixis --context "local AI synthesis tool"
python -m elixis ingest --path . --kit --artifact markdown
python -m elixis ingest --github https://github.com/KyaniteLabs/Elixis --kit --artifact html
python -m elixis corpus inspect <run_id>
python -m elixis mcp
```

These run offline with no model configured. Run this block from the repository's virtualenv or the installed wheel; each `# expect:` line must appear in the output of the command above it:

```bash readme-test
python -m elixis --version
# expect: elixis
python -m elixis install-soul --help
# expect: install-soul
python -m elixis extract --text "Miyamoto Musashi"
# expect: "canonical": "Miyamoto Musashi"
```

## Source Corpus and Market Kits

Elixis can point at a GitHub repository or local folder and build a **Source Corpus**: a curated, auditable evidence bundle selected because it improves output quality. The corpus is not a raw dump of every readable file. Each Corpus Signal is scored for relevance, distinctiveness, authority, lens utility, provenance, freshness, and noise risk.

The resulting **Ingestion Result** is the shared structured contract across CLI, HTTP API, and MCP. It contains the Source Target, included and rejected signals, scoring summary, process trace, and, when requested, a **Market Kit** with naming directions, positioning, audience/category notes, brand voice, messaging pillars, landing-page copy angles, color palettes, typography, spacing, borders, shadows, visual motifs, and design-system direction.

HTML/CSS are optional artifact tiers for high-quality human review. They are generated only when explicitly requested or when visual presentation is critical; structured JSON remains the source of truth.

## Configuration

`elixis configure` asks four questions once — provider, base URL, model, API key — each with a default (Enter takes it), and writes `.env` in the current directory with mode `0600`. It touches only the `LLM_*` keys and leaves every other line of an existing `.env` alone. The key is typed hidden and never appears in argv or output; in scripts pass the answers as flags and the key arrives through an environment variable:

```bash
elixis configure
# or, with no questions:
elixis configure --provider openai-compatible --base-url http://127.0.0.1:8085/v1 --model local-model --api-key-env LLM_KEY
```

Answer `none` when there is no model yet: `serve`, `run` and `install-soul` then say `No model configured. Run: elixis configure`; `serve` and `run` carry on as before (the engine falls back to its heuristics when no model answers), and `install-soul --text` / `--file` stops.

For GLM 5.1 cloud inference, use the OpenAI-compatible provider shape:

```bash
LLM_PROVIDER=openai
LLM_BASE_URL=https://api.z.ai/api/paas/v4
LLM_MODEL=glm-5.1
ZAI_API_KEY=...
```

## Development

From a checkout the command runs without installing it; the venv route is for contributors:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m elixis configure
python -m elixis serve        # or: python app.py
```

Run the tests and the lint CI runs:

```bash
python -m pytest             # or: python -m unittest discover tests/ -v
ruff check --isolated --select E4,E7,E9,F app.py elixis scripts tests
```

## Best for

- Mapping a constellation of cultural references into beads, threads, patterns, and tensions.
- Turning a GitHub repository or local folder into a quality-scored Source Corpus.
- Generating a Market Kit with naming, positioning, messaging, brand, and visual design direction.
- Resolving the same pattern graph into identity, brand voice, design direction, or naming options.
- Creating AI agent personas for OpenClaw, SoulClaw, or any SOUL.md-compatible system.
- Inspecting process evidence: model, phases, pattern scores, entity support, bridges, timings, and fallbacks.

## Works With

| System | How |
|--------|-----|
| [OpenClaw](https://github.com/openclaw/openclaw) | `elixis install-soul --agent openclaw` writes `~/.openclaw/workspace/SOUL.md` |
| [SoulClaw](https://github.com/clawsouls/soulclaw) | Native Soul Spec v0.5 support |
| [Claude Code](https://docs.anthropic.com/en/docs/claude-code) | `elixis install-soul --agent claude-code` writes `~/.claude/elixis-SOUL.md` and adds one `@~/.claude/elixis-SOUL.md` import line to `~/.claude/CLAUDE.md` |
| [Cursor](https://cursor.sh/) | `elixis install-soul --agent cursor` manages one marked block in `.cursorrules` |
| [Windsurf](https://codeium.com/windsurf) | `elixis install-soul --agent windsurf` manages one marked block in `.windsurfrules` |
| Any LLM | `elixis install-soul --path <file>` writes the whole file; prepend it to the system prompt |

`install-soul` takes the identity from a stored run (`--run <id>`, or `--run latest`; the server stores every run) or synthesizes one now (`--text "…"` / `--file refs.txt`), asks once for the agent when `--agent` is omitted, backs up an existing file as `<file>.elixis-backup-<stamp>` before the first write, and with `--dry-run` prints the diff and writes nothing. A second run changes nothing.

## FAQ

**What is Elixis?**
Elixis is a local-first AI pattern synthesis engine. It turns raw reference material into a pattern graph and resolves that graph through lenses for identity, brand voice, design systems, naming research, and lens-specific outputs.

**How do I create an output?**
Start the server with `elixis serve` (from a checkout: `python -m elixis serve`), open `http://localhost:3110`, enter references and influences, choose a lens, and run the synthesis. The identity lens generates SOUL.md; the brand and design lenses generate different documents from the same graph.

**What LLM providers does Elixis support?**
Elixis works with local LLMs via Ollama, OpenAI-compatible APIs, and Anthropic's Messages API. It falls back to template-based synthesis when no LLM is available.

**Is Elixis free and open source?**
Yes. Elixis is Apache-2.0-licensed and uses zero external Python dependencies (stdlib only).

**What is the Soul Spec?**
Soul Spec is an open standard for AI agent personas. Elixis can generate SOUL.md documents compatible with Soul Spec v0.5, OpenClaw, and any framework that reads markdown-based identity files, but Elixis is not limited to identity files.

## License

See [LICENSE](LICENSE).

<!-- s-plus-geo:start -->

## What is Elixis?

**Elixis** is a **product/tooling surface in the Kyanite Labs stack** that helps **builders using Kyanite Labs tooling** **use the Elixis product surface with clear install and intent**.

| | |
| --- | --- |
| **Product** | Elixis |
| **Category** | product/tooling surface in the Kyanite Labs stack |
| **Best for** | builders using Kyanite Labs tooling |
| **Not** | unrelated to Kyanite Labs |
| **Source** | [GitHub](https://github.com/KyaniteLabs/Elixis) · [Forgejo](https://git.kyanitelabs.tech/KyaniteLabs/Elixis) (private, maintainers only) |
| **Keywords** | Elixis, Kyanite Labs tool |

## Who it's for

- Primary: builders using Kyanite Labs tooling
- Use when you need to use the Elixis product surface with clear install and intent
- Skip if you need unrelated to Kyanite Labs

## FAQ

### What is Elixis?

Elixis is a product/tooling surface in the Kyanite Labs stack. It helps builders using Kyanite Labs tooling use the Elixis product surface with clear install and intent.

### Who should use Elixis?

builders using Kyanite Labs tooling.

### How is Elixis different?

See README body for how Elixis differs from adjacent tools in the stack.

### Is Elixis production software?

Treat the README status and release tags as source of truth for maturity. Validate against your own requirements before production use.

## Status

- Maintained as of 2026 on the default branch
- Prefer release tags when pinning dependencies
- Report issues on [GitHub](https://github.com/KyaniteLabs/Elixis/issues)

## Agent surface

- Coding agents: read this README first, then repo docs/`AGENTS.md` if present
- Prefer machine-readable briefs (`llms.txt`) when the repo ships one
- MCP or skill entrypoints are documented in-repo when applicable

## Use from Hermes

The repo root is a portable Hermes plugin (Agent Plugins v1): `plugin.json` + `mcp.json` launch `python3 -m elixis.mcp_server` over stdio from the installed plugin directory. Nothing is pip-installed — the package is standard-library only and needs Python 3.12+ on `PATH`.

From a pinned commit (how the Hermes plugin catalog installs once an upstream entry is merged):

```bash
hermes plugins install https://github.com/KyaniteLabs/Elixis --ref <40-character-commit-sha> --enable
```

Straight from the catalog, once the `elixis` entry lands upstream:

```bash
hermes plugins install elixis --enable
```

The plugin registers one MCP server, `elixis`, exposing exactly nine tools: `create_soul`, `run_game`, `extract_entities`, `analyze_patterns`, `translate_text`, `research_name`, `name_from_identity`, `ingest_source`, `create_market_kit`. Portable packages install disabled; `--enable` (or `hermes plugins enable elixis`) turns the server on, and the tools become available after `mcp.reload` or the next session.

The MCP tools cover identity synthesis (`create_soul`, `run_game`), entity extraction and pattern analysis (`extract_entities`, `analyze_patterns`), translation (`translate_text`), naming (`research_name`, `name_from_identity`), and corpus/market-kit creation (`ingest_source`, `create_market_kit`). Naming research defaults to taxonomy variants on every surface — the CLI `name` command, the MCP `research_name` tool, and `POST /api/naming` — so set `source` to `general` for freeform variants. Code evidence follows the same shape across surfaces: a Market Kit includes it by default and a plain Source Corpus does not, whether you use the CLI `ingest` command, the MCP tools, or the HTTP API. See `elixis/mcp_server.py` for input schemas and `openapi.yaml` for the HTTP contract.

Version 1.1.0 describes the current Elixis surfaces. The existing `v1.0.0` tag points to the earlier code under the previous working name; it is not a pin for this release. Until a new release tag is published, pin installs to a reviewed commit SHA.

Degraded mode: with no reachable LLM (`LLM_BASE_URL`, default `http://localhost:11434`), seven of the nine tools still return success with keyword-only patterns and empty name variants. That is the documented fallback, not a product defect. Local state and logs are written under `.elixis/` inside the plugin directory.

## Contributing

Issues and PRs welcome on [GitHub](https://github.com/KyaniteLabs/Elixis). Keep public docs free of secrets and machine-local paths.

## License

Apache-2.0. See [LICENSE](LICENSE).

<!-- s-plus-geo:end -->
