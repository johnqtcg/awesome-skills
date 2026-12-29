---
name: readme-generator
description: Generate or refactor project README.md files using repository evidence (写 README、生成 README、重写/完善 README、项目说明文档). Use when the user asks to create/rewrite/standardize README, improve documentation structure, or produce maintainable README templates for different project types (service/library/CLI/monorepo).
allowed-tools: Read, Write, Edit, Grep, Glob, Bash(bash ${CLAUDE_SKILL_DIR}/scripts/discover_readme_needs.sh), Bash(python3 -I ${CLAUDE_SKILL_DIR}/scripts/lint_readme.py *), Bash(python3 ${CLAUDE_SKILL_DIR}/scripts/lint_readme.py *)
---

# README Generator

Generate high-quality README documents from codebase evidence, with clear structure,
runnable commands, and maintenance rules.

## Core Rules

- Base every statement on repository evidence (files, code, scripts, workflows, configs).
- Keep internal workflow reporting out of the README body. Evidence maps, scorecards, and
  verification state belong in the assistant response — see §Command Verifiability Gate.
- Exclude local/private tooling folders by default (for example `.codex/`) unless asked.
- Keep naming and paths consistent with the real repository layout.
- Treat top-level `README.md` as a user-facing homepage first, a maintainer reference second.

### Evidence Precedence (resolves "omit or mark?")

One rule, applied by section class — there is no third case:

| Section class | Evidence present | Evidence missing |
|---|---|---|
| **Required** for the project type (§Structure Policy) | Write it | Keep the heading, write `Not found in repo` |
| **Optional** (§Optional Sections) | Write it | Omit entirely and list it in `sections_omitted` |

### Facts vs Results (resolves "is this command fabricated?")

A manifest proves a **toolchain**; only an artifact proves a **result**.

- Evidence-backed: `go test ./...` when `go.mod` exists, `pytest` when `pyproject.toml`
  exists, `make <target>` when that exact target is in the Makefile.
- Not evidence-backed: coverage percentages, test counts, benchmark numbers, throughput,
  latency, or a response body — unless the repo commits the artifact they come from
  (a checked-in `benchstat` output, a golden fixture, a committed coverage report).
- **A config file proves a target, never a measurement.** `.codecov.yml` with `target: 80%`
  licenses "the coverage target is 80%", not "coverage is 80%" — the latter asserts a
  result the repo does not record. The linter enforces that split.
- If a repo has a manifest but no test files, still show the toolchain command and add
  `No test files found in repo` — the command is real, the coverage claim would not be.
- **A package name is not a registry entry.** `npm install -g x`, `pip install x` and
  `cargo install x` need the package on a registry: use them when discovery reports a
  `publish signal` or the repo links its registry page. Without one, write the from-source
  install (`npm install -g .`, `pip install .`, `cargo install --path .`) and ask in the
  response whether it is published. A package marked unpublishable — npm `"private": true`,
  Cargo `publish = false`, classifier `Private :: Do Not Upload` — never gets a by-name
  install (linter R014). Go fetches modules from the repository itself, so
  `go install …@latest` stands unless discovery reports `repo private true`.

## Pre-Generation Gates (Mandatory)

### 1) Audience and Language Gate

Decide target readers (contributors / operators / API consumers / end users) and output
language (Chinese / English / bilingual). If unspecified, follow the existing repo docs and
keep audience assumptions in working notes, not in the README. This gate also owns the
lightweight decision (§Project Type Routing).

### 2) Project Type Routing

Two independent questions, two sources:

| Question | Answered by |
|---|---|
| Which sections, in what order | `project_type effective` → the template |
| What the commands say | the **manifest in the repo** (`go.mod`, `package.json`, `Cargo.toml`, `pyproject.toml`) → `references/language-snippets.md` |

`project_type detected` classifies the repo as Service, Library, CLI, or Monorepo. It does
**not** choose the command snippets — a Go CLI and a Node CLI share a type and share no
commands. **`effective` is the single answer** that generation, the Output Contract, and
`scripts/lint_readme.py` read; `detected` keeps what the project structurally is.

`scripts/discover_readme_needs.sh` applies these rules: first match wins, `unknown` if none fits.
Change both together (guarded by `scripts/tests/test_discovery_script.py::TestRoutingSync`).

| Look at | Rule |
|---|---|
| Workspace | `go.work`, npm `workspaces`, `pnpm-workspace.yaml`, `lerna.json`, `nx.json`, Cargo `[workspace]`, at least one directory in `apps/`, two in `packages/`, two `cmd/*/go.mod`, or two `**/go.mod` outside tools and examples under a root without a manifest → monorepo. Several directories in `cmd/` of one module are not a workspace |
| Go | `main.go` → service if `internal/` exists, else cli; other Go files only → library |
| Node | `bin` → cli; `exports`, `module` or `types` → library; a `start` script or one of `express`, `fastify`, `koa`, `@nestjs/core`, `hono` in `dependencies` → service; `main` alone → library |
| Rust | binary → service with one of `axum`, `actix-web`, `rocket`, `warp`, `tonic` in `[dependencies]`, else cli; library crate only → library |
| Python | `manage.py`, `wsgi.py` or `asgi.py` → service; `[project.scripts]` or `[tool.poetry.scripts]` → cli; else library |

**Discovery never promotes to `lightweight` on its own.** It reports `lightweight_eligible`
plus a named `lightweight_blocked_by` list (5+ top-level dirs · monorepo · CI present ·
deployment surface · public distribution surface · unclassified). Promotion is *your* call at
the Audience Gate, because an internal-only audience is a judgement no probe can make. Absence
of CI is not evidence of absence of users, and a `library` is a public surface by definition.
When the Gate does establish an internal audience on an eligible repo, record it with
`lint_readme.py --type=lightweight` and report `lightweight` in the Output Contract.

### 3) Evidence Completeness Gate

Run discovery first, from the repository root, and read its verdict — do not re-derive these
by hand:

```bash
bash ${CLAUDE_SKILL_DIR}/scripts/discover_readme_needs.sh
```

Keep this spelling and run it as a call of its own. It is pre-approved as written; a quoted or
relative path, extra arguments, or a `cd …&&` / `; echo` around it is not, and is denied in a
non-interactive run.

Minimum evidence: at least one entrypoint (the script emits an inventory), a determined
project type, a located command source. `verdict status DEGRADED` names which is missing.
When degraded: output Project Overview plus `Not found in repo` sections only, set
`degraded: true` in the response, and list each missing item with a suggested resolution.

### 4) Badge Detection Gate (Mandatory)

Scan for badge evidence before drafting: CI workflow **files** (an empty
`.github/workflows/` is not evidence), coverage config, language version, license file. Add
a badge only when its evidence exists. Record the outcome in `badges_added`.

### 5) Command Verifiability Gate

**Hard rule, no exceptions.** Verification-state language — `Verified`, `Not verified`,
`not executed in this environment`, `PASS/FAIL`, scorecard output, `degraded: true` — never
appears inside `README.md`; it belongs in the assistant response. This holds even when the
user asks for a "verification table": produce it in the response and say why it is not in
the file, because the label goes stale the moment it is committed. Inside the README, write
evidence-backed install/run commands plus prerequisites.

**Running the repository's own commands is opt-in.** Discovery and the linter read files; they
execute nothing from the repo. A Makefile target, npm script or test suite *is* the repo's code,
so this skill pre-approves none of them. Run one only when the user asked you to verify the
commands, through the normal permission prompt, and never one that deploys, releases,
publishes, pushes, migrates, or deletes (`deploy`, `release`, `publish`, `push`, `migrate`,
`clean`, `reset`, `destroy` …), whatever its name suggests — read the recipe first. Without a
run every command is `Not verified` in your response, which is the normal case: the README
states what the repo defines, not what you executed.

## Badge Strategy

Detection order, which is also render order:
**CI status** → **Coverage** → **Language version** → **License** → **Release**.

Only emit badges whose URL is derivable from repo evidence — and the evidence has to be the
thing the badge service reads: a coverage badge needs a coverage service config (codecov /
coveralls), not a local `cover` target; a `github/v/release` badge needs GitHub Releases (a
release workflow), while a repo that only pushes tags gets `github/v/tag`. For a private repo, skip the
external URLs and add:
`Badge note: repository is private; external badge URLs may not render outside authorized viewers.`
→ URL templates and the community-file mapping: `references/badges-and-governance.md`.

## Community and Governance Files

Detect `LICENSE`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `SECURITY.md`, `CHANGELOG.md`;
link each present file from the matching section. **License is the one exception to
§Evidence Precedence** — an absent license is itself information, so the section never just
disappears: present → name it; absent → `License: Not found in repo — consider adding a
LICENSE file.` Only Lightweight mode on an internal repo omits it. Every other governance
file follows the normal optional rule. → `references/badges-and-governance.md`.

## Key Evidence Targets

Scan before drafting; absent targets are recorded per §Evidence Precedence, never guessed.

| Class | Files |
|---|---|
| Entrypoints | `main.go`, `cmd/*`, `package.json` `bin`/`main`, `src/main.rs`, `[project.scripts]`, executable scripts |
| Build/test hubs | `Makefile`, `go.mod`, `package.json`, `pyproject.toml`, `Cargo.toml` |
| CI, config, governance, docs | `.github/workflows/*` · `.env.example` or another env template, `config/*`, `compose.yaml` / `docker-compose.yml` · `LICENSE`, `CONTRIBUTING.md`, `SECURITY.md`, `CHANGELOG.md` · `README*.md`, `docs/*` |

## Command Priority

`Makefile` target → language-native manifest (`go.mod`, `package.json`, `pyproject.toml`,
`Cargo.toml`) → CI workflow command → direct tool invocation.

Every command must resolve against one of these — a `make` target absent from the Makefile
is a fabrication, and each half of `make test && make deploy` is checked separately, as is
anything behind `sudo`/`VAR=x`. On conflict, load `references/command-priority.md`.

## Structure Policy

Required sections are **per project type**, not one flat list. A Library README carrying a
Configuration section, or a CLI README carrying Deployment, is noise.

| Project type | Required sections |
|---|---|
| service | Quick Start, Prerequisites, Structure, Commands, Configuration, Testing, Maintenance |
| cli | Installation, Usage, Commands, Testing, Maintenance |
| library | Installation, Usage, API, Testing, Maintenance |
| monorepo | Repository Overview, Quick Start, Commands, Structure, Maintenance |
| lightweight | Quick Start, Commands, Structure, Testing, Maintenance |

Every type opens with an overview: name, one-sentence value proposition, then badges when
evidence exists. Missing a **primary** section (Quick Start / Installation / Usage /
Repository Overview, per type) is a Critical defect; missing any other required section is
Standard — `lint_readme.py` reports them as R009 and R012 respectively.

**Sections and commands are separate axes** (§Project Type Routing). This matrix is the
same table `lint_readme.py` enforces (`REQUIRED_SECTIONS`), kept in sync by
`test_forward_eval.py::RequiredSectionSyncTest`.

For public homepages, order the top of the file: value proposition → highlights →
prerequisites → install → quick start → end-to-end example → reference sections.

### Optional Sections (include only when evidence exists)

Architecture / data flow · Deployment / operations · API usage examples · Release and
versioning · Contributing · Security notes · Contact and support. Missing evidence means
omit — see §Evidence Precedence. License is deliberately not on this list
(§Community and Governance Files).

## Lightweight Template Mode

Triggers: fewer than 5 top-level functional directories · no CI · no deployment surface · no
public API/SDK surface · README targets internal contributors only. Discovery settles all but
the last (`lightweight_eligible`, §Project Type Routing); that one is yours to assert. Required
sections: Project overview, Quick start, Common commands, Project structure (short), Testing
and quality checks, Documentation maintenance note. Skip heavy optional ones unless asked.

## Chinese / Bilingual README Guidelines

Keep English for package names, commands, file paths, environment variables, and precise
technical identifiers; translate headings and prose. Never use double-language headings
(`## Quick Start / 快速开始`) — prefer `## 快速开始`, `## 项目结构`, `## 常用命令`. In
bilingual mode Chinese is the primary prose with English technical terms inline.
→ `references/bilingual-guidelines.md` for the full rules.

## README Navigation Rule

- Keep a compact ToC for long, reference-shaped READMEs; omit it when the file is scannable
  without scrolling. Never delete a useful existing ToC just to shorten.
- **Size**: 7–10 entries max for a simple CLI or library. Exclude architecture internals,
  contributor-only sections, and anything that is not a direct action step for the primary
  audience — they stay in the body.
- **Label consistency**: every ToC entry's text must match the `##` heading it links to.

## Monorepo Rules

Repository overview table instead of a deep tree dump · link to submodule READMEs rather
than duplicating internals · document shared root commands only · missing root `LICENSE` →
`Not found in repo`, never guessed inheritance. Load `references/monorepo-rules.md` first.

## End-to-End Example Rule

For CLI tools, converters, and generators, show one complete example: the input command,
then the resulting file name or response shape. **No-fabrication constraint**: with no
sample output, fixture, or documented response format in the repo, show the invocation and
describe the destination generically — never an invented JSON body, row count, or status
line: `schema-gen generate --output ./schemas ./internal/models  # → writes to ./schemas/`

## Anti-Examples (BAD / GOOD Markdown Pairs)

The most common failure is process-state labels in the README body — a `## Testing —
Status: Not verified` heading, or a `| Command | Verified |` table. The rule is absolute
(§Command Verifiability Gate); the worked BAD/GOOD pair, plus fabricated badges, guessed
config, unbacked metrics, monorepo tree dumps, double-language headings, and
output-without-input, are all in `references/anti-examples.md`. Load it before refactoring
an existing README.

## Generation Workflow

1. **Detect audience** — end users, contributors, operators, or mixed.
2. **Detect language** — English, Chinese, or bilingual.
3. **Run discovery** — `bash ${CLAUDE_SKILL_DIR}/scripts/discover_readme_needs.sh` from the repo root; read verdict and entrypoints.
4. **Collect evidence** — entrypoints, `Makefile`, manifests, workflows, config, existing docs.
5. **Route** — template from `project_type effective`, commands from the manifest.
6. **Choose command source** — apply Command Priority; resolve conflicts before drafting.
7. **Load references selectively** — template, snippets, golden example, checklist, rules.
8. **Draft sections** — from evidence, in homepage-first reader order.
9. **Calibrate** — ToC, badges, end-to-end example, optional sections.
10. **Polish** — remove process wording, duplicate headings, guessed config, filler.
11. **Self-check** — `python3 -I ${CLAUDE_SKILL_DIR}/scripts/lint_readme.py <repo-dir> <readme-path>`
    (add `--type=lightweight` when the Audience Gate chose it); before returning, fix every critical
    finding and look up each `# not checked` command. Same spelling rule as discovery. If the call is
    denied anyway, check the README by hand and say in the response that the linter did not run.
12. **Return the output contract** — evidence mapping, scorecard, degraded flag, omissions.

## Refactor Mode (Existing README)

Preserve valuable prose, fix contradictory commands, replace guessed content, re-evaluate
the project type, re-run the scorecard. Load `references/checklist.md` for the refactor
checklist and the update-trigger matrix that detects staleness after code changes (new
entrypoint, env var, Makefile target, CI workflow, `LICENSE`, Go version, and the rest).

## Output Style

Short, direct prose; fenced blocks for trees and commands; no internal rubric language.
Notes about *why* a section looks the way it does belong outside the document.

## Evidence Mapping Output (Required)

Output this in the assistant response, not inside the README. Every non-trivial section
maps to at least one evidence source, or to `Not found in repo`; one line per section.

| README Section | Evidence File(s) | Evidence Snippet/Reason |
|---|---|---|
| Quick Start | `Makefile`, `go.mod` | target/command exists |
| Configuration | `.env.example` | variables defined |

## Output Contract (Mandatory Fields)

| # | Field | Required | Description |
|---|-------|----------|-------------|
| 1 | `project_type` | Always | the `effective` type: service / library / cli / monorepo / lightweight |
| 2 | `language` | Always | en / zh / bilingual |
| 3 | `template_used` | Always | Template A–E name |
| 4 | `evidence_mapping` | Always | Section → evidence file table |
| 5 | `scorecard` | Always | 3-tier result, denominators = applicable items |
| 6 | `degraded` | When applicable | whether evidence was insufficient |
| 7 | `missing_evidence` | When degraded | missing items and suggested actions |
| 8 | `badges_added` | When applicable | badge types added, or "skipped (reason)" |
| 9 | `sections_omitted` | When applicable | optional sections skipped, with reason |

### Machine-Readable Summary (JSON)

```json
{
  "project_type": "service", "language": "zh", "template_used": "Template A: Service",
  "degraded": false,
  "scorecard": {"critical": "3/3", "standard": "5/5", "hygiene": "3/3"},
  "machine_result": "PASS", "final_result": "PENDING_HUMAN_REVIEW",
  "unchecked": ["C4", "S6", "H4"], "not_checked": [],
  "badges_added": ["CI", "Coverage", "Go Version", "License"],
  "sections_omitted": [], "missing_evidence": []
}
```

Denominators are *applicable* items. The last line of `scripts/lint_readme.py` gives `scorecard`,
`machine_result`, `final_result`, `unchecked` and `not_checked`; fill in the other fields yourself.

## README Quality Scorecard (3-Tier)

Critical Tier — any FAIL means the whole output FAILs:

| # | Check | PASS Rule |
|---|-------|-----------|
| C1 | Evidence-backed claims | Every non-trivial statement traces to a repo file |
| C2 | No fabricated content | Zero guessed commands, URLs, config values, paths, metrics |
| C3 | Primary onboarding path present and actionable | Reader gets running in ≤ 3 steps. Per type: **Quick Start** for Service / Monorepo / Lightweight, **Installation + Usage** for CLI / Library — the set `lint_readme.py` treats as primary (R009) |
| C4 | Correct project type routing | Template matches the discovery verdict — **needs a human** |

Standard Tier — **items that do not apply leave the denominator**:

| # | Check | Applies to | PASS Rule |
|---|-------|-----------|-----------|
| S1 | Command source attribution | all | Every command resolves to a Makefile / script / manifest |
| S2 | Structure section with purpose | Service, Monorepo, Lightweight | Key directories listed with one-line descriptions |
| S3 | Config/env section present | Service, or any type with an env template (`.env.example`, `.env.template`, …) or `config/` | Required variables documented, source cited |
| S4 | Testing commands included | all | A test command; **plus** a lint command only when the repo has a linter |
| S5 | Badges evidence-based | all | Only real URLs; private-repo fallback applied if needed |
| S6 | Audience and language explicit | all — **needs a human** | Stated in working notes, or in README when it helps |

Scoring is `passed / applicable`; the bar is two thirds of applicable, rounded up, so the
tier still means something when items drop out. S4 judges what a target *runs*, not what it
is named: `make check-types` running `tsc --noEmit` is not a test command.

Hygiene Tier — same `passed / applicable` rule; H4 needs a human and is excluded:

| # | Check | PASS Rule |
|---|-------|-----------|
| H1 | Maintenance trigger note | "Update this README when…" section present |
| H2 | No internal process labels | No verification state or scorecard language in the body |
| H3 | Navigation and ToC quality | Sized to complexity; every label matches its heading |
| H4 | Optional sections gated | Architecture / Deployment / API only when evidence exists — **needs a human** |

Output: `Critical: X/N | Standard: X/N applicable | Hygiene: X/N applicable → machine …;
final …`. Name the N/A items and those needing a human, so a shrinking denominator stays
visible. **`machine_result` and `final_result` are separate**: C4 (routing), S6 (audience)
and H4 (optional-section gating) are the three a script cannot settle, and C4 is *Critical*;
a `# not checked` command adds C2 and S1. So a clean machine run is `machine_result: PASS` +
`final_result: PENDING_HUMAN_REVIEW`, becoming a real PASS only once you have judged every
unchecked item. A machine FAIL stays FAIL — "pending" never softens a failure.

`scripts/lint_readme.py` computes the whole card and checks the **high-frequency**
violations: undefined `make`/npm targets (including behind `sudo`/`VAR=x` prefixes, options such
as `-C web` or `--prefix web`, and on each half of a `&&` chain), env vars absent from the env
template, non-existent paths, placeholder residue, metrics with no committed artifact, unevidenced
badges, missing required sections, ToC/heading mismatches, process labels. A command the files
cannot settle (its makefile includes a file the repo lacks) is printed as `# not checked: …`.

It is a floor, not the tier. A linter-clean README can still fail C1/C2 — a plausible but
wrong claim, a command that exists yet does the wrong thing, a structure description that is
stale rather than invented. Read it as "no *detectable* fabrication", then judge the
UNCHECKED items yourself.

## Load References Selectively

| Load… | When |
|---|---|
| `references/templates.md` | generating from scratch or switching template (Template A–E, prerequisites format) |
| `references/language-snippets.md` | filling a template's command blocks (Go / Node / Python / Rust) |
| `references/golden-<type>.md` | calibrating output quality; index at `references/golden-examples.md` |
| `references/command-priority.md` | command conflicts across Makefile / package.json / CI |
| `references/checklist.md` | final review of a refactor |
| `references/anti-examples.md` | refactoring a README with suspected anti-patterns |
| `references/bilingual-guidelines.md` | Chinese or bilingual output |
| `references/monorepo-rules.md` | monorepo detected |
| `references/badges-and-governance.md` | badge URLs and governance-file mapping |

Run `scripts/discover_readme_needs.sh` first (workflow step 3) to collect repo facts
deterministically, and `scripts/lint_readme.py` last (step 11) to check the draft against
those same facts. Skill maintainers: `bash scripts/run_regression.sh` from the skill directory.
