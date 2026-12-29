# awesome-skills: Production-Ready Claude Code Skills

> Production-ready **Claude Code Skills** with design rationale, quantitative evaluation, golden test fixtures, and end-to-end engineering workflow integration.

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Stars](https://img.shields.io/github/stars/johnqtcg/awesome-skills?style=social)](https://github.com/johnqtcg/awesome-skills)
[![中文](https://img.shields.io/badge/文档-中文版-blue)](README.zh-CN.md)

A curated system for **AI skill engineering** — not just a prompt collection. Built for Claude Code and applicable to any AI coding assistant, this project covers the full loop from reusable skill methodology to skill-specific design rationale to quantitative evaluation and real software engineering workflow integration.

- **53** installable Claude Code skills spanning Go, testing, security, CI/CD, database, cache, infrastructure, research, docs, planning, and multi-agent review/analysis
- **16** of those are multi-agent components: a 9-part Go review system (`go-review-lead` + 8 vertical reviewers) and a 7-part US-equity analysis system (`stock-analysis-lead` + 6 vertical reviewers)
- **24** skills ship paired design rationale (EN + ZH) → **48** rationale docs; **14** have complete five-layer coverage (rationale + skill + evaluation + real output example)
- **64** paired evaluation reports (EN + ZH) with quantitative metrics
- **519** golden test fixtures + **195** Python test files for deterministic regression
- Testing skills: `unit-test` · `tdd-workflow` · `api-integration-test` · `e2e-test` · `fuzzing-test`
- Delivery pipeline: `go-makefile-writer` → `git-commit` → `create-pr` → `go-ci-workflow` → `go-code-reviewer` → `security-review`

<a id="en-quickstart"></a>
## Quick Start

### Option 1 — Install with the skills CLI (recommended)

Works with Claude Code, Cursor, GitHub Copilot, and 15+ other agents:

```bash
# Install a single skill globally
npx skills add johnqtcg/awesome-skills --skill <skill-name> -g

# Install a curated set
npx skills add johnqtcg/awesome-skills --skill go-review-lead systematic-debugging unit-test -g

# Install all 53 skills at once
npx skills add johnqtcg/awesome-skills --all -g
```

Browse and search skills interactively:

```bash
npx skills find
```

Install scope note:

- The repository exposes **53** installable skills in total.
- **24** ship paired design rationale + evaluation reports; **14** of those also include real output examples (complete five-layer coverage: rationale + skill + evaluation + output example).
- **16** are multi-agent orchestration components — a 9-part Go review system (`go-review-lead` + 8 vertical reviewers) and a 7-part US-equity analysis system (`stock-analysis-lead` + 6 vertical reviewers). They are installable and regression-tested.

### Option 2 — Install manually

1. Browse the [skill list below](#en-skills) and find one relevant to your workflow
2. Copy the `skills/<name>` directory into your project:
   - Project-level: `.claude/skills/<name>`
   - User-level (all projects): `~/.claude/skills/<name>`
3. In Claude Code, the skill activates automatically when the task matches

To understand the skill design methodology:

- English: [bestpractice/README.md](bestpractice/README.md)
- Chinese: [bestpractice/README.zh-CN.md](bestpractice/README.zh-CN.md)

To understand why a specific skill is designed the way it is:

- English: [rationale/index.md](rationale/index.md)
- Chinese: [rationale/index.zh-CN.md](rationale/index.zh-CN.md)

<a id="en-overview"></a>
## Overview

Main documentation entry points:

- methodology: [bestpractice/README.md](bestpractice/README.md)
- skill-specific design explanation: [rationale/index.md](rationale/index.md)

The core goal of this project is not to show how to write prompts. It is to answer four harder questions:

1. How should a high-quality skill be designed?
2. How do those design principles show up in the structure, gates, and tradeoffs of a specific skill?
3. How do you prove that it actually works?
4. How do you integrate it into daily engineering workflows instead of leaving it as a demo?

<a id="en-highlights"></a>
## Highlights

### 1. Five-layer traceable architecture

The project is organized as a rare end-to-end chain:

`bestpractice/` → `rationale/` → `skills/` → `evaluate/` → `outputexample/`

Those five layers are not just grouped content. They form a traceable knowledge loop:

- methodology explains how a skill should be designed
- rationale explains how those principles are carried through in a specific skill
- skill examples show the actual executable artifact
- review reports test whether the skill is actually good
- output examples prove what it can produce in real tasks

That structure makes the project substantially stronger than a typical prompt or skill example project, because readers can move from general principles to design logic to execution artifact to measured outcomes.

### 2. rationale - clarifies each skill's design

Each skill has design docs in English and Chinese, such as [rationale/google-search/design.md](rationale/google-search/design.md) and [rationale/google-search/design.zh-CN.md](rationale/google-search/design.zh-CN.md). They explain:

- what problem the skill is meant to solve
- why its workflow, gates, structure, and output format are designed that way
- why common alternatives fall short
- what makes the final design worth paying attention to

That turns the project into more than a set of copyable examples. It also becomes a body of design logic that readers can study, question, and reuse.

### 3. General methodology drives skill design

The highest-leverage assets here are [bestpractice/](bestpractice/README.md) and [rationale/](rationale/index.md), not the raw number of skills under [skills/](skills/index.md). The methodology is deliberately language-agnostic and platform-agnostic: mandatory gates, anti-examples, honest degradation, progressive disclosure, output contracts, and quantitative evaluation can be reused far beyond this project.

In other words, the project is teaching people how to build professional skills, not just handing out a bag of ready-made prompts.

### 4. A quantitative evaluation framework

[bestpractice/Evaluation.md](bestpractice/Evaluation.md) turns “is this skill good?” into a quantitative question across three dimensions:

- trigger accuracy
- real-task performance
- token cost-effectiveness

The value of that framework is visible in the paired review reports under [evaluate/](evaluate/index.md). Concrete examples include:

- `go-code-reviewer`: +36 percentage points in subtle-scenario signal-to-noise, with 347x developer-time ROI
- `unit-test`: +38.2 percentage points in assertion pass rate
- `google-search`: +74.1 percentage points in assertion pass rate, scored against the skill's own output contract; a 2026-12-23 re-run with one model for both arms (72 calls) found 1 win, 0 losses and 37 ties, at about 2.8× the cost per call

That is much stronger than saying “these skills seem useful,” because it gives readers traceable numbers, evaluation process, and iteration evidence.

### 5. A regression system built for engineering maintenance

This project does not rely on “use one LLM to judge another LLM” as its primary guardrail. Instead, it uses deterministic regression assets:

- `519` golden JSON fixtures
- `195` Python test files
- contract tests for required gates, outputs, and structure
- golden-scenario tests for real task coverage

Those checks run quickly, are versionable, and are easy to diff and rerun. That design choice reflects strong engineering judgment: critical quality constraints should live in deterministic scripts wherever possible, not only in natural-language instructions.

### 6. Skills are designed to compose into real workflows

The backend-oriented skills do not just work in isolation. They line up into an engineering pipeline:

`go-makefile-writer` → `git-commit` → `create-pr` → `go-ci-workflow` → `go-code-reviewer` → `security-review`

The project also includes review reports, workflow examples, and output artifacts that show this is not a paper design. It is a workflow system that can be reused and validated in real engineering practice.

### 7. A view of knowledge: tacit -> explicit -> executable

Underneath the concrete files is a stronger idea: useful engineering knowledge should move through three layers:

- tacit experience in an expert's head
- explicit rules in documentation
- executable constraints in a skill, script, or test

That progression is one of the most important ideas in the project. It reframes skills as a way to turn unstable personal intuition into shared, inspectable, and enforceable capability.

<a id="en-project-structure"></a>
## Project Structure

```text
.
├── bestpractice/        # Skill best-practice docs, in Chinese and English
├── rationale/           # Skill-specific design rationale, in Chinese and English
├── skills/              # High-quality skill examples written with those best practices
├── evaluate/            # Skill review reports, in Chinese and English
├── outputexample/       # Real output examples
├── README.md            # README document
├── README.zh-CN.md
└── LICENSE
```

The five core directories serve these roles:

| Path | Purpose |
| --- | --- |
| [bestpractice/](bestpractice/README.md) | Explains how to write high-quality skills, how to evaluate them, and how to integrate them into workflows |
| [rationale/](rationale/index.md) | Explains each skill's design process, design logic, tradeoffs, and the specific problems the final design is solving |
| [skills/](skills/index.md) | High-quality skill examples shaped by the methodology |
| [evaluate/](evaluate/index.md) | Formal review reports for skills, including strengths, weaknesses, and improvement points |
| [outputexample/](outputexample/index.md) | Real outputs from skills, such as PDFs, test code, Makefiles, CI configs, and screenshots |

<a id="en-reading-path"></a>
## Recommended Reading Path

If this is your first time in the project, this order works best:

1. Start with [bestpractice/README.md](bestpractice/README.md) to build the overall picture
2. Read the design rationale for a specific skill, for example [rationale/google-search/design.md](rationale/google-search/design.md)
3. Open the skill itself, for example [skills/google-search/SKILL.md](skills/google-search/SKILL.md)
4. Read its review report, for example [evaluate/google-search-skill-eval-report.md](evaluate/google-search-skill-eval-report.md)
5. Then look at its real output, for example [outputexample/google-search/ai-bubble-or-platform-shift-march-2026.pdf](outputexample/google-search/ai-bubble-or-platform-shift-march-2026.pdf)

If you prefer Chinese, start from [bestpractice/README.zh-CN.md](bestpractice/README.zh-CN.md).

<a id="en-bestpractice"></a>
## Documentation System

[bestpractice/](bestpractice/README.md) is the methodology entry point for the whole project:

- [Fundamentals.md](bestpractice/Fundamentals.md)
- [Advanced.md](bestpractice/Advanced.md)
- [Evaluation.md](bestpractice/Evaluation.md)
- [Iteration.md](bestpractice/Iteration.md)
- [Integration.md](bestpractice/Integration.md)
- [Architecture.md](bestpractice/Architecture.md)

These documents mainly answer:

- why skills matter as a key abstraction for AI coding assistants
- what design patterns high-quality skills should follow
- how to evaluate the real value of a skill quantitatively
- how to improve a skill systematically when misses or quality issues show up
- how to integrate skills into engineering workflows instead of leaving them inside a single chat
- how to scale heavy skills with Multi-Agent architecture when attention starts to dilute

<a id="en-rationale"></a>
## Skill Design Docs

[rationale/](rationale/index.md) is where the project explains the design of each skill. It ties the general principles in [bestpractice/](bestpractice/README.md) to the concrete implementations under [skills/](skills/index.md).

Each design doc focuses on one skill and explains:

- the concrete problem the skill is trying to solve
- why its gates, structure, references, and output format are designed the way they are
- why common alternatives tend not to work as well
- what the main strengths of the design are

Representative examples:

- [rationale/google-search/design.md](rationale/google-search/design.md)
- [rationale/update-doc/design.md](rationale/update-doc/design.md)
- [rationale/go-code-reviewer/design.md](rationale/go-code-reviewer/design.md)

<a id="en-skills"></a>
## Skill Examples

All high-quality skills in this project live under [skills/](skills/index.md), with each skill centered on its own `SKILL.md`. For the design explanation behind any specific skill, read the paired rationale doc under `rationale/<name>/`. The skills are not isolated capabilities. They can be grouped by use case, and the backend-oriented skills can work together as a full quality pipeline.

### Backend Development: a complete quality pipeline

The value of the backend-related skills is not just that each skill is useful on its own. They can connect end-to-end and form an engineering workflow from coding to merge:

```text
Coding
  ↓
Write / fix tests
  (unit-test · tdd-workflow · api-integration-test · e2e-test · fuzzing-test)
  ↓
make fmt / make lint (local quality checks generated by go-makefile-writer)
  ↓
git commit (git-commit skill: secret scan + quality gates + standardized message)
  ↓
git push
  ↓
create PR (create-pr skill: multiple gates + structured PR body)
  ↓
CI triggered
  ├── make ci (format + vet + lint + tests + coverage)
  ├── make docker-build (container image validation)
  ├── Claude Code Review (go-code-reviewer skill: automated code review)
  └── govulncheck / security checks (security-review skill focuses on risk models)
  ↓
Human review + merge
```

The key skills in that pipeline are:

| Skill Name | Stage | Purpose | Main strengths / advantages |
| --- | --- | --- | --- |
| `go-makefile-writer` | Local engineering entrypoint | Design or refactor a root Makefile for Go projects | Standardizes `fmt/test/lint/build/run` entrypoints and keeps local commands aligned with CI gates |
| `git-commit` | Pre-commit gate | Safely create Git commits | Checks the current Git state, potential secrets, and conflicts before commit, then generates a standardized commit message |
| `create-pr` | Post-push, pre-review | Create a high-quality PR to GitHub main | Emphasizes preflight checks, quality gates, and structured PR content to reduce reviewer overhead |
| `go-ci-workflow` | CI orchestration | Create or refactor GitHub Actions CI for Go repos | Emphasizes Make-driven CI, local/CI consistency, caching, job design, and layered gates |
| `go-code-reviewer` | Automated review | Review Go code with a defect-first mindset | Focuses on real bugs, regressions, and risk instead of reducing review to style comments |
| `security-review` | Security review | Perform exploitability-first security review on code changes | Prioritizes exploitable risk across auth, input, dependencies, concurrency, and container issues |
| `api-design` | API contract design | Design or review REST API contracts: resource modeling, status codes, error models, pagination, idempotency, IDOR prevention, backward compatibility | Gate-driven: flags breaking changes before they ship, enforces machine-parseable error envelopes and IDOR-safe 404 patterns |
| `kafka-event-driven-design` | Kafka event architecture | Design and review Kafka-based event systems: topic design, partition strategy, consumer groups, schema compatibility, DLQ, outbox pattern | Covers acks=all, idempotent consumers, schema evolution, and failure mode defenses across producer and consumer sides |

### Testing and Validation

These skills move code from “written” to “verified.” Together they cover unit tests, TDD, integration tests, E2E tests, fuzzing, complex debugging, and a final verdict on whether a Go change is verified.

| Skill Name                        | Purpose | Main strengths / advantages |
|-----------------------------------| --- | --- |
| `unit-test`                       | Add or fix unit tests for Go code | Emphasizes table-driven tests, subtests, and bug hunting, especially boundaries, mapping loss, and concurrency issues |
| `tdd-workflow`                    | Apply practical TDD in Go services | Emphasizes `Red -> Green -> Refactor` evidence and risk-path coverage |
| `api-integration-test`            | Build, maintain, and run Go integration tests for internal APIs and service-to-service calls | Emphasizes real runtime config, explicit gates, timeout/retry safety, and failure diagnosis |
| `thirdparty-api-integration-test` | Build and run real integration tests for third-party APIs | Uses explicit run gates, timeout controls, and safe execution constraints for external contract validation |
| `e2e-test`                        | Design, maintain, and run E2E tests for key user journeys | Balances exploration, regression coverage, CI integration, and artifact retention with a focus on reliability |
| `fuzzing-test`                    | Generate Go fuzz tests | Runs an applicability gate first and refuses unsuitable targets, avoiding low-value fuzz cases |
| `go-benchmark`                    | Write, review, and analyze Go performance benchmarks and pprof profiles | Hard Rules prevent silent benchmark corruption (compiler dead-code elimination, timer misplacement); Evidence Gate blocks fabricating ns/op numbers without runtime data |
| `systematic-debugging`            | Investigate bugs, failures, and unexpected behavior systematically | Requires root-cause analysis before fixes, avoiding guess-driven debugging |
| `load-test`                       | Write k6/vegeta/wrk load test scripts, define SLOs, model spike/soak/stress scenarios, and interpret results | Enforces scenario-driven design (not just raw QPS), statistical correctness (p95/p99 not averages), and bottleneck attribution |
| `go-dependency-audit`             | Audit Go module dependencies for CVEs, license compliance, and supply-chain risks | Runs govulncheck for reachability-based CVE detection, checks license compatibility, and flags go.sum integrity issues |
| `go-verify-lead`                  | Decide whether a Go change is verified before it is called done, committed or opened as a PR | Routes the diff to the test skills it needs; a script computes the verdict from the recorded output of each check, so the agent never writes "passed" itself; new tests must catch a defect injected with `go test -overlay`; reviews run but stay advisory |

For a full example, see: https://github.com/johnqtcg/issue2md (`.github/workflows/ci.yml`)

### Database, Cache & Infrastructure

These skills cover production-safe schema migrations across multiple databases, OceanBase table design, caching strategy design, monitoring and alerting setup, and investigating incidents from logs.

| Skill Name | Purpose | Main strengths / advantages |
|---|---|---|
| `pg-migration` | Review or generate PostgreSQL schema migrations | Enforces lock-level analysis (AccessExclusiveLock vs CONCURRENTLY), NOT VALID two-step constraint pattern, expand-contract for large-table rewrites (pg_repack cannot change a schema), and transactional DDL rollback planning |
| `mysql-migration` | Review or generate MySQL schema migrations | Covers ALGORITHM={INSTANT,INPLACE,COPY} selection, gh-ost integration for large tables, online DDL version gating (5.7 vs 8.0+), and utf8mb4 boundary traps |
| `mongo-migration` | Review or generate MongoDB schema migrations | Enforces `_id`-range batched updates, write concern, validator `moderate→strict` progression, and the new-field pattern for type migrations |
| `oracle-migration` | Review or generate Oracle DDL migrations | Covers DDL_LOCK_TIMEOUT, NOVALIDATE constraint pattern, DBMS_REDEFINITION for online table rewrites, and partition DDL safety |
| `oceanbase-table-design` | Design or review OceanBase tables and schemas for a described workload | Asks for the version, edition and MySQL/Oracle compatibility mode before writing any DDL; works through partition key, primary key, co-location, indexes, hotspots and storage format, and keeps hard constraints apart from thresholds still to be verified |
| `redis-cache-strategy` | Design or review Redis caching layers | Addresses stampede (singleflight), penetration (null-value caching), avalanche (TTL jitter), hot key mitigation (L1 + sharding), and write-behind guardrails for financial data |
| `monitoring-alerting` | Design Prometheus alerting rules, Grafana dashboards, and SLI/SLO definitions | Enforces alert actionability, SLO error budget burn-rate alerting, inhibition rules, and cardinality discipline |
| `log-analyzer` | Investigate incidents from logs: error spikes, timelines, request/trace ID correlation | Handles plain-text, JSON (slog/zap), syslog, journald, container and Kubernetes logs; redacts tokens, credentials and personal data before quoting any line, does not take the first error as the root cause, and hands off to `incident-postmortem` for the write-up |

### Search, Research, and Reports

These skills are suited for information gathering, fact-checking, comparison, and formal research output.

| Skill Name | Purpose | Main strengths / advantages |
| --- | --- | --- |
| `google-search` | Use Google-style search for information gathering, fact verification, and source checking | Emphasizes query classification, evidence chains, cross-checking, and reusable search strings |
| `deep-research` | Produce source-backed deep research and analysis | Enforces content extraction, cross-verification, and anti-hallucination checks for research and comparison work. **Invoke it explicitly** (`/deep-research <question>`): it auto-triggers on only about half of the requests it is built for |

### Technical Docs and Writing

These skills focus on turning engineering knowledge into maintainable documents that teams can reuse directly.

| Skill Name | Purpose | Main strengths / advantages |
| --- | --- | --- |
| `writing-plans` | Create evidence-backed implementation plans for multi-step work | Adds mode-aware planning, verified path labels, dependency graphs, and a mandatory post-writing review loop so plans are executable instead of aspirational |
| `update-doc` | Keep project documentation aligned with the latest code | Focuses on scoped doc patches, docs-drift checks, project-type routing, and evidence-backed synchronization of README and related docs |
| `readme-generator` | Generate or refactor project `README.md` files using project evidence | Emphasizes project-shape detection, evidence-based structure, maintainable README patterns, and adaptation across service, library, CLI, and monorepo projects |
| `tech-doc-writer` | Write, review, and improve technical documents such as runbooks, troubleshooting guides, API docs, and RFC/ADR-style design docs | Uses type classification, audience analysis, quality gates, and anti-staleness rules to produce clearer, more maintainable technical documentation |
| `incident-postmortem` | Write blameless postmortems and review existing ones | Four mandatory gates enforce blameless reframing, sourced timelines, systemic 5-Why root cause analysis, and tracked action items — the Gate 2 blame-rewrite table makes every reframing decision auditable |

### Tool Execution and Task Automation

These skills focus more on getting a task executed than on code quality itself.

| Skill Name | Purpose | Main strengths / advantages |
| --- | --- | --- |
| `yt-dlp-downloader` | Generate and run `yt-dlp` download commands | Probes formats before downloading and supports single videos, playlists, audio extraction, subtitles, and authenticated content |
| `local-transcript` | Transcribe local audio or video files into `txt` / `pdf` / `docx` outputs | Uses an accelerated local ASR pipeline plus post-processing and optional proofreading to produce cleaner Chinese transcripts with paragraphing, punctuation normalization, and multi-format export |

### Structured Thinking

This skill turns scattered facts and intuition into a structure an audience can absorb quickly.

| Skill Name | Purpose | Main strengths / advantages |
| --- | --- | --- |
| `constructive-thinking` | Compress chaotic information into a leader-ready structure before output | Forces a `Frame → Crux → Nodes → Tilt + Reasoning` shape so a briefing, technical proposal, or one-pager fits in 3–5 minutes of reading instead of a flat fact dump |

### Go Code Review (multi-agent system)

`go-review-lead` triages a Go change, dispatches vertical review skills as parallel agents, and merges their findings into one report; the lead never reviews code itself. It splits the work of the single-agent `go-code-reviewer` across eight focused reviewers. Use `go-review-lead` for a full PR review, and `go-code-reviewer` for a quick review, in CI, or where the reviewer agents are not installed. Review depth follows the change: Lite (at most 3 changed files and no high-risk signal) runs only the quality and logic reviewers; Standard picks the others through a four-phase triage (imports, changed lines, file paths, change scope) backed by a grep check for missed dispatches; Strict (security or auth code, concurrency, API contract, schema or exported-signature changes, more than 15 Go files, or on request) runs the full triage without narrowing any reviewer's scope. The same issue reported by several reviewers is merged at its highest severity.

| Skill Name | Role | What it reviews |
| --- | --- | --- |
| `go-review-lead` | Orchestrator | Selects the depth, triages the diff, dispatches reviewers in parallel, deduplicates and ranks findings |
| `go-quality-review` | Always dispatched | Function length, nesting, naming, mutable globals, interface design and modern Go idioms; runs golangci-lint |
| `go-logic-review` | Always dispatched | Boundary conditions, off-by-one errors, state transitions, data flow and return-value contracts |
| `go-security-review` | On trigger | OWASP Top 10, injection, auth/authz, crypto, secrets, SSRF and input validation |
| `go-concurrency-review` | On trigger | Races, deadlocks, goroutine leaks, mutex misuse and context propagation |
| `go-error-review` | On trigger | Ignored or unwrapped errors, panic misuse, nil safety, SQL/HTTP resource lifecycle and transactions |
| `go-performance-review` | On trigger | Pre-allocation, string building, N+1 queries, connection pools, `sync.Pool`, lock scope and HTTP transport |
| `go-test-review` | On trigger | Table-driven tests, `t.Helper`, assertion completeness, boundary cases, benchmarks and fuzz tests |
| `go-observability-review` | On trigger | Structured logging, trace context propagation, Prometheus cardinality, span lifecycle and sensitive log fields |

### US Equity Analysis (multi-agent system)

A `stock-analysis-lead` orchestrator drives a seven-layer fundamental "X-ray" of a single US-listed stock by dispatching vertical equity-research skills as parallel agents over a versioned JSON findings contract, then synthesizing a buy/hold/sell verdict. The fan-out is tiered: four core reviewers always run, two more on explicit triggers, and a second wave only on a named cross-worker contradiction. The skills compose as a system, mirroring the `go-review-lead` multi-agent pattern. Scope is single-stock US-equity fundamental analysis only — not trading signals, technical analysis, options, crypto, ETFs, or non-US listings.

| Skill Name | Role | Purpose | Main strengths / advantages |
| --- | --- | --- | --- |
| `stock-analysis-lead` | Orchestrator | Classify sector archetype, fetch SEC filings, dispatch the tiered vertical fan-out, validate every reply against the findings contract, then synthesize a verdict | Produces a buy/hold/sell call with Bull/Base/Bear target ranges using sector-aware thresholds; logs each verdict to JSON-Lines so later runs reckon with the prior view |
| `stock-business-review` | Business model | Review business model and revenue structure | Covers product/service mix, customer concentration, geographic exposure, revenue-growth decomposition, and fact-vs-narrative information-tier discipline |
| `stock-earnings-quality-review` | L1–L3 | Review earnings quality, cash-flow integrity, and operating leverage | Tracks OCF-vs-net-income drift, FCF trajectory, capex character, revenue-quality signals, and SaaS metrics (NRR/GRR/CAC payback/Magic Number) |
| `stock-balance-sheet-review` | L4 | Review balance sheet health and downturn resilience | Net-debt/EBITDA leverage, current ratio, cash runway, goodwill concentration, DSO/inventory trends, off-balance-sheet items, pension underfunding |
| `stock-management-review` | L5 | Review management quality and capital-allocation track record | 5-year capital-allocation history, buyback timing, M&A ROI, guidance-vs-actuals scorecard, comp alignment, and insider activity |
| `stock-industry-review` | L6 | Review industry position and competitive moat | Porter Five Forces scan, market-share trend, TAM trajectory, moat classification (7 named types), and pricing-power evidence |
| `stock-peer-comparison-review` | Cross-check | Independently benchmark the target against 2–4 closest peers | Fixed 12-item ratio panel (growth, profitability, capital intensity, leverage, capital returns, valuation) that cross-validates moat and market-share claims |

<a id="en-evaluate-and-output"></a>
## Review Reports and Output Examples

What makes this project different from a typical “skills example project” is that it does not just show the skills. It also shows:

1. why a skill was designed that way
2. why a given skill is good
3. what it actually produced in real tasks

You can read them side by side:

- design rationale: [rationale/](rationale/index.md)
- review reports: [evaluate/](evaluate/index.md)
- output examples: [outputexample/](outputexample/index.md)

Typical examples:

- `google-search`
  - rationale: [rationale/google-search/design.md](rationale/google-search/design.md)
  - review: [evaluate/google-search-skill-eval-report.md](evaluate/google-search-skill-eval-report.md)
  - output: [outputexample/google-search/ai-bubble-or-platform-shift-march-2026.pdf](outputexample/google-search/ai-bubble-or-platform-shift-march-2026.pdf)
- `unit-test`
  - rationale: [rationale/unit-test/design.md](rationale/unit-test/design.md)
  - review: [evaluate/unit-test-skill-eval-report.md](evaluate/unit-test-skill-eval-report.md)
  - output: [outputexample/unit-test/](outputexample/unit-test/index.md)
- `yt-dlp-downloader`
  - rationale: [rationale/yt-dlp-downloader/design.md](rationale/yt-dlp-downloader/design.md)
  - output screenshots: [outputexample/yt-dlp-downloader/](outputexample/yt-dlp-downloader/index.md)

<a id="en-governance"></a>
## Governance

If you want to contribute or need project governance details, start here:

- Contribution guide: [CONTRIBUTING.md](CONTRIBUTING.md)
- Security policy: [SECURITY.md](SECURITY.md)
- Code of conduct: [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)

<a id="en-audience"></a>
## Who This Is For

- people who want to systematically learn how to write high-quality skills
- people who want to turn Claude Code / Agent capabilities into reusable assets
- people who want to study the full loop of methodology + rationale + skill + review + output example
- people who want to integrate AI capability into real engineering workflows rather than stop at prompt demos

<a id="en-license"></a>
## License

This project is licensed under MIT. See [LICENSE](LICENSE).
