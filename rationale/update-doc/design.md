---
title: update-doc skill design rationale
owner: awesome-skills maintainers
status: active
last_updated: 2026-12-29
applicable_versions: current repository version
---

# update-doc Skill Design Rationale

`update-doc` is a drift-prevention framework for synchronizing repository documentation. Its core idea is: **the hard part of documentation updates is updating only the documentation that is actually impacted by code changes, keeping every change traceable to repository evidence, avoiding over-scoped rewrites, making it clear which information was confirmed and which was simply not found in the repo, and reducing the chance that the docs drift behind the code again after the current patch.** That is why the skill turns Scope Discovery, the Audience and Language Gate, Project Type Routing, Command Source Resolution, the Command Verifiability Gate, Output Mode Routing, the Codemap Output Contract, CI Drift Guardrails, and the Quality Scorecard into one fixed workflow.

## 1. Definition

`update-doc` is used for:

- synchronizing README files, `docs/`, codemaps, and related repository docs after code changes,
- checking a repository for docs drift when no particular change is named,
- producing evidence-backed documentation patches instead of generic rewrites,
- selecting different documentation structures based on repository type,
- controlling update/reporting weight through lightweight and full output modes,
- and adding maintenance and CI guardrails so documentation does not drift again immediately afterward.

It runs only when the user calls it with `/update-doc`. The frontmatter sets `disable-model-invocation: true`, which this repository's skill guidelines require for skills that modify files.

Its output is not just the edited documents. It also includes:

- changed files,
- evidence map,
- command verification,
- scorecard (in full mode),
- open gaps (required in full mode; optional in lightweight mode when a real gap is exposed).

From a design perspective, it is closer to a documentation-synchronization governance framework than to a generic prompt for polishing docs.

## 2. Background and Problems

The skill is not solving "models cannot write documentation." It is solving the fact that post-code-change documentation work naturally drifts into several risky failure modes:

- docs are changed, but changed too broadly,
- docs look complete, but many claims are not actually backed by repo evidence,
- docs are synchronized once, but nothing reduces the chance of future drift.

Without an explicit process, the most common failures cluster into ten categories:

| Problem | Typical consequence |
|---------|---------------------|
| Project type is not identified first | a CLI README is written like a backend service guide, or a monorepo README becomes a directory-tree dump |
| Only part of the change is seen | staged, new, or already committed files are missed, so a new module is documented nowhere |
| Diff scope is not constrained | a small fix turns into a full README rewrite that damages structure and navigation |
| Lightweight and full updates are not distinguished | small patches become heavy rewrites while large changes receive incomplete reporting |
| Claims are not traceable | PR reviewers cannot tell whether the doc change actually came from code evidence |
| `Not found in repo` discipline is missing | information gaps are silently filled by model intuition |
| Commands are written from convention | the doc prints a command that the project does not define or does not use |
| Command verification is unclear | users cannot tell which commands were run versus inferred from source |
| Codemaps have no stable contract | architecture docs for complex repos become inconsistent and hard to maintain |
| CI drift is ignored | docs become outdated again soon after the current sync |

The design logic of `update-doc` is to answer "what actually changed, what type of repo is this, which docs are truly impacted, which source defines each command, should this be a lightweight patch or a full update, where is the evidence for each changed section, and which facts do not exist in the repo?" before actual editing begins, and "how will future drift be reduced?" before the result is delivered.

## 3. Comparison with Common Alternatives

It helps to compare it with a few common alternatives:

| Dimension | `update-doc` skill | Asking a model to "update README/docs" | Treating doc updates as one-off writing tasks |
|-----------|--------------------|----------------------------------------|----------------------------------------------|
| Project-type routing | Strong | Weak | Weak |
| Diff-scope control | Strong | Weak | Weak |
| Evidence mapping | Strong | Weak | Weak |
| Command-source resolution | Strong | Medium | Weak |
| Output-mode distinction | Strong | Weak | Weak |
| Codemap contract | Strong | Weak | Weak |
| `Not found in repo` discipline | Strong | Medium | Weak |
| CI drift guardrails | Strong | Weak | Weak |
| Structured delivery | Strong | Weak | Weak |

Its value is not only that documentation looks better written. Its value is that post-change documentation work becomes traceable, reviewable, and maintainable.

## 4. Core Design Rationale

### 4.1 The Audience and Language Gate Comes Before Any Edit

The second gate in `update-doc`, right after Scope Discovery (see 4.3), determines:

- who the target readers are,
- what language the output should use.

The point is not to force audience labels into documents. The point is to prevent updates from being written for the wrong reader. For example:

- a top-level README usually serves external readers or new contributors first,
- ops docs serve maintainers,
- codemaps serve engineers trying to understand repository structure.

The skill also explicitly says that if the user does not specify language, it should follow the repository's current doc language rather than switching arbitrarily. This prevents documentation updates from drifting in tone, audience, or language layering. In the March 2026 evaluation, the model without the skill already followed the repository's language, so this gate is a safeguard rather than a measured gain.

### 4.2 Project Type Routing Is Foundational

Before it edits docs, `update-doc` routes the repository into one of:

- Service / Backend,
- Library / SDK,
- CLI Tool,
- Monorepo.

The discovery script (`scripts/discover_doc_scope.sh`, see 4.3) gives the first signal. It scores the four types from the repository layout and prints the result as `LIKELY:` and `SCORES:`. The agent then confirms it against what the repository actually is, because layout can mislead: a CLI under `cmd/` scores as a service, so the agent checks whether the entrypoint listens on a port or exits after one job. If the type stays uncertain, the agent states its assumption and uses the best-fit template. The templates are in `references/project-routing.md`. Like the other reference files, it is loaded only when the task needs it.

This is the structural anchor of the skill, because whether a documentation update is good often depends on whether the repository was routed correctly. For example:

- Service docs should prioritize runtime modes, config/env, and ops commands,
- CLI docs should prioritize install, usage examples, and flags/options,
- Monorepos should prioritize module index tables and submodule links rather than dumping a full directory tree.

The March 2026 evaluation showed this as one of the most stable skill-only differences: with-skill was `3/3`, without-skill was `0/3`. In the monorepo scenario especially, without-skill collapsed into a directory-tree dump while with-skill followed the module-index + codemap path. That shows project-type routing is not a stylistic preference; it is the prerequisite for all later structural decisions.

### 4.3 Scope Discovery Comes First and Is Strict

`update-doc` explicitly requires:

- inferring documentation scope by reconciling four independent change sources — working tree, staged, untracked, and `<base>...HEAD` — or, when git is unavailable, directly impacted code paths,
- patching affected sections first,
- expanding into broader rewrites only when requested.

`scripts/discover_doc_scope.sh` meets the first requirement, and the skill runs it before reading any document. The report covers more than the changed files. It also names the dominant language, the source that defines each command, the likely project type, and the docs and doc checks that already exist. Project type routing, command resolution, and mode routing all start from this report.

`git diff --name-only` alone is not enough to establish scope. That command reports only unstaged edits to tracked files, so a staged change or a newly created module would be invisible to the gate — and a new module is precisely the change most likely to need new documentation. The script takes the union of all four sources and labels the ones it cannot resolve, and the agent states that limitation in its response. A partial scope is therefore reported rather than silently treated as "nothing changed".

Three more rules keep the scope from being underestimated:

- **An empty scope does not mean the docs are current.** On the default branch after a push, the default base, normally `origin/HEAD`, already contains HEAD, so the base range is empty by construction. The report then says `HEAD_IN_BASE: yes`, and also `SCOPE: EMPTY` when no other source saw a change. SKILL.md gives the next step for each case: re-run with `--base` for work that is already committed, audit the whole repository for a drift check, or ask which change to document.
- **New and deleted source files are listed separately.** `--name-only` shows an added, a deleted, and an edited file in exactly the same way, so a removed worker would look like a one-line change. `NEW_SOURCE:` and `DELETED_SOURCE:` tell them apart. `DELETED_SOURCE:` also lists the old path of a moved file, because docs that still cite that path are out of date. The agent then searches the docs for each deleted path and for the commands, routes, and env vars it defined.
- **A truncated report counts as a failed run.** The result is valid only when the script exits 0 and its last line is `=== END ===`.

This is critical because many documentation-update tasks are not "rewrite the README." They are "repair the 1-2 places that no longer match the code." Without diff-scope discipline, a model can easily decide to reorganize the whole document, which leads to:

- damaged navigation,
- reordered headings,
- unnecessary changes to a structure the user already liked.

One of the biggest quality gaps in the March 2026 evaluation came from exactly this behavior: in the lightweight CLI patch scenario, without-skill added sections such as "How It Works" and "Error Handling," while with-skill updated only the truly stale flag docs. The core value of diff-scope discipline is therefore precision: update the right parts, not "take the opportunity" to rewrite. That evaluation ran on a version that read scope from `git diff --name-only` alone. It shows restraint in editing, and says nothing about the discovery script, which was added later.

### 4.4 Lightweight and Full Output Modes

The skill does not treat all documentation updates as the same kind of work. It separates them into:

- lightweight mode,
- full mode.

Output Mode Routing in SKILL.md chooses between them with three rules, checked in order. The first rule that fires wins:

1. Full mode, if any of these holds: codemap work was requested; the README or docs were substantially reorganized; a new API surface, runtime mode, deployment path, or config/env key is being documented; more than one module is affected; or the user asked for an audit or scorecard.
2. Lightweight mode, only if all of these hold: at most 2 doc files change; no codemap output was requested; the change is confined to wording, a command refresh, a link fix, or a single section; and the discovery report says `LIGHTWEIGHT_ALLOWED: maybe`.
3. Full mode in every other case.

The fixed order removes an ambiguity. With a separate trigger list for each mode, one change could match both lists, and nothing decided between them. Escalation is also one-way: if editing grows beyond the discovered scope, the skill switches to full mode and says so, and it never goes back to lightweight.

The script, not the agent, decides the part of rule 2 that can be read from git. It prints `LIGHTWEIGHT_ALLOWED: no` when the change adds or deletes a source file, or when there is no git to show what changed. A live run showed why this is needed (see 4.15): the agent saw `NEW_SOURCE: 1`, reasoned that only one section would change, and chose lightweight mode anyway. A rule in prose competes with the agent's own sense of how big the change is. A verdict stated in the report does not.

The mode also fixes the shape of the response. Both modes report changed files, the evidence map, and command verification. Full mode always adds open gaps and the 12-item scorecard, even for a small patch. The scorecard result is `PASS` only when at least 10 of the 12 checks pass and no claim is fabricated. A check marked `N/A` needs a reason and does not reduce the denominator, so the reader sees the real coverage rather than an inflated ratio.

This is mature design because it solves two opposite problems at once:

- small changes should not carry the cost of a heavy reporting package,
- large changes should not be delivered as a tiny patch with no audit trail.

The March 2026 evaluation showed that without-skill had no mode concept at all. As a result, it rewrote too much in the simple scenario and reported too little in the complex ones. With-skill's advantage came from controlling both edit scope and reporting scope together. That version still had a separate trigger list for each mode; the ordered rules came later.

### 4.5 The Evidence Map Is a Core Increment vs. an Optional Table

`update-doc` requires every changed section to map back to repository evidence, with a path and line. Typical evidence includes:

- entry points,
- env/config loading,
- routes / handlers,
- Makefile / CI / runtime scripts,
- dependency manifests.

The kind of evidence also limits what the document may claim. `os.Getenv("X")` in the source proves that the service reads `X`, but not that `X` is required. A CI step proves that CI runs a command, not that a developer should run it locally. Existing doc text proves nothing on its own. The full table is in `references/update-doc.md`.

What this really solves is documentation-claim auditability. The March 2026 evaluation makes this especially clear:

- the baseline model was already fairly strong on factual accuracy,
- the real difference was that with-skill could map claims back to code in a structured way.

That means the skill does not primarily win on "being more correct." It wins on "being able to show why the document is correct." That matters for PR review, maintenance, and multi-person documentation work.

### 4.6 `Not found in repo` Must Be a Hard Discipline

The skill explicitly requires:

- marking missing facts as `Not found in repo`, and only after a search that could have found them,
- never inventing APIs, routes, env vars, ports, jobs, or dependencies.

This is critical because a model may try to make the document "more complete" by adding things that sound plausible but have no repository evidence. A speculative section is worse than a missing one, because it signals coverage that the repository does not have.

`update-doc` keeps the gap visible instead of disguising it as an answer. In the short term that can make the document look less full, but in the long term it reduces misleading documentation. In the March 2026 evaluation neither configuration invented content, so the measured difference was narrower: in the monorepo scenario, only with-skill marked the missing facts explicitly.

### 4.7 The Command Verifiability Gate Keeps Internal Markers Out of User-Facing Docs

The skill takes a careful stance on command verification:

- if commands were executed, say so in the assistant response,
- if commands were not executed, say that honestly too,
- but do not leak internal labels like "Not verified in this environment" into user-facing docs by default.

Whether a command was run does not decide what the document says. Commands are documented from the source that defines them (see 4.14), not from executing them.

This is mature design because it distinguishes between:

- being honest to the user and the team,
- keeping formal repository docs free of internal workflow noise.

In other words, verification state belongs in the delivery report, not necessarily inside the README or docs themselves. Without that separation, it becomes easy to turn repository docs into half-audited internal working notes.

### 4.8 Anti-Patterns Are Called Out Explicitly

The Anti-Patterns section of `update-doc` is not generic writing advice. It targets the most common bad behaviors in doc-sync work:

- leaking verification labels, scorecards, or evidence tables into user-facing docs,
- making the README "more complete" at the cost of homepage usefulness,
- deleting useful navigation to make the file shorter,
- adding author commentary such as "this document is for...",
- updating only output examples without preserving the input -> result -> output-shape reader path,
- scoping the update from unstaged changes alone, so a newly added module is documented nowhere,
- reading `SCOPE: EMPTY` as "nothing to update" when the change was already committed on the default branch.

This matters because these are exactly the kinds of changes that can sound reasonable in isolation while still hurting documentation UX. In the March 2026 evaluation, without-skill replaced the module table in the monorepo README with a full directory tree, so the loss of useful navigation is not hypothetical. It did not leak labels, add author commentary, or push the quick start down. The last two items, about change scope, were added after that evaluation.

### 4.9 Dedicated Codemap Output Contract

When the user requests codemaps, `update-doc` does not just "write some architecture docs." It requires evidence-backed contract files selected by repository shape, such as:

- `docs/CODEMAPS/INDEX.md`,
- `docs/CODEMAPS/backend.md`,
- `docs/CODEMAPS/integrations.md`,
- `docs/CODEMAPS/workers.md` when workers / cron / queues exist,
- `docs/CODEMAPS/frontend.md` when a frontend exists,
- `docs/CODEMAPS/database.md` when schema evidence exists.

It also requires each codemap to contain at least:

- last updated,
- entry points,
- key modules table,
- evidence-backed data flow,
- external dependencies,
- cross-links.

This is important because codemaps are not ordinary README patches. They are structure documents for repositories. Without a contract, they easily turn into one-off architecture notes; with a contract, they become stable, maintainable artifacts. The March 2026 evaluation's codemap-completeness advantage being skill-only reinforces this point.

### 4.10 CI Drift Guardrails Matter So Much

`update-doc` does not stop at "the docs are synchronized now." It also requires thinking about:

- markdown lint,
- link checking,
- docs drift checks,
- ownership and update timing.

This has real governance value because documentation drift is fundamentally a recurring problem, not a one-time problem. If the workflow only patches the current diff and never adds guardrails, the docs will quickly become stale again.

Lint and link checks catch broken markdown, not stale content. The drift check in `references/ci-drift.md` therefore couples a code path to the document that describes it, and the build fails when the code changes without the document. It compares the branch with its base commit, so the example checks out the full history: a default checkout fetches a single commit, the base is missing, and the check would fail on every pull request. The list of couplings should stay short, covering config, public API, and runtime entrypoints, because a check that fires on every source edit is soon disabled. If a repository has no doc checks in CI, the skill reports that as a gap and gives minimal next-step commands.

The March 2026 evaluation marked CI Drift Guardrails as a skill-only capability, which shows that the base model does not naturally move from "fix this doc" to "how do we reduce the chance of future drift?" That is one of the skill's strongest long-term contributions.

### 4.11 README UX Rules Are Structural vs. Cosmetic

For top-level README files, `update-doc` explicitly prefers:

1. value proposition before implementation detail,
2. install / quick start before maintainer workflows,
3. a compact TOC for long docs,
4. end-to-end examples before deep reference sections.

This is necessary because README updates can easily become more and more maintainer-oriented under the name of "completeness." These rules protect the README's role as a homepage: help readers understand the project and get started before diving into deeper maintenance details. The March 2026 evaluation measured no difference here, because the model without the skill also kept a reasonable reader flow.

### 4.12 The Real Increment Is Methodology vs. Fact Extraction

The March 2026 evaluation shows that without-skill already got these factual items right:

- environment variables,
- ports,
- API routes,
- Makefile targets,
- basic docker-compose documentation.

The real gap was elsewhere:

- no project-type routing,
- no diff-scope discipline,
- no output-mode control,
- no Evidence Map,
- no Quality Scorecard,
- no CI drift awareness,
- no codemap contract.

That means the core value of `update-doc` is not "making the model smarter at reading code." It is making the model update docs in a way that is traceable, controlled, and maintainable.

### 4.13 Discovery Output Is Evidence, Not Authority

SKILL.md tells the agent to document each command from `RESOLVED:` (see 4.14) and to write
`Not found in repo` when a kind is `NOT_FOUND`. That instruction is what keeps
conventional defaults out of the docs, and it is also what turns a parser bug into a doc
bug. A 2026-12-14 review found several such bugs on ordinary repositories: a `}` inside a
package.json script value (`prettier "src/**/*.{ts,tsx}"`) ended the scan, so `build`
and `test` became `NOT_FOUND`; a pnpm workspace member was given `npm run` because the
lockfile was looked for inside the member, not at the root; `golangci-lint run`,
`uv run pytest` and `go test -run` were reported as the project's run command; a
four-space Taskfile had no tasks; `LINT := golangci-lint` became `make LINT`; and Go got
`go vet` as its lint command by convention, ahead of the golangci-lint that CI ran.

The fixes follow two rules rather than one patch per bug:

- **Parse the format, do not scan for punctuation.** package.json is read by a
  string-aware JSON walker; Taskfile keys are found at whatever indent the file uses;
  make and just assignments (`:=`, `::=`, `:::=`) are told apart from rules. The grader
  (see 4.15) parses the same manifests, and a shared blind spot is invisible to any drift
  test between the two, so both are now held to one hand-written expectation per spelling.
- **Name the one token that carries meaning.** Three earlier rounds each excluded one
  more way a CI command could contain the word `run`. Now a CI step is keyed on a single
  position — the wrapper's target, the toolchain's subcommand, or the program's own name,
  after skipping launchers such as `uv run` and `npx` — and only that token is matched.

The agent is also told to open the file `RESOLVED:` names before printing a command,
and to trust the file when the two disagree. The script narrows the search; it does not
replace reading the manifest.

The same reasoning applies to the per-language evidence commands in
`references/evidence-commands.md`, where the report's `DOMINANT:` line selects the block
to run; when the report says `POLYGLOT: yes`, each language above a 10% share of the source
files gets its own block. They were once checked only for the shape of their regexes and
never run, and they returned nothing for `async fn main()`, gin's `r.GET`, `os.LookupEnv`,
`.mjs`/`.tsx` files and `process.env["X"]`. An empty search combined with the
`Not found in repo` rule would declare a real env var absent. The `rg` commands of the five
language sections are now run against fixtures written in those shapes, through a small
emulation that is compared with the real `rg` where it is installed, and an absence claim
requires a search that could have come back positive.

### 4.14 Each Command Is Resolved on Its Own, Not per Repository

Command Source Resolution is a gate of its own: every command printed in a document must come from the highest-priority source that defines that command. The discovery script checks the sources in this order:

1. `Makefile`,
2. `Taskfile.yml` or `justfile`,
3. `package.json` scripts,
4. the native toolchain, such as `go test ./...` or `cargo build`,
5. a CI workflow.

Wrappers such as Make come first because `make test` keeps working when the command behind it changes. A command that only CI defines is documented with the path of the workflow, so readers can see where it is authoritative.

The answer is given for each command, not for the repository as a whole. A Makefile that holds only a `lint` target still makes the report say `PRIMARY: makefile`, while `npm run build` remains the only real build command. The agent therefore reads `RESOLVED:`, which lists build, test, lint, run, and install separately. It names one command for each of them, so a second one, such as `make run-worker` beside `make run`, has to be read from the file itself. In a workspace it also reads `MODULES:`, because a root wrapper often covers only some of the modules.

When no source defines a command, the report says `NOT_FOUND` and the document says `Not found in repo`. The script does not fill the gap from convention either. It offers `go run .` only for a directory that holds a main package, `pytest` only where the repository shows that it uses pytest, and a Node install command only where a lockfile names the package manager.

### 4.15 Deterministic Tests and a Live Run Answer Different Questions

The regression suite runs without a model. It first validates the frontmatter with the skill's own `validate_frontmatter.py`, because skill-creator's `quick_validate.py` accepted only five fields at the time and rejected `disable-model-invocation`, which this skill uses. It then runs the discovery script against temporary repositories, runs the evidence commands against sample code, and checks that SKILL.md and the scripts agree with each other. It also tests the grader, `scripts/grade_doc_update.py`, which checks a finished update against a scenario. Each scenario ships one well-grounded example that must pass and several defective ones that must fail, because a grader that passes everything would make a live run meaningless. The grader's most important check is that the wrapper commands it recognizes (`make`, `npm run`, `pnpm`, `yarn`, `bun run`, `just`, and `task`) are defined in the repository: an invented `make deploy` reads as authoritative and is only caught by running it. Short forms such as `npm test`, and any target after the first in a `make` command, are not checked.

These tests cannot show that a model using the skill produces a well-grounded update. `scripts/run_live_eval.sh` measures that by running a model on the same scenarios. It installs the skill and calls `/update-doc` instead of pasting SKILL.md into a prompt, because with a pasted copy `allowed-tools` would not apply and the discovery script could not run. If nothing was measured, for example because no model command is configured or the response is empty, it exits with 2, so a setup failure is not reported as a result about the skill.

The first live run (2026-12-14) found two problems that no deterministic test had:

- SKILL.md showed the discovery command with the path in quotes, while its `allowed-tools` grant was written without them. Claude Code matches a grant against the command text, so under `--permission-mode dontAsk` the quoted form was denied (measured on v2.1.331: `bash <path>` allowed, `bash "<path>"` denied) and the mandatory first step never ran. The contract test compared command heads only, so any `bash ...` counted as granted. SKILL.md now shows the unquoted form and asks for exactly that form, and a test compares the whole command text with the grant.
- With discovery working, the agent still chose lightweight mode despite `NEW_SOURCE: 1` and left the scorecard out of a full-mode answer. The script now states the verdict itself (see 4.4), and SKILL.md lists each mode's required blocks in one table, with the same titles that the grader looks for.

## 5. Problems This Design Solves

Combining the current `SKILL.md`, key references, and the evaluation report, the skill solves the following problems:

| Problem type | Corresponding design | Practical effect |
|--------------|----------------------|------------------|
| Doc structure does not match repo type | Project Type Routing | README / docs structure fits repo shape better |
| Only part of the change is seen | Scope Discovery: four change sources, with new and deleted source files listed separately | New, staged, committed, and deleted files are all taken into account |
| Small changes trigger large rewrites | Scope Discovery + lightweight mode | Updates stay more precise |
| Large changes lack full audit context | Full mode + Quality Scorecard | Reporting becomes more complete |
| Documentation claims are not traceable | Evidence Map | Review becomes easier |
| Information gaps get guessed away | `Not found in repo` discipline | Output becomes more honest |
| Documented commands do not match the project | Command Source Resolution | Each command traces to the source that defines it |
| User-facing docs are polluted with internal audit markers | Command Verifiability Gate + Anti-Patterns | Docs stay cleaner |
| Codemap structure drifts | Codemap Output Contract | Architecture docs stay more stable |
| Docs fall behind code again | CI Drift Guardrails | Maintenance quality improves |

## 6. Key Highlights

### 6.1 It Turns Documentation Updating from a Writing Task into a Synchronization Task

The main goal is not "write a fuller document," but "make the docs match the code again."

### 6.2 Project-Type Routing Is One of Its Most Distinctive Design Choices

CLI, Service, Library, and Monorepo updates follow different structures, and this is one of the skill's most stable differentiators.

### 6.3 The Lightweight / Full Split Is Highly Practical

It distinguishes small patches from major updates, preventing over-rewrites in one case and under-reporting in the other.

### 6.4 The Evidence Map Makes Documentation Changes Genuinely Reviewable

The key increment is not merely correct content, but the ability to point back to which code evidence justifies a documentation claim.

### 6.5 Codemap Contracts and CI Drift Guardrails Give It Long-Term Value

The skill does not only patch the current docs. It also improves how future drift is prevented.

### 6.6 Its Real Increment Is Governance and Methodology, Not Basic Writing Ability

The March 2026 evaluation already shows that the baseline model could extract many facts correctly. The real difference came from routing, scope discipline, output modes, structured audit reporting, and drift prevention. That means the core value of `update-doc` is documentation-sync governance, not simply "better README writing."

The two measurements so far cover different versions and support different conclusions:

- March 2026: three scenarios, one run per configuration. With-skill passed 42 of 42 assertions and without-skill passed 18. That version read scope from `git diff --name-only` alone, and these scores have not been measured again since.
- December 2026: two scenarios with eight checks each, one run of each scenario per round. With-skill passed 13 of 16 checks in each of the first two rounds and 16 of 16 in the third, after the fixes described in 4.15. Without-skill ran in the first round only and passed 9 of 16. This shows that the fixes took effect. It is not a pass rate, and it says nothing about variance or other models.

## 7. When to Use It — and When Not To

| Scenario | Suitable | Reason |
|----------|----------|--------|
| Synchronizing README / docs after code changes | Very suitable | This is the core use case |
| Codemap creation or restructure | Very suitable | It has an explicit output contract |
| Checking docs for drift when no particular change is named | Suitable | The skill audits the whole repository in full mode against a ranked list of drift surfaces |
| Updating root README and module index in a monorepo | Very suitable | Project routing is especially important here |
| Writing a brand-new technical document from scratch | Not always optimal | That sits outside this skill's core synchronization scope |
| Pure prose polishing unrelated to code | Not suitable | The skill is evidence-first |
| Filling gaps from general intuition when repo evidence is missing | Not suitable | The skill preserves `Not found in repo` instead |

## 8. Conclusion

The real strength of `update-doc` is not that it can make a README look more like a polished answer. It is that it systematizes post-code-change documentation synchronization: establish what changed first, settle the audience, language, and project type, trace each command to the source that defines it, choose lightweight or full mode, then constrain the result with Evidence Maps, `Not found in repo`, command-verification honesty, codemap contracts, and CI drift guardrails.

From a design perspective, the skill expresses a clear principle: **the key to high-quality documentation updates is not making the document "fuller," but ensuring every change can be tied back to repository evidence, ensuring small changes stay small, ensuring complex changes carry full audit information, and ensuring the team has some way to reduce future drift.** That is why it is especially well suited to README patches, docs-drift fixes, and codemap maintenance.

## 9. Document Maintenance

This document should be updated when:

- the Hard Rules, Pre-Update Gates, Output Mode Routing, Anti-Patterns, Codemap Output Contract, CI Drift Guardrails, Quality Scorecard, or Output Format in `skills/update-doc/SKILL.md` change,
- the report fields, command-source order, or parsing rules of `skills/update-doc/scripts/discover_doc_scope.sh`, or the checks in `skills/update-doc/scripts/grade_doc_update.py`, change,
- key rules in `skills/update-doc/references/update-doc.md`, `evidence-commands.md`, `project-routing.md`, or `ci-drift.md` change,
- key supporting results in `evaluate/update-doc-skill-eval-report.md` or `evaluate/update-doc-skill-eval-report.zh-CN.md` change.

Review quarterly; review immediately if the scope discovery, project-type routing rules, command-source resolution, output modes, codemap contract, or drift-guardrail mechanisms of `update-doc` change substantially.

## 10. Further Reading

- `skills/update-doc/SKILL.md`
- `skills/update-doc/scripts/discover_doc_scope.sh`
- `skills/update-doc/scripts/grade_doc_update.py`
- `skills/update-doc/scripts/run_live_eval.sh`
- `skills/update-doc/scripts/validate_frontmatter.py`
- `skills/update-doc/references/update-doc.md`
- `skills/update-doc/references/evidence-commands.md`
- `skills/update-doc/references/project-routing.md`
- `skills/update-doc/references/ci-drift.md`
- `evaluate/update-doc-skill-eval-report.md`
- `evaluate/update-doc-skill-eval-report.zh-CN.md`
