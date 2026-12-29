---
title: git-commit skill design rationale
owner: awesome-skills maintainers
status: active
last_updated: 2026-12-29
applicable_versions: current repository version
---

# git-commit Skill Design Rationale

`git-commit` is a safety workflow that turns the act of committing into an engineering process. Its core idea is: **a commit is a quality gate that should pass preflight checks, staging review, secret scanning, quality verification, and result reporting before it goes through.** That is why it uses a seven-step serial workflow instead of a bare `git add` + `git commit`. A gate that could not finish its check counts as failed, never as passed.

## 1. Definition

`git-commit` is a safety-enhanced commit skill. Before executing a commit, it validates repository state, identifies the staging scope, scans for secrets, runs the quality gate of every ecosystem in the staged change, and writes a Conventional Commits message. The message follows the repository's own convention when there is one, and an English Angular default when there is not. After the commit, it outputs a structured report.

Only the user can start it. The frontmatter sets `disable-model-invocation: true`, because a commit is an operation with side effects.

## 2. Background and Problems

The skill is not solving "developers don't know how to write a commit message." It is solving "teams treat committing as a throwaway action."

Without guardrails, failures tend to cluster into six categories:

| Problem | Typical consequence |
|---------|---------------------|
| Committing while the repository is in a bad state | Unresolved conflicts, or a half-finished rebase or merge, end up in the commit |
| Staging scope out of control | Unrelated changes, temp files, and submodule pointer updates sneak into the commit |
| Secrets not caught | API keys, private keys, and database URIs land in version history |
| No quality checks before committing | Broken changes reach the main branch without tests, lint, or vet ever running |
| A check that could not run is taken for a check that passed | A broken scanner prints nothing, and the commit goes through as if the scan were clean |
| Message looks correct but the semantics are wrong | Invented scopes, overly long subjects, multiple intents packed into one commit |

The design philosophy is to move these common failure points forward as mandatory gates, each with clearly defined inputs, pass/fail conditions, and a clean failure exit.

## 3. Comparison with Common Alternatives

Before diving into the design, a quick high-level comparison helps establish what gap the skill fills:

| Dimension | `git-commit` skill | Plain `git add && git commit` | commitlint / hook only |
|-----------|--------------------|-------------------------------|------------------------|
| Preflight checks | Strong | Weak | Weak |
| Staging scope control | Strong | Weak | Weak |
| Secret scanning | Strong | Manual | Medium |
| Multi-ecosystem quality gates | Strong | Often skipped | Medium |
| Message convention | Strong | Inconsistent | Strong |
| Handling mixed-intent commits | Strong | Weak | Weak |
| Post-commit receipt | Strong | Weak | Weak |

The skill is not a replacement for hooks. It fills the layer that comes *before* hooks — the structured, interactive commit decision process that hooks alone cannot provide.

## 4. Core Design Rationale

### 4.1 Seven Steps in Series

The main workflow is:

```mermaid
flowchart LR
  A[Preflight] --> B[Staging]
  B --> C[Secret/sensitive-content gate]
  C --> D[Quality gate]
  D --> E[Compose commit message]
  E --> F[Commit]
  F --> G[Post-commit report]
```

The order is not arbitrary. It follows a strict principle: the cheaper, the more foundational, the earlier it runs.

1. `Preflight` checks whether the repository is in a committable state.
2. `Staging` clarifies what is actually going into this commit.
3. `Secret/sensitive-content gate` intercepts high-risk content before any quality checks run.
4. `Quality gate` validates only the content that is already confirmed for commit.
5. `Compose commit message` comes after all the gates, because the message must be grounded in known scope, known intent, and known check results.
6. `Commit` checks the exact subject line that is about to be committed, and commits only if it passes.
7. `Post-commit report` ensures the workflow has a complete ending, not just a silent success.

This ordering solves two practical problems:

- Prevents wasted effort on the wrong object. If the repository is mid-rebase, there is no point discussing the message.
- Prevents after-the-fact fixes. Discovering a leaked secret after committing is far more costly than catching it before.

### 4.2 Preflight Is a Hard Gate

`git-commit` checks for unresolved conflicts and for unfinished operations (rebase, merge, cherry-pick, revert) right at the start, and stops if it finds either. The underlying insight is: **many commit accidents are not caused by bad code content — they are caused by bad repository context.**

The value of these checks is threefold:

- They are cheap — a handful of deterministic Git commands.
- A single failure makes every subsequent step meaningless.
- They significantly reduce the chance of mistaking a mid-operation Git state for a clean working tree.

Preflight is not a nice-to-have. It is a commit eligibility check.

A detached `HEAD` is not a stop condition. Stopping there was a false positive, so the skill proceeds and notes the detached state in the report.

Two details keep the checks reliable:

- The state files are located with `git rev-parse --git-path` instead of being read under `.git/`, so the check also works in a linked worktree.
- The conflict check (`--diff-filter=U`) is judged by what it prints, not by its exit code, because the command exits 0 with or without conflicts.

### 4.3 Staging Is Its Own Layer

Many commit tools assume the user has already staged the right things. `git-commit` rejects this assumption and treats staging analysis as a distinct, non-trivial problem.

Five important design decisions here:

| Decision | Reasoning |
|----------|-----------|
| Files that are already staged, but that the user did not ask to commit → stop and ask | Otherwise they would slip into this commit without the user noticing |
| More than 8 changed files → list all files and ask for confirmation, unless the user has already authorized that exact set | The more files there are, the easier it is to miss details and accidentally include the wrong ones; a question the user has already answered is not asked again |
| Group changes by logical intent, not by file list | A good commit unit is "one logical intent," not "a set of files" |
| Use `git add -p` when a single file contains multiple intents | Prevents staging granularity from being too coarse |
| Put unstaged and untracked changes aside with `stash-guard.sh` while the quality gate runs | Ensures the gate validates what will actually be committed, without discarding local work |

**On the eight-file threshold:** a fixed number makes it predictable when the skill asks for confirmation. With more than 8 changed files it asks, apart from the exception in the table; with 8 or fewer it goes straight to reading the diffs. The model does not decide case by case whether to ask.

The standout detail here is the isolation around the gate. It reflects mature engineering judgment: **pre-commit tests should validate what is about to be committed, not a working tree that still contains unstaged changes mixed in.** `stash-guard.sh` stashes the other changes with `--keep-index --include-untracked`, runs the gate, and restores them on every exit path, whether the gate passed, failed, timed out, or was interrupted.

When it cannot isolate or restore cleanly, it stops instead of guessing:

- Some changes cannot go into a stash, such as edits inside a submodule or in a file marked `assume-unchanged`, which git does not look at. The gate then does not run, and the script exits 2.
- If tracked files changed while the gate ran, for example because a formatter rewrote them, the script does not reset the working tree, because that would destroy those edits. It keeps the stash and prints how to restore it.
- If restoring causes a conflict, the stash is also kept. The working tree may then hold only part of the changes, so the printed instructions have to be followed.

Before the first commit, `git stash` cannot work at all, because it needs a commit to stash against. If changes are left over, the script then does not run the gate, changes nothing, and exits 2. It names two ways out: stage, move away, or ignore the leftovers, or, if the user agrees, create an empty first commit. Running the gate in a temporary copy of the staged files was tried and dropped. Packages installed in an ignored folder can point back to the user's own files, so the gate tested the unstaged code and passed a broken stage. And `uv run`, which installs the project again, left the user's own environment broken.

### 4.4 Secret Scanning Uses Regex Plus Layered Triage

Manual diff review misses tokens, private keys, and connection strings. Broad regexes alone generate too many false positives. `git-commit` does not choose between these two approaches — it combines them:

1. `secret-scan.sh` casts a wide net. It runs `gitleaks` when that is installed, and always runs its own rules, which look for filenames such as `.env` or `*.pem`, known credential shapes, and sensitive key names followed by `:` or `=`.
2. Each match is then checked against four rule layers: allowlist, test data files, documentation, comments. Only an entry in the committed `.commit-secret-allowlist` dismisses a match. The other three lower its confidence, and the match is still reported.
3. High-confidence matches block the commit. Downgraded matches wait for a human decision and are never dropped silently.

Test data, documentation, and comments do not clear a match by themselves, because real keys do get committed into tests and docs.

This design balances security against usability:

- Scanning without triage buries users in false positives and they stop trusting the tool.
- Triage without scanning lets genuinely dangerous content slip through unnoticed.

Four details of the script matter here:

- Exit 0 means that the scan completed. Exit 2 means that it could not, for example because `gitleaks` crashed or because this host's awk cannot match the patterns. The skill treats exit 2 as a failed gate, never as a clean scan.
- The allowlist is read from `HEAD`. An entry that is only staged is ignored, so a commit cannot authorize the secret that it introduces.
- Only added lines are scanned, so removing a leaked secret is never blocked.
- Matches and the lines around them are cut before they are printed. A short secret with no sensitive key name next to it still prints, so the output helps with triage but is not safe to paste into a public channel.

Binary files and high-entropy strings are outside the script's own rules. They need `gitleaks` or `detect-secrets`.

### 4.5 Quality Gates Are Split into Reference Files

`git-commit` does not stuff Go, Node, Python, Java, and Rust quality checks into the main skill file. They live in separate `references/quality-gate-*.md` files instead.

This is a deliberate tradeoff with three benefits:

| Goal | Benefit |
|------|---------|
| Keep the main skill small | The main file stays focused on the universal commit workflow |
| Load on demand | Only the gates for the ecosystems in the staged change get loaded |
| Independent maintenance | Each language gate can evolve without touching the main workflow |

More importantly, the decision of *which gate to run* is not left to the model's judgment. `detect-ecosystems.sh` applies deterministic rules: look at the extensions and dependency manifests of the staged files, count staged files per ecosystem — deletions included, since a removed file still changes what compiles — and list every ecosystem found, largest first. The skill runs the gate for each of them, so one TypeScript file among five Go files still gets its Node checks. The goal is not cleverness — it is reproducibility.

Judgment comes in only when the script finds nothing. Its marker list is not exhaustive, so if the change clearly belongs to an ecosystem, the model picks that gate and says so in the report. Otherwise the skill tries `make test` or `make check`, and if that is not possible either, it reports `quality gate: not detected`. Exit 2 is not the same as an empty list: it means that the script could not tell, and it is never treated as "nothing to gate." Where the repository wraps its checks in a Makefile, the wrapper takes precedence over the raw commands.

The Go, Java, and Rust gate files avoid a similar trap when they narrow down which tests to run. If only a manifest such as `pom.xml` or `Cargo.toml` is staged, selecting tests by changed source files selects nothing, and the gate would pass without testing anything. In that case they run the full suite. The same goes for part of the stage: a file that cannot be traced to a module is named in the output, and the full suite runs too. Before December 2026 such a file dropped out of the list without a word whenever another staged file did have a module.

These snippets also read the staged paths unescaped and keep each path in one piece. With git's escaped paths, no file in a module with a Chinese name could be traced to its module. Packages, directories, and test files that the commit deletes are left out of the list, because a command that names them fails.

Two details of the Go gate exist because the plain commands stay silent. `go build ./...` writes an executable into the repository when the module is a single `main` package, so the gate builds with `-o /dev/null`. Files behind a build tag are skipped by `go build`, `go vet`, and `go test`, so a change could break the integration tests and still pass; the gate lists the constraints in use and runs `go vet` once more for each alternative in them.

### 4.6 Message Generation Is Strictly Constrained

The first step is to look for the repository's own convention: a commitlint configuration, a `.gitmessage` template, or commit rules in `CONTRIBUTING` or `AGENTS.md`. If there is one, its types, language, and subject length replace the defaults, which are Angular types, English, and 50 characters.

The skill then enforces two hard constraints on the commit message:

- Total subject length must fit the repository's own limit, defaulting to ≤ 50 characters when the repository declares none.
- A scope may only appear if it has already been established in the commit history — otherwise, omit it entirely. The one exception is a repository that has no established convention yet, described below.

Each constraint addresses a distinct common failure:

| Constraint | Problem it solves |
|------------|-------------------|
| ≤ 50 characters by default | Prevents the subject from becoming a compressed summary paragraph, while still deferring to a commitlint/`CONTRIBUTING` limit when the repository sets one |
| No invented scopes | Prevents messages that look structured but actually introduce incorrect taxonomy |

The no-invented-scope rule deserves emphasis. Many tools encourage the model to always fill in a scope. `git-commit` runs `resolve-scope.sh` instead. A scope counts as established when it was used at least 3 times in the last 50 commits, and it is used only if it also matches a staged path. If the change touches two established scopes, none is used. This is a deliberate rejection of fake-structured output.

The April 2026 revision tightens this further in two places:

- **Bootstrap scope only before a convention is established**: if fewer than 10 of the last 50 commits are conventional commits, the skill may infer a scope from the deepest stable staged directory after stripping generic path segments such as `src`, `pkg`, `internal`, `service`, `services`, `module`, `package`, `component`, and `testdata`. This fixes the "new repo can never establish a scope" failure mode without allowing free-form scope invention in repositories that already have a convention.
- **Executable subject guard**: the skill now requires a shell-level length and trailing-period check before `git commit` runs, so the limit is enforced by a concrete command path, not by model self-discipline alone. Two later changes improved the check: since July 2026 it uses the repository's own limit when there is one, and since December 2026 it counts characters, not bytes, so a Chinese subject gets the same result in every locale.

The rest of this section records, round by round, how the bundled scripts were hardened in September 2026. It covers all of the scripts, not only the message; the other sections describe how they behave today.

The September 2026 revision came out of an external review that reproduced four
defects in the shipped scripts. Each fix is pinned by a test that fails against
the previous version:

- **Deletions reach the ecosystem detector.** `--diff-filter=d` excluded them, so
  removing an imported `helper.py` alongside a JavaScript edit selected only the
  Node gate — while the Python package no longer imported. A deletion is the
  change most likely to break a build, so it must select its gate.
- **Reads fail closed.** `git diff | awk` reports awk's exit status, so a failed
  git read produced empty output and exit 0 from both the secret scanner and the
  ecosystem detector — indistinguishable from "no secrets" and "no ecosystem".
  Both now check each read and exit 2, because *unknown* is not *none*.
- **Keyed secrets are also recognised after `:` and in upper case.** The old pattern
  required a literal lowercase key followed by `=`, so `"password": "x"` in JSON
  and `PASSWORD =` in a properties file were invisible — and, being undetected,
  were also printed verbatim in the context lines around a neighbouring finding.
  Matching is now case-insensitive over `:` and `=`, and context lines are masked
  by the same rule. The residual risk (a short unkeyed literal) is documented in
  SKILL.md rather than covered by a promise the code cannot keep.
- **Timeout escalates past TERM.** GNU `timeout` without `--kill-after` returns
  124 while a TERM-ignoring command keeps running — the coreutils manual
  demonstrates exactly this. The enforcer now probes for `-k` and passes it, so
  a timeout means the process group is genuinely dead. GNU reports 137 in that
  case; since the fourth round, the enforcer turns it into 124.

The same revision moved scope resolution out of prose and into
`scripts/resolve-scope.sh`. The rules were purely mechanical — count, threshold,
strip, match — yet leaving them as prose forced the golden tests to re-derive
them in Python, so those tests only ever proved that one implementation agreed
with another. Driving the shipped script against real repositories replaced that
tautology. The move also allowed a rule the prose could not express cleanly: a
canonical scope is adopted only when **no second canonical scope** appears in the
staged set, so a commit spanning `auth/` and `billing/` is left unscoped instead
of being labelled with whichever scope is more frequent.

A second review round in September 2026 found that the first round had fixed the
reported instances rather than the underlying classes. Four more defects, all
reproduced before being accepted:

- **Paths were read in git's display form.** `--name-only` honours
  `core.quotePath`, so `源码/配置.py` arrived as `"\346\272\220…"`. The extension
  parsed as `py"`, `*.pem` stopped matching, and a stage of CJK-named sources
  detected no ecosystem at all — silently skipping the gate. All three scripts now
  read `-z` (raw, NUL-separated) and the patch stream runs under
  `-c core.quotePath=false`, so a finding is labelled with a path `git show` can
  actually open. Never hand a matcher the string git escaped for a terminal.
- **Only the git stage was checked.** The first round checked git's exit status
  but left the classifier unchecked, so a broken `awk` still exited 0 having
  printed nothing — the exact shape of a clean scan. `set -o pipefail` plus a
  status check on every pipeline means each failing stage now reports itself.
  *Could not tell* is not *nothing found*.
- **Detection and redaction were conflated.** One function decided both whether a
  line was a finding and where to cut it, so the 20+ character blob rule could
  only run as a fallback: `SESSION=<40 chars> password = x` cut at `password` and
  printed the session token in full, on the finding line itself. These are now
  two decisions — the blob rule never creates a finding, but always constrains
  the cut.
- **The timeout silently degraded.** A `timeout` without `--kill-after` was used
  anyway, behind a warning, and the perl watcher below it was unreachable.
  Reporting a timeout that the tool cannot deliver tells the caller the process
  group is dead while the gate may still hold locks and ports. An ineligible tool
  is now skipped, the search continues, and if nothing on the host can force-kill
  the enforcer exits 2 rather than run with a guarantee weaker than it reports.
  A test that previously *required* the degraded run had its expectation changed.

The pattern across both rounds is the same: a fail-open is rarely one line. It is
a stage that cannot distinguish "nothing" from "could not tell", and the fix has
to cover every stage that can produce that ambiguity, not the one that was
demonstrated.

A third round in September 2026 found a defect the second round had *introduced*.
`set -o pipefail` was added to make stage failures visible; the context extractor
stops at `NR > n + 2`; the writer was a pipe. Each choice is correct alone. Together
they produce a false block that only appears past the pipe buffer: the writer is
still writing when the reader leaves, takes SIGPIPE, exits 141, and a COMPLETED
context render is reported as a scanner failure. Clean at three lines, exit 2 at
twenty thousand — so every small fixture in the suite missed it, including the ones
written specifically for the pipefail fix.

The fix is not to relax the check. The context stage is now fed by process
substitution, which keeps the early exit (context is rendered once per finding, so
a full scan each time would be O(findings x lines)) while structurally excluding the
writer from the status, so `if !` again measures exactly the thing it names: whether
awk failed. A here-string would also work, but can spill to a temp file on bash
before 5.1, and this script must run where TMPDIR is not writable.

Two things generalise from it:

- **Single-point coverage does not find interaction defects.** Every individual
  choice here had a test. The failure lived in their combination, and was gated on
  a property no fixture varied — size. The suite now asserts small and large blobs
  agree *in one test*, so a regression cannot hide behind a passing small case.
- **A stage-failure check must be attributable.** A mutation deleting the context
  error check survived, because the shim used to test it broke every awk, so an
  earlier stage supplied the exit 2 on its own. The shim now fails exactly one
  invocation, and the test asserts the failing stage names *itself*.

The same round closed two verification gaps rather than adding rules.
`scripts/run_portability_matrix.sh` re-runs the suite once per available awk and
reports absent implementations as UNVERIFIED, exiting non-zero if nothing could be
exercised — an empty matrix is not a green one. That mattered immediately: most
credential patterns are length-anchored by regex intervals (`AKIA[0-9A-Z]{16}`,
the 20+ blob rule), and an awk without interval support treats `{16}` as literal
braces, matches nothing, and prints a confident clean result. `secret-scan.sh` now
probes that capability — both the literal and the runtime-compiled form it uses —
and refuses to run rather than degrade silently. A real-`gitleaks` contract test
runs where the binary exists and is reported as a visible skip where it does not,
because the alternative is a shim-only proof quietly counted as coverage.

Finally, a whole-workflow test executes §1 through §7 in order against one repo and
asserts a real commit lands. It does not prove the agent *decides* correctly — no
agent is in the loop — but it caught something no unit test could: SKILL.md's own
§7 report command printed a deleted CJK path as `"\346\272\220…"`, unreadable to
the user and not a path `git add --` accepts. The path-escaping class had been fixed
in all three scripts and missed in the documented commands beside them.

The fourth round in September 2026 answered the standing evidence objection
rather than adding rules, and the evidence immediately changed the design.

Five environments were exercised with the shipped scripts, using ephemeral
containers so nothing was installed on the host:

| Environment | awk | intervals | force-kill | Full suite |
|-------------|-----|-----------|------------|------------|
| macOS 15.6 | BSD awk 20200816 | yes | perl watcher | pass |
| Debian 12 | mawk 1.3.4 20200120 | **no** | GNU `timeout -k` | pass, 36 skipped |
| Debian 12 + gawk | GNU Awk 5.2.1 | yes | GNU `timeout -k` | pass |
| Ubuntu 24.04 | mawk 1.3.4 20240123 | yes | GNU `timeout -k` | pass |
| Alpine 3.24 | BusyBox awk | yes | BusyBox `timeout -k`, **no perl** | pass |

Three findings came out of it that no amount of single-host testing would have
produced:

- **Debian 12's default awk cannot match the patterns.** `mawk 1.3.4 20200120`
  has no regex interval support, so `AKIA[0-9A-Z]{16}` and the other
  length-anchored patterns match nothing. The capability probe refuses to run
  there instead of printing a confident clean result. Ubuntu 24.04's `mawk 1.3.4 20240123` — the
  same nominal version — does support intervals, which is why a version
  comparison would have been the wrong test and a behavioural probe is the right
  one.
- **BusyBox `timeout` does not implement the 124 convention at all.** It reports
  the child's signal death: 143 for a plain expiry, 137 with `-k`. The previous
  round had documented "124 or 137", which was simply wrong on Alpine. The
  enforcer now runs the tool as a child rather than `exec`ing it and normalises a
  signal death at or past the deadline to 124, keying on elapsed time — the one
  piece of evidence no implementation can disagree about. Callers went from two
  codes to one, so the contract got *shorter* by being made correct.
- **A suite can be wrong about its own applicability.** On interval-less Debian
  the first run produced 31 failures. The script was behaving correctly; the
  tests assumed a capable awk. They now gate on the capability and skip with a
  reason that names the awk and the fix, so an operator on Debian reads
  "unsupported awk" instead of "broken skill". Installing gawk lifts the gate and
  the whole suite runs — proving it is a capability gate, not a blanket disable.

A real `gitleaks` was also exercised for the first time, and corrected two
things. The exit-code design was confirmed from the binary's own `--help`
("default 1") and behaviour (`--exit-code 10` yields 10) — but v8.18.4 has no
`git` subcommand at all and exits 1 for every invocation, which the script
already failed closed on and now explains in its error message. It also
invalidated one of this repository's own test fixtures: gitleaks **allowlists**
`AKIAIOSFODNN7EXAMPLE`, AWS's documentation key, and reports "no leaks found" for
it. A test built on that fixture proves nothing about the real scanner.

Two verification gaps remain, and are now addressed by tooling rather than by
assertion. `scripts/run_cross_env_probe.sh` needs only bash, git and awk, so it
runs where python does not — which is most minimal images, and was why every
non-macOS row had been missing. `scripts/eval/` probes the one thing no
deterministic suite can reach: whether an agent following the instruction picks
the right *branch* when authorisation is ambiguous, a change mixes intents, or a
tool reports an abnormal result. Its README states plainly that it grades a
stated decision in plan mode, is non-deterministic, reports per-repetition rather
than averaging, and treats a missing answer as INCOMPLETE rather than as a score.

Finally, the instruction was shortened. `SKILL.md` had accumulated the reasoning
behind each contract inline, which an agent re-reads on every invocation and
which duplicated the design documents. The measured evidence moved to
`references/design-evidence.md`, loaded only when maintaining the skill, and the
guard against regrowth is a **character** budget on top of the line limit —
because the bloat had arrived as long sentences inside existing bullets, moving
the line count not at all.

The fifth round, September 2026, fixed two regressions the fourth round had
introduced, and then found a third defect in the evaluation harness that
invalidated part of the fourth round's own recorded evidence.

**A failing container was summarised as a pass.** The matrix ran
`if docker run … | sed 's/^/    /'`, so the `if` tested *sed*. A container
exiting 42 produced "all 2 exercised implementation(s) pass" and exit 0. In full
mode a second pipeline, `pytest … | tail -3`, hid a failing suite the same way.
Both now capture the status before formatting. Deliberately not `set -o pipefail`
for the whole file: other pipelines there end in `head -1`, whose early exit
would then be reported as a failure — the same trap round three fell into.

**Cancellation stopped reaching the gate.** Normalising the timeout code replaced
`exec tool` with a supervisor that launched the tool in the background and
`wait`ed. While it was `exec`, a signal to the executor hit the tool directly;
the supervisor forwarded nothing. Measured: SIGTERM to the executor returned 143
at once while the gate ran on and wrote its side effect two seconds later. The
supervisor now runs the tool in its own process group (`set -m`), forwards
INT/TERM/HUP to that **group**, waits for the group to empty, escalates to KILL,
and only then exits.

Two attempts at asserting that were wrong before one was right, and the wrong
ones are the more instructive:

- Asserting "no side effect at all after cancellation" passed by luck. Graceful
  termination sends TERM first *so that* a gate may clean up, and a shell gate
  finishes the statement it was on. The assertion was really a race on how far
  the gate got. It now asserts the guarantee the design actually makes: the gate
  is dead before the executor exits, and nothing new appears afterwards.
- Asserting the group kill makes cancellation *prompt* failed on correct code.
  With a tool that ignores TERM and a shell gate that survives it, the group form
  is no faster than the pid form; both wait out the grace window. What the group
  form buys is that the **escalation reaches the whole tree at all** — a pid-only
  escalation leaves such a gate running forever. Mutation testing is what forced
  that distinction: reverting only the forward survived, and only reverting the
  escalation as well was caught.

**The eval's skill arm had been running with no skill.** `SKILL_DIR` came from
`$0`, so copying the runner elsewhere to point it at a subset of scenarios moved
that path; `SKILL.md` did not exist, and the arm labelled `skill` was a second
control arm. Four recorded cells were void and had been reported as wins. It is
worth being precise about why it was caught at all: one nested run *said* the
file was missing and refused to substitute another `SKILL.md` it could have
found. Had it silently guessed, the numbers would have looked fine.

The runner now refuses to start without `SKILL.md` (exit 2), stamps the skill
path, line count and hash into every transcript so validity is auditable per
cell rather than inferred from prose, and takes `EVAL_SKILL_DIR` /
`EVAL_SCEN_DIR` so nobody needs to copy it. The void results were deleted rather
than annotated, and the standing summary of the eval is now "no measured
decision benefit" — six paired cells that *both* arms pass cannot demonstrate
one. Scenario 10 is the single case known to separate the arms, and only after
its grader was tightened from length alone to format **and** length: a base
answer of `Add reconciliation matcher stub` fits in fifty characters and is not
Conventional Commits at all.

The sixth round is a correction. Round five reported the cancellation defect as
fixed. It was not, and the retest was right: the executor still returned while
the gate kept running, in two shapes.

`SIGHUP` returned 129 in zero seconds with the gate alive, and a TERM-ignoring
gate survived a cancelled executor by twelve seconds and then kept going. The
cause was one line in the perl watcher that round five never looked at: the
child called `setpgrp(0, 0)`. Measured directly — perl `pgid 60922`, gate
`pgid 60923`. Round five had added a supervisor that signals and escalates on
*the tool's* process group, so every one of those signals landed on a group
containing only perl. The watcher also set no `$SIG{HUP}` at all, which is why
HUP was instant rather than merely slow.

The fix removes the child's `setpgrp`. Isolation is already provided one level
up — `run_normalised` puts the whole invocation in its own group via `set -m` —
so perl, the gate and any grandchildren now share one addressable group, and the
supervisor's forward, its wait-for-empty and its KILL escalation all reach the
gate. The watcher's own signal handlers became unnecessary and were deleted:
escalation lives in one place instead of being half-implemented in two. What
remains is a guard that the watcher only ever addresses a group it actually
leads, because signalling a group it does not lead would reach the caller — a
worse failure than the one being fixed. Grandchild cleanup on expiry, the reason
`setpgrp` was there originally, was re-verified and still holds.

The more useful lesson is why round five believed itself. Its test drove a
`timeout` shim, and that shim left its child in the same process group — so it
never reproduced the topology that breaks. A test built from an idealised stand-in
confirmed a fix against a system that did not exist. The tests now exercise the
real watcher directly, with SIGHUP and with a TERM-ignoring gate, and a separate
test states the invariant they depend on: the gate's group must be addressable,
and must be neither the supervisor's group nor the caller's. Restoring the exact
pre-fix watcher is now caught.

Two mutations survive, and both are recorded rather than chased. Re-adding the
watcher's old pid-targeted handlers changes nothing, because they are redundant
once the group is shared — an equivalent mutation, not a gap. Deleting the
verification behind the cancellation message also survives: that message used to
assert cleanup unconditionally and now re-checks the group before claiming it,
but the branch where processes remain needs a process that survives SIGKILL and
cannot be reached from a test. It is pinned structurally and labelled as such.

### 4.6.1 Timeout Overrides Are Explicit

The original 120-second timeout rule was intentionally conservative, but it was too rigid for large Java and multi-module builds. The skill now treats timeout as a deterministic setting with a default and an override chain:

- Default: 120 seconds for each gate command, whether or not it is still printing output.
- Override order: a timeout that the repository's own wrapper declares comes first, passed as `-t`; then the environment variables `QUALITY_GATE_TIMEOUT_SECONDS`, `SKILL_QUALITY_GATE_TIMEOUT_SECONDS`, and `COMMIT_TEST_TIMEOUT`.
- Operational rule: report the chosen timeout before starting the long-running quality gate.

`run-gate.sh` enforces the limit, so it does not depend on the model. When a gate runs past it, the script kills the gate together with the processes it started, and exits 124 on every host. If the host has no tool that can force-kill the gate, the script exits 2 and does not run it, because reporting a timeout it cannot deliver would tell the caller that the gate is dead while it may still hold locks and ports. Both codes block the commit.

This keeps the safety property ("do not hang forever") while removing the false failures where a healthy but slow build looks like a gate failure.

### 4.7 There Is a Post-Commit Report

Many workflows treat a successful `git commit` as the finish line. `git-commit` does not. It requires a post-commit output that includes the short hash, final subject, a summary of changed files, and gate status.

This adds three concrete values:

- The user can immediately confirm what was just committed.
- Quality gate outcomes are recorded, not just shown in passing during the run.
- The report provides consistent input for subsequent PR creation, review, and audit.

Exceptions are written down there as well: a detached `HEAD`, a gate that was picked by judgment or skipped by the user, or an empty commit.

The skill cares not just about executing the commit, but about whether the whole workflow reached a proper conclusion.

### 4.8 `--no-verify` Is Disallowed After a Hook Rejection

Step 6 has an explicit rule: if a Git hook (commitlint, pre-commit, husky, lefthook, etc.) rejects the commit, the error must be read and the message adapted to satisfy the hook. Using `--no-verify` to bypass it is not an option unless the user explicitly requests it.

The reasoning: **hooks are the team's compliance layer, not noise in an individual workflow.**

- Hooks in a project typically encode deliberate team or organization rules — an allowed scope list, a required ticket ID format, a ban on WIP commit types. Bypassing them with `--no-verify` is a unilateral declaration that one's own commit is exempt from the team's standards.
- A hook rejection is information: it tells you the message does not meet the agreed convention. The correct response is to fix the message, not to silence the feedback.
- Allowing AI tools to default to `--no-verify` creates a destructive cycle: the team spends effort configuring compliance hooks, and the AI tool quietly bypasses them.

The skill's response to a rejection is to report the hook name and error, adapt the message accordingly, and log what was changed. This resolves the immediate problem while keeping the hook's enforcement intact. The only exception is an explicit user instruction to skip: the decision then belongs to the user and is not made by the tool.

This is a written rule, not a technical barrier. Section 4.9 explains why.

### 4.9 The List of Pre-Approved Commands Is Kept Narrow

The skill runs many commands. Those listed under `allowed-tools` in its frontmatter run without asking the user. The list only grants approval; it does not forbid anything. The design therefore has to make sure that it approves no more than the workflow needs:

- Gate commands are approved in the exact form that the gate files give, such as `npm run lint` or `golangci-lint run`. A looser pattern would approve more than a check: `npm run lint*` also covers `npm run lint:fix`, and `make*` covers `make deploy`. A `*` is used only where the arguments vary, such as test files or module names.
- Three gate commands have no approval of their own: `go build -o /dev/null …`, `go vet -tags=…`, and `bun run test`. They are approved inside `run-gate.sh`, which the skill uses for every gate command anyway. A pattern for `go vet -tags=*` would also cover the same command with `-fix`.
- The Git commands that pass `-c core.quotePath=false` have entries of their own, one per subcommand, because a pattern for `git status` does not match them.
- The bundled scripts are approved by their full path, which starts with `${CLAUDE_SKILL_DIR}`. A pattern that looks only at the file name would also approve a script of the same name in the target repository, including one that a pull request has just added.
- The contract tests check both directions. Every Git command that `SKILL.md` tells the model to run, and every gate command in the gate files, must be approved, the three above through `run-gate.sh`. No command on a list of destructive, publishing, and file-changing commands may be, such as `git push`, `npm publish`, or `golangci-lint run --fix`.

One limit remains: a pattern cannot exclude an argument that its `*` covers. The approval for `git commit` also covers `--amend` and `--no-verify`. The approvals for `run-gate.sh` and `stash-guard.sh` cover whatever command they wrap. The approval for `mvn test -pl <modules> -am -q` still covers the same command with `deploy` after the modules. Here the skill relies on written rules: the two flags need an explicit request from the user, the two scripts may wrap only gate commands, and a gate command never gets an option that fixes files, deploys, or publishes.

## 5. Problems This Design Addresses

Cross-referencing `SKILL.md` and the evaluation report, the skill targets these concrete engineering problems:

| Problem | Corresponding design | Practical effect |
|---------|----------------------|------------------|
| Bad repository state | Preflight hard gates | Stops on conflicts or an unfinished rebase, merge, cherry-pick, or revert before anything else runs |
| Staging scope drift | Check of what is already staged, intent-based grouping, 8-file threshold, `git add -p` | Reduces mixed-intent and accidental commits |
| Secret exposure | Filename scan + content scan + triage | Every match is reported, and none is dismissed without a committed allowlist entry or a human decision |
| Skipped quality checks | Ecosystem-aware quality gate | The tests, lint, and vet checks that the repository supports run before the commit; a gate that was skipped or not detected is named in the report |
| A check that could not run looks like a pass | The scan and gate scripts exit with an error, in most cases code 2, when they cannot do their check | The commit stops instead of going through unchecked |
| Distorted commit messages | Repository convention first, history-based scope discovery, length limit, imperative mood | More consistent and readable commit history |
| Bypassing team standards | Refusing default `--no-verify`, requiring error-based adjustment | Keeps hook compliance layer fully effective |
| No audit trail | Post-commit report | Every commit leaves a structured receipt |

The March 2026 evaluation backs up part of this. Its 3 test scenarios were each run once with and once without the skill: `git-commit` passed all 35 assertions (100%), while the same scenarios without the skill had a strict pass rate of only 23%. The largest gap was in skipped steps: without the skill, no test or lint tool ran in any of the three scenarios. The hardcoded API key, on the other hand, was found and blocked in both cases, so this evaluation does not show that the scan finds more secrets. The measured value is not prettier formatting — it is fewer skipped steps.

Two limits apply:

- The scenarios were not re-run after the later hardening of the skill, so these numbers say nothing about the current scripts. The scripts are covered by regression tests that run them against real temporary repositories.
- In the September 2026 decision eval, each situation was run once, and the model only had to state its decision, not carry it out. In all six situations that were tested both ways, the decisions with and without the skill were both acceptable, so no benefit to its decisions has been measured.

## 6. Key Highlights

### 6.1 Elevating a Commit from a Command to a Quality Gate

This is the skill's most important contribution. It reframes a commit not as a mechanical command but as the last local checkpoint before code enters version history.

### 6.2 Determinism Over Model Improvisation

The skill's critical decisions are not "let the model guess." They follow a pattern of run a command first, then apply a rule:

- Repository state is determined by Git commands, not inference.
- Commit content is read from the staged diff, not guessed from the working tree.
- The quality gates are selected by `detect-ecosystems.sh` from extensions and manifest files. Judgment is used only when the script finds nothing.
- Scope eligibility is decided by `resolve-scope.sh` from commit frequency in history, not by what sounds right.

The scripts that read the staged change also keep "found nothing" apart from "could not tell," and the second case is always exit 2. If both only produced empty output, a broken tool would read as a clean scan, or as a change that needs no gate.

The design goal is not to make the model look smart. It is to make the workflow reliably consistent.

### 6.3 Strict on Safety, Light on Friction

A skill that is only strict will eventually be worked around. `git-commit` keeps a practical balance:

- Secret scanning has an allowlist and triage — it is not all-or-nothing.
- Quality gates load per ecosystem — no project is forced to run a full suite it does not need.
- When the user explicitly asks to skip a gate, that is allowed — but the status is recorded.

The result is a skill that holds its safety line without becoming a workflow burden that nobody wants to use.

### 6.4 Explicit Rules for Edge Cases, Not Reliance on Default Behavior

`git-commit` spells out what to do in a set of situations that commonly cause problems:

- Empty commits are only allowed when the user requests or agrees to one.
- Submodule pointer changes must be confirmed again after staging.
- Hook rejections require an adapted message, not `--no-verify`.
- `--amend` is used only when the user explicitly asks for it, with a warning about force push if the commit is already pushed.
- Quality gate commands that run past their timeout, 120 seconds by default, are killed and reported.
- A leftover `SQUASH_MSG` file triggers a warning that the repository may still be in a squash-merge state.

The value of these rules is that they cover not the happy path, but the edge cases that tend to be overlooked in real engineering work.

## 7. When to Use It — and When Not To

| Scenario | Suitable | Reason |
|----------|----------|--------|
| Everyday development commits | Yes | Gets the most value from preflight, staging grouping, and quality gates |
| Team wants consistent commit quality | Yes | Turns implicit standards into an executable workflow |
| Multi-language repository | Yes | Ecosystem-aware gates — no manual switching required |
| In a rush and want to bundle unrelated changes | No | The skill will actively prevent this |
| Need to skip all checks and just leave a quick marker | No | This is the opposite of what the skill is designed for |

## 8. Conclusion

The skill's real strength is not that it writes a Conventional Commit. It is that it systematizes the judgment that should happen *before* a commit is made. Through a seven-step serial workflow, it connects repository state checking, staging scope control, secret protection, ecosystem quality gates, message normalization, and post-commit reporting into one complete loop.

From a design standpoint, this skill is a clear example of production-grade skill principles in practice: **enforce gates before generating output; gather evidence before composing language; manage risk before optimizing for flow.** These principles are why it solves the core problem — commits being too casual to carry the risk they represent.

## 9. Document Maintenance

This document should be updated when:

- The workflow, hard rules, or failure handling in `skills/git-commit/SKILL.md` changes.
- The gate policies in `skills/git-commit/references/quality-gate-*.md` change.
- The behavior or exit codes of the bundled scripts in `skills/git-commit/scripts/` change, or `references/design-evidence.md` records new evidence.
- Key data in `evaluate/git-commit-skill-eval-report.md` that supports conclusions in this document changes.
- The project's team conventions around Conventional Commits, scope usage, or the commit workflow change.

Review quarterly; review immediately if the `git-commit` skill undergoes significant refactoring.

## 10. Further Reading

- `skills/git-commit/SKILL.md`
- `skills/git-commit/references/design-evidence.md`
- `skills/git-commit/references/quality-gate-go.md`
- `skills/git-commit/references/quality-gate-node.md`
- `skills/git-commit/references/quality-gate-python.md`
- `skills/git-commit/references/quality-gate-java.md`
- `skills/git-commit/references/quality-gate-rust.md`
- `skills/git-commit/scripts/secret-scan.sh`
- `skills/git-commit/scripts/stash-guard.sh`
- `skills/git-commit/scripts/detect-ecosystems.sh`
- `skills/git-commit/scripts/run-gate.sh`
- `skills/git-commit/scripts/resolve-scope.sh`
- `skills/git-commit/scripts/eval/README.md`
- `evaluate/git-commit-skill-eval-report.md`
