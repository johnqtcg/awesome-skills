---
title: go-makefile-writer skill design rationale
owner: awesome-skills maintainers
status: active
last_updated: 2026-12-29
applicable_versions: current repository version
---

# go-makefile-writer Skill Design Rationale

`go-makefile-writer` is a design and refactoring framework for root-level `Makefile`s in Go repositories. Its core idea is: **a Makefile is not just a pile of `go build` and `go test` commands; it is the layer that turns repository entrypoints, target naming, version injection, tool installation, CI alignment, and compatibility constraints into a stable, readable, evolvable command surface.** That is why the skill links `Create/Refactor` mode selection, repository discovery, target planning, Go-version awareness, validation, and structured reporting into one explicit path. It also holds every target to one correctness rule: a target must not report success when its work failed.

## 1. Definition

`go-makefile-writer` is used for:

- creating a new root `Makefile` for a Go repository,
- refactoring an existing `Makefile` with minimal disruption,
- standardizing entrypoints for build, run, test, lint, cover, ci, version, and clean,
- planning predictable per-binary targets from the programs the repository actually contains,
- bringing tool installation, code generation, Docker, and cross-compilation into a single convention set,
- preserving compatibility aliases during refactors so existing usage does not break abruptly,
- reviewing a Makefile change against the same rules.

Its output is not only the `Makefile` content. It also includes:

- the selected mode and its rationale,
- Go version, repository layout, and discovered entrypoints,
- new or updated targets,
- deprecated or aliased targets,
- assumptions and missing tools,
- validation commands actually executed and their results.

From a design perspective, it is closer to a Go repository command-surface designer than to a tool that merely emits Make syntax.

## 2. Background and Problems

The main problem this skill addresses is not "people do not know how to write Makefiles." The deeper issues in Go-repository Makefiles are usually these:

- target naming drifts away from repository entrypoint structure,
- local commands, CI behavior, tool installation, and version injection all evolve separately,
- refactors optimize the file but break the people and scripts that already depend on it.

Without a clear framework, the most common failures cluster into nine categories:

| Problem | Typical consequence |
|---------|---------------------|
| Target naming does not track `cmd/` structure | A single-binary repo starts with `build`, but later has to rename everything when it grows |
| No standardized core targets exist | Teams do not know the canonical entrypoints, and CI drifts from local usage |
| `install-tools` is missing or uses `@latest` | CI becomes non-reproducible and lint/codegen behavior drifts |
| Build targets do not inject version metadata | Binaries become much harder to trace during release and debugging |
| Targets exit 0 although their work failed | CI goes green on a tree that does not compile |
| Test, cover, and lint rules are inconsistent | Developers pass locally but fail in CI for a different reason |
| Refactors rewrite too much | Review becomes harder and existing scripts are more likely to break |
| Renamed targets keep no aliases | Shell scripts, CI jobs, and team habits all break at once |
| Output is unstructured | Teams cannot see what changed, why targets were chosen, or whether validation really ran |

The design logic of `go-makefile-writer` is to make "what are this repository's real entrypoints and compatibility constraints?" explicit before deciding "how should the Makefile be organized?"

## 3. Comparison with Common Alternatives

It helps to compare the skill with a few common alternatives:

| Dimension | `go-makefile-writer` skill | Asking a model to "write a Makefile" | Manually maintaining a Makefile over time |
|-----------|----------------------------|--------------------------------------|-------------------------------------------|
| `cmd/`-semantic target naming | Strong | Weak | Medium |
| `Create/Refactor` distinction | Strong | Weak | Weak |
| Backward compatibility | Strong | Weak | Medium |
| Tool installation and version pinning | Strong | Weak | Weak |
| `ci` target standardization | Strong | Medium | Medium |
| Version-injection discipline | Strong | Medium | Medium |
| Targets fail when their work failed | Strong | Weak | Depends on the maintainer |
| Output Contract | Strong | Weak | Weak |
| Anti-pattern avoidance | Strong | Weak | Weak |

Its value is not only that it can generate a runnable `Makefile`. Its value is that it turns Makefile design from a loose command collection into a standardized repository entrypoint layer.

## 4. Core Design Rationale

### 4.1 It Separates Create and Refactor Up Front

The first step in `go-makefile-writer` is not writing content. It is selecting `Create` or `Refactor`.

This is a very important design choice because:

- a new `Makefile` has no compatibility burden, so a complete target system can be generated,
- an existing `Makefile` introduces a different problem: not "can this be made prettier?" but "can this be improved without breaking the ways people already use it?"

That is why Refactor mode explicitly requires:

- minimal diffs,
- preserving useful existing targets,
- keeping aliases when names change,
- comparing target lists before and after.

This shows that the skill does not treat generation and refactoring as the same task. It treats compatibility cost as part of the design itself.

### 4.2 Entrypoint Discovery Comes First, and It Asks the Toolchain

The skill runs `scripts/discover_go_entrypoints.sh` before it plans any target. The script asks `go list` which packages are named `main`, wherever they live, because a file named `main.go` may declare any package and a program's file may be named anything. For each program it prints:

- `kind`,
- `name`,
- `target_name`,
- `dir`,
- `confidence`.

The value of this design is that target naming becomes repository-driven instead of improvised. In particular, layouts such as:

- `cmd/api/main.go`,
- `cmd/consumer/sync/main.go`,
- `cmd/cron/cleanup/main.go`,

map systematically to:

- `build-api`,
- `build-consumer-sync`,
- `build-cron-cleanup`.

Two details decide whether the result can be trusted:

- **`confidence`** separates `confirmed` rows, which `go list` reported, from `candidate` rows, which are filename guesses made where the toolchain could not be asked. Only confirmed rows become build targets directly; candidates go to the user for confirmation.
- **The exit status** separates "there are no programs" (0) from "could not find out" (4). Without that distinction, a program whose build cache is unreadable looks like a library and loses every build target it should have had.

`go list` also answers only for the current platform. The script therefore asks again for the other platforms and lists a program this machine cannot build as `# host-excluded`, so its target can set the right `GOOS` or `GOARCH` instead of disappearing.

An exit status of 0 still needs a second look, because some programs appear only on an `# excluded` line. Such a line names a `package main` file that no platform builds by default. Under `//go:build ignore` it is a script for `go run` and gets no target. Under any other tag it is a program that needs `-tags`, so the skill asks the user before it generates a target.

If the script cannot run at all, the fallback is `find cmd -name main.go -type f`, and every result counts as a candidate.

### 4.3 Naming Follows `cmd/` by Default and Yields to an Existing Convention

`go-makefile-writer` maps target names from `cmd/` semantics:

- `cmd/<name>` → `build-<name>` / `run-<name>`,
- `cmd/<kind>/<name>` → `build-<kind>-<name>` / `run-<kind>-<name>`.

This is an expansion strategy. If a single-binary repository starts with `build` / `run`, then once the repo grows into multiple binaries, two problems appear:

- the old names lose semantic value,
- CI scripts, shell usage, and team habits all have to be renamed.

So the naming rule does not mainly solve "cleaner style." It solves "the repository can grow from simple to complex without forcing a naming reset." In the March 2026 evaluation, the model without the skill already used per-binary names in the multi-binary repositories, but fell back to `build` / `run` in the single-binary one, which is exactly where a later rename would hurt.

The skill still classes this mapping as a template convention, not a correctness rule. When a repository already has its own naming, the skill matches that instead.

### 4.4 The Core Target Set Is Standardized, and Project Shape Decides What Applies

During target planning, the skill establishes a core target set:

- `help`,
- `fmt`,
- `tidy`,
- `test`,
- `cover`,
- `vet`,
- `lint`,
- `clean`,

and adds the two gates `ci` and `check-fast` (see 4.6), together with the two checks they need beyond this core set, `fmt-check` and `cover-check`. A repository with programs also gets `version`, `build-all`, and a `build-*` and a `run-*` target for each program. The skill then adds common enhancements when the repository actually needs them, such as:

- `install-tools`,
- `check-tools`,
- `generate` / `generate-check`,
- `swagger`,
- `test-api-integration`,
- `fuzz`,
- `vuln`,
- `bench`,
- `docker-build` / `docker-push`,
- `build-linux` / `build-all-platforms`.

The value of this layer is that it turns Makefiles from "whatever commands this repo happened to collect" into "predictable team entrypoints." The March 2026 evaluation advantage around `ci`, `tidy`, and `install-tools` is fundamentally a result of this standardized target set. Some names are also shared across skills: `test-api-integration` is the exact name that `api-integration-test` and `go-ci-workflow` use.

Not every repository can use the full set, so the skill asks what the repository is before it applies the list:

- a library has no binary, so it gets no `build-*`, `run-*`, or `version` target and no version injection,
- a program that builds only on another platform keeps its target, with `GOOS` / `GOARCH` set explicitly,
- a cgo project drops the static-build defaults and keeps `CGO_ENABLED=1`.

Skipping this question is how a generated Makefile ends up demanding things the project cannot supply.

### 4.5 It Emphasizes `install-tools` and Version Pinning So Strongly

In many baseline Makefiles, the lint target either:

- omits tool installation entirely,
- or auto-installs with `go install ...@latest` during execution.

`go-makefile-writer` is deliberately strict about reproducibility, so it strongly prefers patterns such as:

- a separate `install-tools` entrypoint with pinned versions,
- reusing the pin the repository already has, for example in a CI workflow or `.tool-versions`, before choosing a new one,
- downloading the golangci-lint installer from the same tag as the binary, because pinning the version while running whatever `HEAD/install.sh` is today leaves the installer mutable,
- a `check-tools` target or equivalent clear failure guidance for missing tools.

This matters because it solves CI reproducibility, not just one-off local usability. The evaluation report shows clear separation in this area in most scenarios, which also reveals one of the skill's biggest strengths: it knows that some targets exist primarily to support repeatable engineering workflows, not just runnable commands.

### 4.6 The `ci` Target Is Treated as a First-Class Entry Point

The skill treats `ci` not as an optional alias, but as the canonical local mirror of the real CI pipeline. When the pipeline runs a different set, `ci` follows the pipeline.

By default it includes:

- `fmt-check`,
- `vet`,
- `lint`,
- `cover-check`,

and, when the repository generates code:

- `generate-check`.

Two omissions are deliberate. `test` is not listed because `cover-check` already runs the full `-race` suite, so listing it would run every test twice. `vuln` is not listed because govulncheck downloads the vulnerability database, so a local `make ci` would need network access; CI runs it on push and on a schedule instead.

`go vet` and golangci-lint skip a test file behind a build tag such as `integration` unless the tag is passed. When a repository has such files, the rule is therefore to list their tags once, in `TEST_TAGS`, and to pass them in `vet` and `lint`; `complex-project.mk` does this, and `go-ci-workflow` relies on it. Otherwise, a change that breaks the tests would pass `ci` and could be merged unnoticed. A repository without such files needs neither the variable nor the flags.

This is a mature design choice because `make ci` solves a concrete problem: can a developer reproduce the CI gate locally before pushing? It is not decorative. It is the bridge between local development and CI enforcement.

The second gate, `check-fast`, is for coding agents. An agent's Stop hook runs it before the agent may declare the work done, so it leaves out lint and coverage for speed. It still does not accept exit status 0 as proof, because `go test` also exits 0 when no test ran. The target therefore requires at least one top-level `--- PASS:` line.

### 4.7 Version Injection Is the Default for Programs Without Their Own Version Mechanism

`go-makefile-writer` uses `-ldflags` in the build targets to inject:

- `version`,
- `commit`,
- `buildTime`.

This solves binary traceability during release and incident work. The point here is not to make the build command more elaborate; it is to make the output artifact accountable.

The base model already adds this injection by itself: it did so in all three scenarios of the March 2026 evaluation. What the skill adds is the limits and the check:

- a library has no binary to stamp, and a program that already has a version mechanism should not get a second, competing one,
- `-X` does nothing, and reports no error, when the variable path is wrong,
- validation therefore runs the built binary's own version output, because `make version` only prints the Make variables.

`buildTime` is not the moment of the build. It comes from `SOURCE_DATE_EPOCH`, which defaults to the time of the last commit, because with the current time identical source would produce a different binary on every build. The templates also pass `-trimpath`, so that the location of the checkout does not end up in the binary.

### 4.8 Refactor Mode Preserves Aliases and Target Diffs

When operating on an existing Makefile, the skill requires:

- snapshotting the old target list first,
- verifying that critical old targets still work or have aliases,
- reporting deprecated or aliased targets explicitly.

This is a strong sign of evolution-aware design. Many Makefile refactors fail not because the new design is bad, but because:

- shell scripts still call old targets,
- CI jobs still reference old names,
- documentation and habits lag behind.

So in Refactor mode, the skill protects more than file contents. It protects the repository's surrounding execution ecosystem.

### 4.9 Go Version Awareness Is a Separate Rule Layer

The skill requires reading the `go` directive from `go.mod` and making conservative decisions based on it. For example:

- `< 1.16` changes tool-install strategy,
- `>= 1.18` makes workspaces (`go.work`) and fuzzing available,
- `>= 1.20` allows `go build -cover` with `GOCOVERDIR`, so an integration-coverage target becomes possible,
- `>= 1.22` has no direct Makefile behavior change but should still be recorded in output,
- `>= 1.24` adds the `tool` directive, which pins tools in `go.mod` without an `install-tools` target.

What counts is the toolchain that runs `make`, not only the `go` directive: Go 1.26.1 ran a `tool` entry in a module that declared `go 1.23`. When `go.mod` cannot be read, the skill records the version as unknown and uses no version-specific features.

This layer is worth preserving even though the evaluations did not test version differences. The reason is simple: Makefiles are long-lived assets, and version-sensitive assumptions become costly later if they are baked in incorrectly. The skill is showing maintenance awareness here, not just immediate task completion.

### 4.10 Monorepo Support and Explicit Targets Coexist

`go-makefile-writer` supports monorepo or multi-module layouts, yet also explicitly resists over-dynamic Make metaprogramming.

Layout detection asks the toolchain first. `go env GOWORK` can answer with a path, an empty string, or the literal `off`, and only a path means a workspace; a file search for `go.mod` is the fallback. Aggregate targets such as `test-all` fail when the module list is empty, because zero modules means detection broke, and a loop over nothing would report success.

These two ideas are not in conflict. The real design position is:

- when the repository gets more complex, add aggregate targets and module-level targets,
- but when explicit targets are clearer, do not sacrifice readability for DRY-heavy `eval/call/define` tricks.

In the multi-binary scenario of the March 2026 evaluation, the model without the skill used `$(eval $(call ...))` templates, while the skill kept explicit per-binary targets. The optimization target is readability and debuggability, not Make cleverness. This is a default rather than a correctness rule: in the September 2026 check, the report judged a dynamic pattern rule written without the skill to be arguably the better design for the monorepo.

### 4.11 Validation-Bound Output Contract

`go-makefile-writer` requires reporting:

- mode,
- Go version / layout / entrypoints,
- changed files,
- new / updated targets,
- deprecated / aliased targets,
- assumptions / missing tools,
- validation commands executed.

It also requires actually running:

- `make help`,
- `make test`,
- one representative `build-*`, when the repository has a program,
- the built binary's own version output, when version injection was added,

and, when reasonable:

- a `run-*` target,
- `make lint`,
- `make ci`.

Not all of these commands run without asking. The skill pre-approves checks such as `make test`, `make vet`, and `make check-fast`, but not `make build-*`: in Refactor mode the Makefile belongs to the user, and a target of theirs such as `build-and-push` would match the same pattern.

The value here is that "write a Makefile" becomes a validated engineering change, not just a text-generation task. The evaluation also shows this clearly: baseline models can often produce a decent `Makefile`, but they usually do not add the auditable delivery layer around it.

### 4.12 A Target Must Not Report Success When Its Work Failed

The skill treats this as its strictest rule, because a build script that exits 0 after an internal failure is worse than no script: CI goes green on a broken tree. Several recipes the skill itself shipped earlier had this defect. The rules now name the shapes that leak, for example:

- `test -z "$(gofmt -l .)"` passes a file that does not parse, because `gofmt` then prints nothing to stdout and exits 2,
- `curl … | sh` succeeds when the download fails, because a pipeline reports only its last command and `sh` with no input exits 0,
- a `for` loop reports only its last iteration, so a working second binary hides a broken first one,
- `go vet` exits 0 with findings when it inherits `GOFLAGS=-json`.

Every recipe must also be correct in two shells. `.SHELLFLAGS := -euo pipefail -c` takes effect only on GNU make 3.82 and later, and the 3.81 that macOS ships ignores it without a warning. The same Makefile therefore runs with those flags on Linux CI and without them on a Mac.

This effect has been measured, but only on a small sample, with one run per repository. In the September 2026 check, two of the five test repositories were also run without the skill, and nine of the ten assertions came out the same. The one that differed was `fmt-check` on a file that does not parse: it failed, as it must, in all five runs with the skill, and exited 0 in both runs without it.

The regression suite holds the skill to the same rule. It extracts every recipe from `SKILL.md`, the guides, and the golden files. Recipes that could hide a failure, such as `fmt-check`, `cover-check`, `install-tools`, `vet`, and every loop over a list, are run against a case that must pass and a case that must fail. Recipes made only of single commands are checked for that structure instead, because `make` already fails when such a command fails.

### 4.13 Every Rule States Its Force

Each rule in the Rules section of `SKILL.md` carries one of three tags:

- `[C]` correctness: breaking it produces a Makefile that lies about success or does not work,
- `[D]` recommended default: right for most Go repositories, but a project may have a real reason to differ,
- `[T]` template convention: the template's house style, which yields to the repository's own.

"We always add a `version` target" and "a target must not exit 0 when its work failed" are different kinds of claims. The tags tell a reviewer which deviations are defects and which are taste. When a project contradicts a `[D]` rule, the skill follows the project and records the deviation; when it contradicts a `[C]` rule, the skill reports a defect.

## 5. Problems This Design Solves

Combining the current `SKILL.md`, quality guide, golden examples, discovery script, and evaluation report, the skill addresses the following problems:

| Problem type | Corresponding design | Practical effect |
|--------------|----------------------|------------------|
| `cmd/` layout and target names drift apart | Entrypoint discovery + naming convention | Produces stable, scalable target names |
| Targets report success on a broken tree | Error Propagation rules + tests that run the recipes able to hide a failure | A failed check fails the target |
| A repository gets targets it cannot use | Project shape table + discovery exit status | The target set matches what the repository can build |
| Local entrypoints are inconsistent | Core target set + `ci` target | Gives teams predictable standard entrypoints |
| Tool installation is not reproducible | `install-tools` + pinned versions | Keeps CI and local tool behavior stable |
| Binaries lack build metadata | `-ldflags` version injection | Improves release and incident traceability |
| Refactors break existing scripts | Refactor mode + aliases | Reduces rename and convergence cost |
| Makefiles become too dynamic to read | Anti-pattern rules + golden examples | Prefers explicit, maintainable structure |
| Version-sensitive behavior is ignored | Go Version Awareness | Avoids mismatched Make rules |
| Changes are hard to audit | Output Contract + validation report | Makes entrypoints, assumptions, compatibility, and verification visible |

## 6. Key Highlights

### 6.1 It Treats the Makefile as the Repository's Standard Entry Surface

This is the core positioning of the skill. A Makefile is not just a command container; it is the shared contract for build, test, lint, run, and ci entrypoints.

### 6.2 `cmd/`-Semantic Naming Avoids a Later Rename

The rule is simple, but its long-term scaling value is high: names chosen for the first binary still work when the second one arrives.

### 6.3 Its Compatibility Discipline in Refactor Mode Is Strong

Minimal diffs, target aliases, and before/after target comparisons show that it is not "rewriting" in refactor scenarios; it is doing controlled convergence.

### 6.4 It Has Strong Engineering Awareness of CI Reproducibility

`install-tools`, version pinning, `ci` alignment, and `check-tools` work together to ensure the Makefile is not merely locally usable, but reproducible over time.

### 6.5 The Combination of Golden Examples and Anti-Patterns Is Effective

The skill gives positive templates and also clearly says which Make techniques to avoid. That dual-sided constraint is stronger than providing templates alone.

### 6.6 The Current Version Adds Value Mainly Through Constraints, Not Just Generation

The base model can already write a Makefile that runs, so the skill's value lies in what it constrains. Two evaluations show this from different sides, both on earlier versions of the skill:

- March 2026, three generation and refactoring scenarios: 42 of 42 assertions passed with the skill and 29 of 42 without it. The gaps were mainly in naming, tool pinning, `ci` targets, and the Output Contract.
- September 2026, five small Go repositories, two of them also run without the skill: only one of the ten assertions came out differently, namely whether `fmt-check` fails on a file that does not parse. This round did not cover tool pinning or the Output Contract.

A behaviour grader now exists for comparing runs with and without the skill, but no live comparison has been graded with it yet.

## 7. When to Use It — and When Not To

| Scenario | Suitable | Reason |
|----------|----------|--------|
| Creating a new root Makefile for a Go repository | Yes | This is the core use case |
| Refactoring a mediocre but already-used Makefile | Very suitable | Refactor mode and alias handling are valuable here |
| A Go library with no programs | Yes | The target set leaves out the build, run, and version targets |
| A multi-binary Go service | Very suitable | `cmd/`-semantic target planning is especially helpful |
| A repo with Docker, code generation, or cross-compilation | Yes | The skill already includes those patterns |
| A monorepo or multi-module Go repo | Yes | But it requires the extra layout handling path |
| A non-Go project | No | That is outside the skill's scope |
| A temporary situation where only two or three commands are needed | Not always | The structural benefits of a Makefile may be limited |

## 8. Conclusion

The real strength of `go-makefile-writer` is not that it can produce a `Makefile` with `.PHONY`. It is that it systematizes the engineering judgments most often skipped in Go repository command design: identify entrypoints and layout first, then choose naming rules, a standard target set, version-injection and tool-installation strategy, make every target fail when its work failed, and in refactor scenarios also preserve minimal diffs and backward compatibility, and finally explain the result through structured output plus real validation.

From a design perspective, the skill embodies a clear principle: **a good Makefile is not one that contains the most commands; it is one whose entrypoints stay stable, whose semantics stay clear, whose CI usage stays reproducible, whose results can be trusted, and whose structure does not collapse when the repository evolves.** That is why it is especially well suited to creating and converging Go Makefiles.

## 9. Document Maintenance

This document should be updated when:

- the Execution Modes, Workflow, Rules, Go Version Awareness, Monorepo Support, Output Contract, or Anti-Patterns in `skills/go-makefile-writer/SKILL.md` change,
- key rules in `skills/go-makefile-writer/references/makefile-quality-guide.md` change around target sets, tool pinning, `ci` behavior, version injection, or backward compatibility,
- the standard structure reflected in `skills/go-makefile-writer/references/golden/simple-project.mk` or `golden/complex-project.mk` changes,
- the output fields, exit codes, classification logic, or target-suffix generation logic in `skills/go-makefile-writer/scripts/discover_go_entrypoints.sh` change,
- key supporting conclusions in `evaluate/go-makefile-writer-skill-eval-report.md` or `evaluate/go-makefile-writer-skill-eval-report.zh-CN.md` change.

Review quarterly; review immediately if the naming rules, refactor compatibility strategy, or golden examples of `go-makefile-writer` change substantially.

## 10. Further Reading

- `skills/go-makefile-writer/SKILL.md`
- `skills/go-makefile-writer/references/makefile-quality-guide.md`
- `skills/go-makefile-writer/references/pr-checklist.md`
- `skills/go-makefile-writer/references/golden/simple-project.mk`
- `skills/go-makefile-writer/references/golden/complex-project.mk`
- `skills/go-makefile-writer/scripts/discover_go_entrypoints.sh`
- `skills/go-makefile-writer/scripts/eval/grade_makefile.py`
- `skills/go-makefile-writer/scripts/tests/COVERAGE.md`
- `evaluate/go-makefile-writer-skill-eval-report.md`
- `evaluate/go-makefile-writer-skill-eval-report.zh-CN.md`
