---
title: readme-generator skill design rationale
owner: awesome-skills maintainers
status: active
last_updated: 2026-12-29
applicable_versions: current repository version
---

# readme-generator Skill Design Rationale

`readme-generator` is a repository-evidence-driven framework for generating or refactoring README files. Its core idea is: **README work should first determine what kind of project this repository actually is, who the README is for, which commands, configuration, badges, and sections are truly supported by repository evidence, and then turn that into a maintainable, reader-friendly README while keeping evidence maps, scorecards, and degradation state out of the README body itself.** That is why the skill links Audience and Language, Project Type Routing, Evidence Completeness, Badge Detection, Command Verifiability, Navigation, End-to-End Example, and Output Contract into one explicit workflow. Before the README is returned, a linter also checks the draft against the facts collected from the repository.

## 1. Definition

`readme-generator` is used for:

- generating README files for service, library, CLI, and monorepo repositories, with a lightweight mode for small repositories whose README is only for internal contributors,
- selecting a structure that matches the real repository shape instead of applying one generic template,
- extracting commands, configuration, structure notes, badges, and governance links from repository evidence,
- refactoring existing README files to remove fake badges, wrong config, outdated commands, and internal workflow labels,
- producing maintainable README files together with structured evidence and maintenance guidance.

Its output is not only the README text. It also includes:

- project type,
- language,
- template used,
- evidence mapping,
- scorecard,
- degraded state,
- badges added,
- sections omitted,
- and, when evidence is missing, an exact missing-evidence list.

From a design perspective, it is closer to a README-governance framework than to a prompt that merely knows how to write Markdown.

## 2. Background and Problems

The main problem this skill addresses is not that models cannot write READMEs. It is that README work naturally drifts in two damaging directions:

- filling structural gaps by guessing content,
- leaking internal workflow language into the README body.

Without explicit constraints, the most common failures cluster into nine categories:

| Problem | Typical consequence |
|---------|---------------------|
| Project type is not identified first | service, CLI, library, and monorepo repositories all get forced into the same structure |
| Evidence is not collected first | the README looks complete, but commands, config, and badges are invented or weakly supported |
| Internal workflow language leaks into the README | phrases like `Verified`, `Not verified`, or `PASS/FAIL` appear in user-facing docs |
| User homepage and maintainer reference are mixed together | the README opens with setup rituals instead of project value |
| Badge generation has no discipline | fake coverage, download, or CI badges appear |
| Long READMEs have no navigation rules | CLI and complex-project READMEs become hard to scan |
| No end-to-end example is given | readers can see command syntax but not what the command actually produces |
| The finished README is never compared with the repository | undefined commands and missing paths go unnoticed |
| No maintenance triggers exist | the README drifts away from the codebase over time |

The design logic of `readme-generator` is to make "what kind of project is this, who is this README for, and what content is actually supported by repo evidence?" explicit before deciding "which sections should exist and how should they be written?"

## 3. Comparison with Common Alternatives

It helps to compare the skill with a few common alternatives:

| Dimension | `readme-generator` skill | Asking a model to "write a README" | Manually drafting a README from memory |
|-----------|--------------------------|------------------------------------|---------------------------------------|
| Project-type routing | Strong | Medium | Medium |
| Evidence completeness discipline | Strong | Weak | Weak |
| Anti-fabrication protection | Strong | Varies (see 4.4) | Weak |
| Badge detection discipline | Strong | Weak | Weak |
| Separation between README body and process report | Strong | Medium | Weak |
| Navigation and end-to-end example rules | Strong | Weak | Medium |
| Scripted check of the finished README against the repository | Yes | No | No |
| Maintenance triggers | Strong | Weak | Weak |
| Auditability of the result | Strong | Weak | Weak |

Its value is not only that it makes the README sound more polished. Its value is that it turns README creation from one-off writing into a repository-evidence documentation workflow.

## 4. Core Design Rationale

### 4.1 It Starts with the Audience and Language Gate

The first gate in `readme-generator` is not the template. It is a decision about:

- who the target readers are: contributors, operators, API consumers, or end users,
- and whether the output language should be Chinese, English, or bilingual.

This is critical because README structure, tone, and section ordering are driven by readers. A public-facing README should lead with project value and a quick start. An internal maintainer README can emphasize commands and repository structure much earlier. That is why the skill treats the top-level `README.md` as a user-facing homepage first and a maintainer reference second.

When the user does not specify them, the skill follows the repository's existing docs and keeps its assumptions about the audience in working notes, not in the README. The same gate also decides whether the README should be lightweight (see 4.12).

### 4.2 Project Type Routing Is the Structural Axis of the Skill

The skill first classifies the repository's primary shape as:

- service/backend app,
- library/SDK,
- CLI tool,
- monorepo,

and only after that does it decide which template and section ordering to use. `lightweight` is not best understood as a peer primary type here. It is a secondary mode: the discovery script never assigns it, and the Audience Gate can choose it for a repository that qualifies (see 4.12).

This is a core design choice because README structure is not a matter of style in the abstract; it is tied directly to repository shape. Services need Quick Start, Configuration, Testing, and Project Structure. Libraries need Installation, Quick Usage, and API Overview. CLI tools depend much more on Commands and Flags plus End-to-End Examples. Monorepos need carefully limited structure views so the README does not collapse into a tree dump.

Each type has its own list of required sections instead of one flat list, because a Configuration section in a library README, or a Deployment section in a CLI README, is only noise. The linter reports any required section that is missing.

The classification rests on a few structural signals, which `SKILL.md` lists in one rule table. Three of the rules need a reason. Several programs under `cmd/` do not make a monorepo, because one Go module often holds more than one program. Several `go.mod` files do, but only when the root has no manifest of its own and the modules are outside `tools/` and `examples/`; otherwise they are helpers of one project. A `main` field does not make a Node package a library, because `npm init` writes that field into every `package.json` it creates. If the package declares no other entry field, a start script or a server framework among its dependencies makes it a service.

Some layouts still get the wrong type while the verdict says `READY`. A Go CLI with an `internal/` directory is reported as a service, and a Go library that ships `examples/*/main.go` as a CLI. A FastAPI service without `manage.py`, `wsgi.py`, or `asgi.py` is reported as a library, because packages that extend FastAPI depend on it too, so the dependency does not tell the two apart. The scorecard therefore leaves routing to a human (C4, see 4.17), and `--type=` tells the linter the right type.

The project type decides the sections, not the commands. A `Makefile` target comes first; without one, the manifest in the repository (`go.mod`, `package.json`, `pyproject.toml`, `Cargo.toml`) selects the commands from `references/language-snippets.md`. The two questions are kept apart because a Go CLI and a Node CLI share a type but no commands. When `go install` was written into the CLI template, every Node, Python, and Rust CLI had to rewrite the template instead of filling it in.

The March 2026 evaluation, which measured an earlier version of the skill, also shows an important nuance here: project-type routing itself is not the skill's biggest unique advantage, because the base model could already classify service and CLI scenarios reasonably well. But routing is still the structural prerequisite that makes the later badge, section, example, and maintenance rules coherent.

### 4.3 The Evidence Completeness Gate Comes Before Drafting

Before drafting, `readme-generator` requires confirmation of at least:

- one entry point,
- a determined project type,
- a known command source.

It runs `scripts/discover_readme_needs.sh` first and reads the script's verdict instead of working these out by hand.

This matters because the biggest README failure is rarely "too little was written." It is "a lot was written, but some of it was guessed." The discovery script deterministically scans for:

- `cmd/`, `pkg/`, `internal/`, `apps/`, `packages/`,
- `go.mod`, `package.json`, `pyproject.toml`, `Cargo.toml`,
- `Makefile`, `makefile` or `GNUmakefile`, and the files it includes,
- `.github/workflows/*`,
- `.env.example` and other env templates, but never a real `.env`,
- governance files,
- and the current `README.md`.

It also contributes signals for:

- the entrypoints it found, `go.work`, Docker-related files, config directories, and repository shape,
- license type, quality-tool presence, and repository visibility / privacy,
- whether a package is marked as unpublishable, and whether a workflow publishes it or creates GitHub Releases (see 4.14),
- `READY` vs `DEGRADED` verdicts,
- and `lightweight_eligible`, with the reasons when a repository does not qualify (see 4.12).

In other words, it builds a fact table of what the repository objectively contains before deciding what the README is allowed to say.

Two properties make this table usable as a gate. First, the script always runs to the end and finishes with a verdict, even when most probes find nothing, so output without a verdict is known to be incomplete. An earlier version could stop halfway on a sparse repository, and the partial output was mistaken for a complete scan. Second, a `DEGRADED` verdict names what is missing. The skill then writes only a project overview and `Not found in repo` sections, sets `degraded: true` in its response, and suggests how to resolve each missing item.

### 4.4 Missing Evidence Is Marked or Omitted, Not Filled In by Common Sense

When evidence is missing, the skill never guesses. What it does instead depends on the kind of section:

- a section that the project type requires keeps its heading and says `Not found in repo`,
- an optional section is left out and listed in `sections_omitted`.

The license is the only exception (see 4.9).

This is one of the most important disciplines in the entire skill. In the March 2026 evaluation, the without-skill refactor run introduced new fabricated content:

```markdown
docker pull acme/notification-svc:latest
```

There was no Docker evidence in the repository, but the base model still filled the gap with a generic pattern like "Go services often have Docker images." `readme-generator` is designed specifically against that kind of behavior. By requiring every non-trivial section to trace back to repository evidence, it chooses honest incompleteness over plausible fabrication.

The skill also limits what each kind of evidence can prove. A manifest proves a toolchain, and only a committed artifact proves a result. `go.mod` is enough to document `go test ./...`, but a coverage percentage, a test count, a benchmark number, or a response body needs a committed file that contains it. A config file proves a target, never a measurement: `target: 80%` in `.codecov.yml` supports "the coverage target is 80%", not "coverage is 80%". For some metrics the linter is stricter than this rule (see 4.16).

The evidence for the effect of these rules is mixed, however. In the December 2026 A/B run (see 4.15), the base model did not fabricate anything on six small fixtures either, so that run does not demonstrate a benefit.

### 4.5 The Badge Detection Gate Is Mandatory

The skill makes badge detection a required step. In the mandatory gate, it must first check:

1. CI,
2. Coverage,
3. Language version,
4. License.

In the broader Badge Strategy, the skill may also add a Release/tag badge when evidence exists.

This is very intentional because badges are one of the easiest places for README generation to look polished while still being wrong. Many READMEs casually add coverage, downloads, or release badges even when the repo has no config or derivable URL for them. The skill turns badges from decorative markdown into evidence-backed metadata through a layered detection strategy.

The evidence has to be the thing the badge service itself reads, not just a related file in the repository (4.14 covers coverage and release badges). An empty `.github/workflows/` directory does not justify a CI badge. In a private repository, outside viewers may not be able to load badge images, so the skill leaves them out and adds a short note instead.

The March 2026 evaluation shows the effect clearly: with-skill consistently produced CI + Go version + License badges across all three scenarios, while without-skill added only the CI badge each time.

### 4.6 It Strictly Separates README Body from Process Reporting

`readme-generator` explicitly forbids the README body from containing:

- `Verified` and `Not verified`,
- `PASS/FAIL`,
- `not executed in this environment`,
- scorecard output, or output-contract fields such as `degraded: true`.

Those belong only in the assistant response through the Output Contract, Evidence Mapping, and Scorecard. The rule has no exceptions. Even when the user asks for a verification table, the skill puts it in the response and explains why it is not in the file: the label goes stale the moment it is committed.

This is a clear design decision because a README is for readers, not for the documentation-generation pipeline to narrate itself. Process language inside the README harms:

- user experience,
- document longevity,
- and readability of the actual content.

So the skill explicitly splits "the README itself" from "the audit trail of how the README was produced." In the March 2026 evaluation, the base model also removed the existing labels from the README it refactored, so this rule mainly guards against new ones.

### 4.7 The Navigation Rule and ToC Requirements Are So Specific

For longer README files, the skill requires:

- a ToC when the document is long enough,
- no inflated ToC size,
- exact consistency between ToC labels and `##` headings,
- contributor-only sections excluded from ToC by default.

Many READMEs fail not because they are factually incomplete, but because they are structurally hard to use. The Navigation Rule solves the usability problem of long documentation rather than merely the presence-or-absence problem of sections. The CLI scenario in the March 2026 evaluation validated this directly: with-skill produced a 10-item ToC, within the 7-10 limit, whose labels matched headings exactly; without-skill omitted navigation entirely.

### 4.8 The End-to-End Example Rule Matters So Much for CLI Tools

The skill asks for one complete end-to-end example for CLI tools, generators, and converters that shows:

1. the input command,
2. the resulting file name or response shape,
3. and an output snippet only when the repo contains evidence for that output.

This is valuable because many READMEs list commands without explaining what those commands actually produce. For CLI tools, the bridge between input and output is often the highest-friction part of user understanding.

Just as importantly, this rule is constrained by no-fabrication. If the repo has no sample output, the skill can describe the destination or output class, but it cannot invent a JSON body, a row count, or a status line. That is exactly why the with-skill CLI scenario in the March 2026 evaluation produced an end-to-end example without inventing output content.

### 4.9 Community and Governance Files Have Their Own Rule Set

`readme-generator` explicitly checks for:

- `LICENSE`,
- `CONTRIBUTING.md`,
- `CODE_OF_CONDUCT.md`,
- `SECURITY.md`,
- `CHANGELOG.md`.

A file that exists is linked from the matching section, and one that does not exist is omitted under the rule in 4.4. The license is the exception. An absent license is itself information, so the section does not disappear; it says `License: Not found in repo — consider adding a LICENSE file.` Only a lightweight README for an internal repository leaves it out.

This looks simple, but it addresses a very common README problem: many READMEs explain how to run the project but say nothing about how to contribute, how security issues are handled, or what license governs usage. The March 2026 evaluation also shows an important nuance: this is not always a skill-only differentiator. In the refactor scenario the base model linked `CONTRIBUTING.md` and `SECURITY.md` too, although it did not mention the MIT license. The gain comes from making this behavior systematic rather than incidental.

### 4.10 Output Contract, Evidence Mapping, and Maintenance Notes

One of the most distinctive parts of the skill is that it requires three structured outputs in addition to the usual README content:

- Output Contract,
- Evidence Mapping,
- Documentation Maintenance.

The first two go into the assistant response. Documentation Maintenance is a section of the README itself, required for every project type, so contributors can see which parts of the README to update when the code changes.

Each solves a different problem:

- Output Contract explains which template was used, whether the result is degraded, which badges were added, and which optional sections were left out and why,
- Evidence Mapping links each major README section back to repository files,
- Maintenance notes explain which kinds of codebase change will make the README stale.

This is also one of the clearest skill-only differences in the March 2026 evaluation: all three with-skill runs produced these artifacts, and none of the without-skill runs did. In other words, the skill's true increment is not only "writing a README," but making the README result auditable, reviewable, and maintainable.

### 4.11 References Are Strongly Conditional

The references in `readme-generator` are clearly layered:

- `templates.md` supports new README generation and switching to another template,
- `language-snippets.md` supplies the install, build, test, and lint commands for Go, Node, Python, and Rust,
- `golden-*.md` loads only for the matching project type,
- `anti-examples.md` and `checklist.md` are mainly for refactor mode,
- `command-priority.md` loads only when command sources conflict,
- `badges-and-governance.md` loads for badge URLs and for how to link governance files,
- `bilingual-guidelines.md` loads only for Chinese or bilingual output,
- `monorepo-rules.md` loads only for monorepo repositories.

This explains how the skill can be broad in scope without paying full token cost on every run. Core routing rules stay central, while heavier scenario-specific material loads only when the repository shape or task mode requires it.

### 4.12 Lightweight Mode Is Necessary vs. Optional Minimalism

The skill does not force the full README template onto every repository. Lightweight mode has five triggers: few top-level functional directories, no CI, no deployment files, no public API or SDK surface, and internal contributors as the only audience.

Discovery checks the first four, and it also rules out a monorepo and a repository that it cannot classify. It reports `lightweight_eligible` with a named list of what blocks it; it never switches mode on its own. The last trigger is a judgement about readers that no probe can make, so the Audience Gate decides it. An earlier version inferred the mode mechanically, and a minimal public Go SDK (`go.mod` + `pkg/`, no CI, few directories) was silently downgraded and lost its Installation and API sections. Absence of CI is not evidence of absence of users.

Once the gate has chosen the mode, the linter is run with `--type=lightweight`, so the README is graded against the lightweight section list and not against the list for its original type.

This matters because README work can be overdesigned just as easily as it can be underdesigned. If a small repo is forced into Architecture, Deployment, API, Security, and Release sections it does not really need, the result is not richer documentation; it is noise. Once it is clear that the audience is internal, lightweight mode gives the skill a structured way to choose restraint.

### 4.13 The Skill Pre-Approves Its Own Scripts, Not the Repository's Code

`allowed-tools` pre-approves commands; it forbids nothing. Until 2026-12-15 it pre-approved `make*`, `gh api*` and four test runners. A Makefile target, a test suite and an npm script are the target repository's own code, so a README generator could run `make deploy` or `gh api -X DELETE …` with no prompt. Two patterns also had a `*` in the middle, and a live probe on CLI 2.1.331 showed what that means: `Bash(bash*discover_readme_needs.sh*)` ran `bash -c 'touch OWNED' discover_readme_needs.sh` without asking.

The grants now name the skill's two scripts by their full `${CLAUDE_SKILL_DIR}` path, and the same probe showed those holding: a command chained after them with `;` or `&&` was denied. Grants match the text of the command, so the skill tells the model to run each script exactly as written and as a separate call. If the linter call is denied anyway, the model checks the README by hand against the discovery output and says in its response that the linter did not run.

Running the repository's commands is opt-in. The user has to ask, each command goes through the normal prompt, and no deploy, release, publish, push, migrate or delete target is run, whatever its name says. A README states what the repo defines, not what the assistant executed, so leaving commands "Not verified" is the normal case, not a gap.

### 4.14 A Package Name Is Not a Registry Entry

The evidence rule for commands checked that a command's toolchain exists; it never asked whether the command can succeed. `npm install -g <name>` for a package marked `"private": true` — which npm refuses to publish — passed the linter at Critical 3/3, and the language-snippets table listed "`bin` in package.json" as the evidence for it. The same gap held for Cargo `publish = false` and PyPI's `Private :: Do Not Upload` classifier.

The rule now separates three cases. A package marked unpublishable never gets a by-name install, and the linter rejects one (R014). A package with a publish signal (a publishing workflow, `publishConfig`, a registry link) does. Anything else gets the from-source install, plus a question to the user, because "is it on the registry" is a fact the repository does not record. Go is the exception: modules are fetched from the repository itself, so `go install …@latest` stands unless the repository is private. The same reasoning fixed two badge rules. shields' `github/v/release` reads GitHub Releases, not tags (R015). A local `cover` target uploads nothing, so it earns no coverage badge.

### 4.15 The Live Eval Compares Against a Baseline and Cannot See the Answers

The first live layer drove one arm through the skill and checked it against the linter. It had never run, and even run it could not show a benefit: it had no baseline arm, and it pointed the model at `SKILL.md` inside the skill package, one search away from every fixture's answer README. `scripts/model_eval.py` installs only `SKILL.md`, `references/` and the two scripts into a fresh workspace and runs a baseline arm with the same read, search, and edit tools; only the skilled arm can also run the skill's two scripts. It verifies each arm's treatment from the session transcript, and it splits findings into fabrication (compared between arms) and this skill's own structure rules (adherence only, because only one arm was told them). A separate trigger probe sends plain requests in Chinese and English, some that should load the skill and some that should not.

The first run of this script, on 2026-12-15, used Sonnet for both arms: six fixtures, three repeats, 36 calls. As first graded, 2 of the 18 baseline READMEs and none of the 18 skilled ones had a fabrication finding. All of those findings were grader errors, so after the grader was fixed the result was 0/18 in both arms. The skilled arm ran discovery and the linter every time and followed the skill's section layout, at about 2.5 times the cost of the baseline. In the trigger probe, four requests that should load the skill and four that should not were each sent twice: the skill loaded in all 8 runs of the first group and in none of the 8 runs of the second.

So this run shows that the skill triggers correctly and that it changes the process and the layout. It does not show that the skill prevents fabrication a base model would otherwise commit. Measuring that needs fixtures on which a base model does fabricate, such as repositories with stale docs or conflicting command sources.

### 4.16 A Linter Checks the Draft Against the Repository

A rule in `SKILL.md` shows only that the rule exists. It does not show that the README a model wrote is grounded in the repository. So before the README is returned, `scripts/lint_readme.py` reads the draft together with the repository and looks for:

- `make` targets and npm scripts in shell code blocks that are not defined, including ones behind `sudo`, `VAR=x` or options and on either side of `&&`. `make -C web`, `make -f ci.mk` and `npm --prefix web` are looked up in the place they name. After `cd web`, a definition in `web/` or in the root is accepted, because a README rarely shows every change of directory, and `-w`, `--filter` and `-r` accept any package of the repository,
- inline-code paths that do not exist, variables in the Configuration table that no env template defines (a commented-out line in the template counts as a definition), badges without evidence, and by-name installs of unpublishable packages,
- unsupported metrics: a coverage target has to match a committed config, and a benchmark number needs committed benchmark output, while throughput, p95/p99 latency, exact test counts, and measured coverage are always rejected, even when the repository commits a report,
- missing required sections, ToC entries that do not match a heading, leftover placeholders, and process labels.

An undefined command, a missing path or variable, an unsupported metric or badge, a by-name install of an unpublishable package, a leftover placeholder, or a missing entry section such as Quick Start or Installation is Critical, and every Critical finding has to be fixed before the README is returned. Process labels are only Standard findings: a README that still contains `Verified` can get `machine_result: PASS`, so that rule rests on the model and on human review.

The linter does not decide the project type itself. Unless the caller passes `--type` (see 4.12), it runs the discovery script and uses its output, so the two agree about what kind of project this is. If discovery cannot determine the type, the section checks cannot run, and the result is `INCOMPLETE` rather than a pass.

A Critical finding blocks delivery, so a false one sends correct work back. Until 2026-12-29 it took the first word after `make` or `npm` as the name and looked only into the root `Makefile` and `package.json`, so correct commands such as `make -j4 test` and `npm --prefix web run build` were Critical findings, and the only way to satisfy it was to remove them. Now a command is reported when nothing in the repository backs it, and left open when there is a concrete reason why it may still be right: the makefile includes a file that is not in the repository, the directory is a placeholder, `yarn tsc` may be the program of an installed dependency, or the README itself names the directory whose `package.json` defines the script. The linter does not report such a command, but it does not pass over it either. It prints the command as `# not checked` with the reason, lists it in the JSON, and leaves C2 and S1 unchecked (see 4.17), so the model has to look it up. A finding can still be wrong: `make install` is reported when `configure` writes the makefile and the repository does not contain it.

Discovery and the linter share one makefile reader, which is in the linter. It also has to read the makefile behind `make -C web`, and with two readers a target could be listed by one and called undefined by the other.

It is a floor, not a full review. It does not read commands in tables or inline code, in a code block without a language label it checks only the first target after `make`, and the only badges it recognizes are GitHub Actions, Codecov, Coveralls, license, npm, and GitHub release badges, so a fake Travis CI badge passes. A command can exist and still do the wrong thing, and a description can be out of date without being invented; the linter finds neither. A clean result means only that no detectable fabrication was found. The section checks also match heading names, not content: in the December 2026 run, 11 of the 18 baseline READMEs were reported as missing their entry section although they showed a working way to get started under another heading.

The skill's own examples have to pass the same check. For every golden README, the tests write a small repository from a hand-written fixture, then run the linter and the scorecard on it. Another test checks that the fixture holds exactly the files, `make` targets, and variables that the example declares as its repo signals. Without it, an example could show a command that its own signals never mention, and the linter would not notice. If the linter rejected one of these examples, the skill would be teaching a pattern that it then penalizes.

### 4.17 The Scorecard Skips What Does Not Apply and Names What a Script Cannot Judge

The scorecard has three tiers: Critical, Standard, and Hygiene. One Critical failure fails the whole README. The other two tiers pass when at least two thirds of their applicable items pass, rounded up. The linter computes the card, and two rules keep the result honest:

- **Items that do not apply leave the denominator.** A library has no structure section, must not invent a configuration section, and cannot show a lint command when the repository has no linter. The earlier flat list counted all three as failures, so a correct library README written from the skill's own template scored 3/6 and missed the bar of 4/6.
- **Items that a script cannot judge are listed, not counted as passed.** These are project-type routing (C4), audience and language (S6), and whether the optional sections are justified (H4). They need a human. The two items about commands (C2 and S1) join them when the linter could not settle a command (see 4.16). A clean run therefore reports `machine_result: PASS` together with `final_result: PENDING_HUMAN_REVIEW`, and a machine failure stays a failure.

## 5. Problems This Design Solves

Combining the current `SKILL.md`, discovery script, linter, key references, and evaluation report, the skill solves the following problems:

| Problem type | Corresponding design | Practical effect |
|--------------|----------------------|------------------|
| README structure does not match repository shape | Project Type Routing | Sections fit the real project type |
| Commands, config, and badges get guessed | Evidence Completeness + no-fabrication | README becomes more trustworthy |
| Internal workflow language leaks into README body | Command Verifiability Gate + hard rule | Readers see documentation, not process logs |
| Badges are fake or incomplete | Badge Detection Gate | Badges become more stable and traceable |
| Long README files are hard to scan | README Navigation Rule | Improves browsing and section discovery |
| CLI README files lack input-output bridging | End-to-End Example Rule | Usage becomes easier to understand |
| Install commands name packages that were never published | Publish signals + linter rule R014 | The documented install command can work |
| Repository code runs without the user asking | Grants limited to the skill's two scripts | Repository commands run only on request |
| The finished README is never compared with the repository | `lint_readme.py` + 3-tier scorecard | Undefined commands in shell blocks and missing inline-code paths are found before delivery |
| README changes are hard to audit | Evidence Mapping + Output Contract | Reviewers can verify sections more easily |
| README files go stale over time | Maintenance Note + Update Triggers | Reduces documentation drift |

## 6. Key Highlights

### 6.1 It Turns README Writing into Evidence Routing Instead of Template Filling

This is one of the deepest upgrades in the skill. It looks at repo facts first, then decides what the README is allowed to say.

### 6.2 Its Anti-Fabrication Rules Are Explicit and Checked by a Script

The real risk in README work is often not omission, but guessing. `readme-generator` makes that risk explicit through `Not found in repo`, evidence mapping, and a linter that compares the draft with the repository. How much this improves on a capable base model is still an open question: the March 2026 evaluation found one invented `docker pull`, while neither arm fabricated anything in the December 2026 A/B run.

### 6.3 Its Separation Between README Body and Process Reporting Is a Key Design Choice

It preserves auditability while keeping `Verified`, `PASS/FAIL`, and similar process language out of the final document.

### 6.4 It Rules the Usability Layer, Not Just the Content Layer

Badges, ToC behavior, and end-to-end examples are all formalized. So the skill improves not only correctness, but also how the README is actually used.

### 6.5 Its Maintenance Notes Push README Work into a Sustainable State

This is not a one-shot deliverable. It leaves future contributors a map of which repository changes should trigger README updates.

### 6.6 Its Real Increment Is README Governance, Not Raw Markdown Ability

The base model was not terrible at classifying project type or fixing obvious stale content. What the skill adds is mostly governance, and two evaluations show this from different sides:

- March 2026, three generation and refactoring scenarios, an earlier version of the skill: all 42 assertions passed with the skill, and 26 passed without it. Nine of the 16 failures were a missing Output Contract, Evidence Mapping, or maintenance section. The rest included a missing ToC, missing badges, and one fabricated command.
- December 2026, six small fixtures with a baseline arm: neither arm fabricated anything. The skilled arm ran discovery and the linter every time and followed the skill's section layout, at about 2.5 times the cost.

In other words, the value shown so far lies in documentation governance. Whether the skill prevents fabrication that a base model would otherwise commit has not been shown yet.

## 7. When to Use It — and When Not To

| Scenario | Suitable | Reason |
|----------|----------|--------|
| Generating a README from scratch for a service, library, or CLI repo | Very suitable | Template routing and repo evidence collection are highly valuable |
| Refactoring an existing README | Very suitable | Anti-pattern detection and evidence recalibration are strong |
| Public open-source project homepage README | Very suitable | The "homepage first" principle fits well |
| Cases that need badges, ToC, and structured maintenance guidance | Suitable | These are core strengths of the skill |
| Chinese or bilingual README generation | Suitable | Bilingual rules can load on demand |
| Monorepo README generation | Suitable | But it should use the monorepo-specific rules |
| Very short internal notes | Not always | Lightweight mode may be enough, or manual writing may be simpler |
| A small, clean repository where only the README text matters | Not always | In the December 2026 A/B run the base model did not fabricate on repositories like this, and the skill cost about 2.5 times as much |
| Java, Ruby, or .NET repository | Limited | Discovery cannot classify these and there are no command snippets for them, so the usual verdict is `DEGRADED` |

## 8. Conclusion

The real strength of `readme-generator` is not that it can produce a smooth-sounding README. It is that it systematizes the engineering judgments that README work usually skips: identify the audience and project type first, collect repository facts before drafting, decide which sections, badges, commands, and examples are actually supported by evidence, check the draft against the repository, and then keep evidence mapping and scorecards outside the README body in a structured companion output, while the maintenance triggers stay in the README.

From a design perspective, the skill embodies a clear principle: **the key to a high-quality README is not writing every familiar section, but making sure every included section has evidence behind it, value for the reader, and a clear reason to be updated when the code changes.** That is why it is especially well suited to README generation, refactoring, and standardization work.

## 9. Document Maintenance

This document should be updated when:

- the Evidence Precedence and Facts vs Results rules, Pre-Generation Gates, Badge Detection, Command Verifiability, Structure Policy, Navigation Rule, End-to-End Example Rule, Output Contract, Quality Scorecard, or `allowed-tools` in `skills/readme-generator/SKILL.md` change,
- the project-type detection, lightweight eligibility, badge-evidence detection, publish signals, governance-file scanning, or degraded-mode logic in `skills/readme-generator/scripts/discover_readme_needs.sh` change,
- the checks, severities, or scoring rules in `skills/readme-generator/scripts/lint_readme.py` change,
- key rules in `skills/readme-generator/references/templates.md`, `language-snippets.md`, `golden-*.md`, `anti-examples.md`, `checklist.md`, `command-priority.md`, `badges-and-governance.md`, `bilingual-guidelines.md`, or `monorepo-rules.md` change,
- key supporting conclusions in `evaluate/readme-generator-skill-eval-report.md` or `evaluate/readme-generator-skill-eval-report.zh-CN.md` change, for example after a new run of `skills/readme-generator/scripts/model_eval.py`.

Review quarterly; review immediately if the project-type routing, Evidence Mapping / Output Contract design, or anti-fabrication rules of `readme-generator` change substantially.

## 10. Further Reading

- `skills/readme-generator/SKILL.md`
- `skills/readme-generator/scripts/discover_readme_needs.sh`
- `skills/readme-generator/scripts/lint_readme.py`
- `skills/readme-generator/scripts/model_eval.py`
- `skills/readme-generator/scripts/tests/COVERAGE.md`
- `skills/readme-generator/references/templates.md`
- `skills/readme-generator/references/language-snippets.md`
- `skills/readme-generator/references/badges-and-governance.md`
- `skills/readme-generator/references/anti-examples.md`
- `skills/readme-generator/references/golden-examples.md`
- `evaluate/readme-generator-skill-eval-report.md`
- `evaluate/readme-generator-skill-eval-report.zh-CN.md`
