---
title: create-pr skill design rationale
owner: awesome-skills maintainers
status: active
last_updated: 2026-12-29
applicable_versions: current repository version
---

# create-pr Skill Design Rationale

`create-pr` is a delivery framework for opening pull requests to the main branch. Its core idea is: **before a change enters team review, branch convention and sync checks, quality evidence, security risk, compatibility notes, and delivery state should already be made explicit.** That is why the skill turns authentication checks, branch sync, risk classification, quality verification, security scanning, documentation checks, commit hygiene, and PR content into a fixed process. The skill also treats two kinds of failure differently: a problem that a draft cannot undo, such as a leaked credential, stops the run before the push, while a gap that can still be closed only keeps the PR in draft.

## 1. Definition

`create-pr` is a structured delivery skill for opening or updating PRs to the main branch. It requires a series of mandatory Gates to run before PR creation, decides from their results whether the branch may be published and, if so, whether the PR should be `draft` or `ready`, and then organizes the result with a standardized PR title and PR body template. Its output includes a PR URL together with a delivery report containing Gate outcomes, uncovered risks, PR metadata, and next actions. When a hard blocker stops publication, nothing is pushed and no PR is created, and the report names the Gate that stopped the run.

## 2. Background and Problems

The skill addresses a common PR-delivery problem: many PRs enter team review with major uncertainty already embedded in them, but that uncertainty is never written down explicitly.

Without a clear process, problems usually cluster into six categories:

| Problem | Typical consequence |
|---------|---------------------|
| Branch convention and sync checks are missing | PR opened from `main`, branch is behind, working tree is dirty, or conflict markers remain |
| Quality evidence is incomplete | Tests, lint, or build were never run, were run without leaving visible evidence in the PR, or exited 0 without checking anything |
| Security checks are skipped | Secrets, credentials, vulnerable dependencies, or high-confidence security findings enter review unnoticed |
| Documentation and compatibility notes are missing | Reviewers cannot tell whether behavior changed, whether the change is breaking, or how to roll it back |
| Draft / ready is decided by feel | A PR with large verification gaps is still marked ready |
| PR content is poorly organized | Title is inconsistent, body misses critical sections, and risk/evidence are scattered |

The design goal of `create-pr` is to move these "open it first, explain later" failures forward into explicit Gates, each with a checkable conclusion.

## 3. Comparison with Common Alternatives

Before looking at the details, it helps to compare the skill with a few common alternatives:

| Dimension | `create-pr` skill | Manually using `gh pr create` | Relying on CI / reviewers to catch everything |
|-----------|-------------------|-------------------------------|----------------------------------------------|
| Repository preflight before PR creation | Strong | Weak | Weak |
| Branch convention and sync checks | Strong | Weak | Weak |
| Explicit quality evidence | Strong | Medium | Weak |
| Security scanning | Strong | Weak | Medium |
| Secrets stopped before they reach the remote | Strong | Weak | Weak |
| Draft / ready decision quality | Strong | Weak | Weak |
| PR body structure | Strong | Weak | Weak |
| Risk and rollback communication | Strong | Medium | Weak |
| Reviewer friendliness | Strong | Medium | Weak |

The skill does not replace CI, code review, or GitHub itself. It standardizes what should already be true *before* a PR enters review.

## 4. Core Design Rationale

### 4.1 It Uses a Fixed Process vs. Free-Form Execution

`create-pr` fixes the overall workflow into thirteen steps and breaks the most important parts into Gates A through H. This is necessary because PR creation is a step that both humans and models tend to underestimate.

It is easy to think: "the code is already done; opening the PR is just the last small step." But the quality of team review often depends on whether this "last step" was handled properly:

- Is the branch actually synced to the latest `origin/main`?
- Were the checks really run?
- Is security clean, or was it never checked?
- Is this a low-risk patch or a high-risk change touching auth, migrations, concurrency, or public APIs?
- Should this PR really be `ready`, or should it still be `draft`?

The fixed process turns these easily skipped judgments into a delivery chain that is clear, reviewable, and much less dependent on ad hoc improvisation.

When Python 3 is available, `scripts/create_pr.py` runs the Gates, instead of the agent carrying out the written steps by hand. The text in `SKILL.md` and `references/quality-evidence-rules.md` has two roles: it is the specification the script must implement, and the fallback where Python is missing. If the two disagree, the text wins and the script is the side to fix. Tests check that they stay aligned. For example, the conflict-marker command written in `SKILL.md` and the script are run on the same repository and must report the same lines.

The process has one shortcut: for a change of at most 100 lines that touches no high-risk area, Gates C and F may be combined into a single step.

### 4.2 Authentication and Repository Preflight Come First

Gate A checks GitHub authentication, remote setup, permissions, whether the remote has a `main` branch, and branch protection status. It also compares the fetch URL and every push URL of `origin` with the repository that `gh` reports (see 4.6).

The point is not technical complexity. The point is to avoid pushing the rest of the workflow forward when the basic operating assumptions are wrong. For example:

- `gh` is not logged in, but the author is already drafting a PR body.
- The remote has no `main` branch, so every later comparison target is wrong.
- The current account does not have permission, so PR creation cannot succeed.
- One push URL of `origin` points to another repository, so the push would write somewhere nobody checked.
- Branch protection status cannot be queried and needs to be recorded as an uncovered gap.

These are not code problems, but if the premise is wrong, the rest of the Gates may no longer mean anything. That is why this step is placed first and treated as a blocker. Branch protection is the one exception: when it cannot be confirmed, or its check is switched off, the gap goes into the `Uncovered Risk List` and the run continues.

### 4.3 Branch Convention and Sync Checks Get Their Own Gate

Gate B is dedicated to branch health: the PR must not come from `main`, the working tree must be clean, conflict markers must be absent, the branch should include the latest `origin/main`, and branch naming should be checked for convention.

This is an important layer in `create-pr`, because many PR problems are not implementation defects at all. The branch itself is not in a reviewable state. Examples include:

- Opening a PR from a dirty working tree, so local-only edits are mixed with committed changes.
- Letting the branch drift far behind main, so reviewers see a stale integration context.
- Using a branch name that no longer reflects the actual change, making later tracking harder.
- Leaving conflict markers in files for CI or reviewers to discover later.

Moving these checks into Gate B means the skill first verifies whether the branch is fit to become a review object.

These checks do not all have the same consequence. A dirty working tree, unresolved conflicts, or `main` as the head branch stops publication. A branch that is behind `origin/main` can still be opened as a draft, because the PR diff and the pushed range stay exact, but it must be rebased or merged before it is marked ready. That step is left to the user, because an unattended rebase can leave the tree in a conflicted state. An unconventional branch name is only a warning.

The conflict-marker scan reads every file the branch changes, whatever its extension or size; by default only `vendor/` and `third_party/` are left out. It first used a fixed list of extensions, which silently skipped markers in files such as `.rs` and `Dockerfile`. Switching the scan off does not count as passing it: the gap is recorded and the PR stays in draft.

### 4.4 It Classifies Change Risk vs. Only Listing the Diff

Gate C does more than list changed files. It identifies high-risk areas and classifies the PR by total changed lines:

- `≤ 400` lines: normal
- `401–800` lines: warning; consider splitting
- `> 800` lines: strong warning unless the change is inherently atomic

This solves a very practical review problem: **not every PR deserves the same review expectation.**

Two PRs may both be "a pull request," but they are not equal:

- A small patch may mainly need correctness and regression review.
- A small but high-risk change touching auth, payment, migration, concurrency, public APIs, infra config, or secrets needs much clearer risk and rollback notes.
- A huge PR may still be logically correct, but review quality itself becomes weaker as change size grows.

So `create-pr` does not treat the diff as a display artifact. It treats the diff as an input that determines how much explanation and caution the PR should carry.

Size alone never blocks anything: the warning is written into Gate C's evidence line, which both the report and the PR body show. A high-risk area does have a consequence, because Gate F does not pass until the author has written risk and rollback text for this change. The script recognises these areas only by keywords in the changed file paths.

### 4.5 Quality Evidence Must Be Explicitly Recorded

Gate D requires project-standard checks to run first, with fallback to language defaults, and it requires the exact commands and pass/fail results to be recorded.

The design principle here is straightforward: **if something was not run, the PR must not read as though it was verified.**

This solves two common failures:

- The PR says "tested," but no one knows what was actually run.
- Commands failed in a terminal, but the PR body contains no visible trace of that fact.

The skill is not asking only for checks to run. It is asking for check results to be converted into evidence a reviewer can directly consume.

This principle only holds if coverage is graded per dimension. "Every command that was discovered succeeded" is a statement about the commands, not about the change: on a repository without `golangci-lint` installed, a gate that only aggregates exit codes reports a clean pass while nothing was linted at all. Gate D therefore resolves **test**, **lint**, and **build** independently and assigns each one of four verdicts — executed (with the command), failed (with the command), declared not applicable, or uncovered (with the reason). An uncovered dimension is an entry in the Uncovered Risk List and keeps the PR in draft. A failed one keeps it in draft as well, and one failing command is enough, even when another command for the same dimension passed. For the same reason an opaque wrapper such as `make ci` earns no dimension credit: the script cannot observe what it ran, so the author has to declare it. Guessing here would reproduce exactly the failure the gate exists to prevent.

Classification reads a command's **argv**, never its text. A regex over the command
string credits `printf '%s' 'go test ./...; golangci-lint run; go build ./...'` — a
command that prints three tool names and verifies nothing — with all three
dimensions, producing precisely the false "executed" this gate exists to eliminate.
Only argv[0] and its subcommand or task-runner target are trusted; shell expressions
and wrappers stay unclassified. Under-crediting leaves a dimension uncovered and the
PR in draft, which is a recoverable inconvenience; over-crediting reports a check
that never ran as executed, which is the defect.

Reading argv is necessary but not sufficient: **the right command name in the wrong
run mode still executes nothing.** `make -n test lint build` names all three
dimensions and prints all three recipes without running any of them — verified by
giving each target a marker file and observing that none appears. So a recognised
tool is also rejected when an argument puts it into a dry-run, list-only, skip, help,
or version mode. Those sets are maintained **per tool**, not globally, because the
same spelling reverses meaning across tools: `make -n` is a dry run while `pytest -n 4`
runs the suite in parallel; `make -q` asks a question while `mvn -q` is merely quiet;
`cargo -V` prints a version while `ctest -V` is verbose. A global flag list would be
wrong in both directions at once. The rules for each tool are kept in
`references/quality-evidence-rules.md`, which is part of the specification, so that
`SKILL.md` stays readable.

Two consequences of that design, both learned the hard way:

- **The unit of inspection is the option letter, not the argument token.**
  `make -sn test lint build` bundles `-s` and `-n` into one token, so whole-token matching
  reports a silent dry run as three executed dimensions. Expanding a bundle letter by letter is only sound with a
  stop rule: the first letter that consumes the rest of the token as its value ends the
  scan, otherwise `make -fMakefile.test` "contains `-t`" and `mvn -Pdev` "contains `-v`".
  And bundling itself is a per-tool convention — Go's flag package has none, so `-run`
  must never be read as `-r -u -n`.

  The first version of that expansion guarded itself with "the token must be all
  letters", which is a **precondition that silently disables the check** on exactly the
  inputs that need it: `make -snj2` and `make -nf./Makefile` carry a value after the
  bundled flags, fail the all-letters test, and were never scanned — so the `-n` in
  front went unseen and three dimensions were credited to a command that ran nothing.
  Parse left to right over the raw token and let the stop rule do the deciding; never
  let a shape test decide whether to look at all. The mirror-image risk lives in the
  stop set: a letter listed as value-taking that actually takes no value (`mvn -o` is
  offline) ends the scan early and hides whatever follows it, so that table is asserted
  by its own test.
- **An explicit declaration is not an exemption.** `quality.test_cmd` exists so an author
  can say what an opaque wrapper covers; it says nothing about whether the command runs.
  Attribution ("which dimension is this for") and execution-mode validation ("can this
  run a check at all") are therefore two separate steps, and *every* source — explicit
  declaration, `check_cmd`, repository discovery — passes through the second one. The
  refusal is reported against the declared dimension, so the author sees exactly which
  claim was rejected and why. An unrecognised wrapper still stands: there is nothing in
  it to contradict the declaration, which is the whole point of allowing one.

And the mode need not be in the command at all. `MAKEFLAGS=n` *is* `make -n` — make
documents that variable as a switch list, and a leading bare word in it is a bundle of
single letters. That gives two more producers of the same verdict: an assignment written
in the command (`make MAKEFLAGS=n test`, or as a shell prefix) and the value the
executing shell simply **inherits**. The second one needs no custom command whatsoever:
with `MAKEFLAGS=n` exported, the auto-discovered `make test` / `make lint` / `make build`
are three dry runs, and the command text is spotless. So the check reads the inherited
value too, and treats a shell prefix as overriding it, including `MAKEFLAGS=` which
deliberately clears it.

The value the check reads has to be the value the commands see. The checks therefore run
under `/bin/sh -c` with the environment the script inherited, and a non-interactive `sh`
reads no startup file. `zsh -lc`, which was used at first, did not keep the two equal: it
read `~/.zshenv` and the login profile on top of the inherited variables. In one measured
case the profile put an older Go first on PATH while the inherited `GOROOT` still named a
newer toolchain, so the two versions did not match and every build failed. On a system
without zsh no check could start at all. `GOFLAGS` is the one exception: Go also reads it
from its own env file, so when Go is installed the gate asks `go env GOFLAGS` for the value
in effect.

Once several layers can set the same variable, their **precedence becomes part of the
check**, and it has to be measured rather than assumed. Against GNU make:

- duplicates resolve **last wins** in both layers (`MAKEFLAGS=s MAKEFLAGS=n make …` runs
  nothing; reversed, it runs everything) — an implementation that keeps the *first*
  duplicate reads the harmless value and clears a dry run;
- a shell prefix **replaces** the inherited variable (`MAKEFLAGS=s make …` runs even with
  `MAKEFLAGS=n` exported);
- a command-line variable assignment is **cumulative** with the environment rather than an
  override: `MAKEFLAGS=n make MAKEFLAGS=s test` and `MAKEFLAGS=s make MAKEFLAGS=n test`
  both execute nothing, because whichever layer carries `n` has already applied it.

The third rule is the one that would have been wrong by intuition — "the command line beats
the environment" is the usual convention, and for switch variables it does not hold. So the
check evaluates every layer and refuses if any of them blocks, and the test matrix asserts
the marker count *before* the verdict in both directions (`s → n` and `n → s`), so a
precedence model that merely sounds right cannot pass.

For **test**, the right name in the right run mode is still not enough, because exit status
0 does not show that a test ran. On a suite whose only test fails, `go test -run '^$' ./...`
exits 0 and prints `[no tests to run]`, and no argument check can catch that, because `-run`
is an ordinary flag. So the gate also reads the runner's own report. A direct `go test` must
show at least one test that ran, because Go prints a line for every package it tested. Any
other command loses the credit only when its output reports zero, because `pytest -qq`
prints no summary and a wrapper may print anything. Lint and build print no comparable
count, so they are judged by run mode and exit status alone. When the default
`go test ./...` runs in several changed modules, each of them needs its own test evidence,
because the tests of one module say nothing about another.

The boundary is worth stating plainly, because it is where this gate stops: the table
claims that *a command whose documented purpose is this dimension ran and exited 0*, and
for test also that its output did not report zero tests. It cannot claim that the command
was meaningful. A `test:` target whose recipe is `@echo skipping` exits 0 and prints no
test summary, so it is credited like a real one, and a run that selects a single test
counts the same as the whole suite. No classifier can settle that, which is why the PR
body lists the exact command for each dimension: it lets a reviewer notice the gap.

### 4.6 Security Checking Is Its Own Gate and Multi-Tool Validation Matters

Gate E groups filename risk scans, content risk scans, and Go-specific tools such as `gosec` and `govulncheck`.

This is one of `create-pr`'s strongest design choices. A PR is the last point before risky code enters shared team attention. If a high-confidence security issue is not stopped here, then by the time a reviewer catches it, team time has already been wasted. So a match that is not a placeholder, an environment reference, or an explicitly allowed value stops publication: the branch is not pushed, not even as a draft.

The scan scope follows from what `git push` actually does. Pushing a branch transmits every commit in the range, not the net result of those commits — so a credential added in one commit and deleted in the next still lands in the remote repository's history, where deleting it again cannot remove it. Scoping the scan to the `origin/main...HEAD` diff would make that case report clean. Gate E therefore scans the union of the net diff and every commit in `git rev-list origin/main..HEAD`, attributes such a finding to its commit, and fails closed when the range cannot be read in full. The same reasoning applies to the allow list: exemptions are matched against the credential value itself, because matching the whole added line lets an unrelated word ("example", "sample") in a trailing comment exempt the real token sitting next to it. The allow list cannot exempt a path either: `examples/client.p12` is still a sensitive filename, and only `secret_scan.exclude_paths` exempts a path. A scope wider than its subject fails open.

Four further consequences fall out of "gate what the operation actually transmits":

- **Path lists come from git, not from the patch text.** A binary patch says only `Binary files ... differ`; an empty new file and a pure rename produce no hunk at all. None of them carry the `+++` header a text parser needs, so a `.p12` keystore or an `id_rsa` in the pushed history is invisible to patch parsing. The gate reads `--name-only -z --diff-filter=ACMR` instead, and `-c core.quotePath=false` on every path-printing command, because git's default renders a non-ASCII name as an escaped display form that matches nothing. Names that git quotes regardless of that setting — containing `"`, `\`, or a newline — are decoded when the patch header is parsed. The patch is also requested with a fixed `b/` prefix, because `diff.noprefix` or `diff.dstPrefix` in the user's git settings changes the path in that header. A path that fails to match is not a loud error; the file simply leaves the scan.
- **Every push URL is an identity.** A remote may hold several push URLs and one `git push` writes to all of them, yet `git remote get-url --push origin` returns only the first. Verifying the first URL and the `gh` metadata proves nothing about the second. `--push --all` is the write set, and all of it is compared in one check.
- **Commit messages are pushed too.** Every message in the range is scanned, but only for credentials with a fixed format, such as private-key headers and GitHub tokens. The generic `password=` and `token:` rule is not applied to messages, because it would flag ordinary descriptions.
- **The scan policy comes from the base branch.** `.create-pr.yaml` is itself part of what is pushed, so one commit could disable the scan or allow everything for its own push. The script reads the `secret_scan` section from `origin/main`, and a change made on the branch takes effect only after it is merged. An explicit `--config` or `--no-secret-scan` is the user's own decision and is followed.

The built-in scan looks for high-signal patterns and is not a complete secret scanner. A repository that has its own scanner, such as Gitleaks, should run it as a project check as well, with the command and result recorded.

`gosec` and `govulncheck` run in every Go module the change touches, also when the repository has a `go.mod` only in a subdirectory. A module without any Go file is left out, because nothing is there to check. Test fixtures below `testdata` are left out too, because code there is often broken or insecure on purpose. A tool that is not installed or is switched off is recorded as a gap, and the PR stays in draft. `gosec` exits with status 1 for any finding, so the gate grades the findings instead of the exit status: high severity together with high confidence stops publication, any other high-confidence finding keeps the PR in draft, and a less certain one is only shown as a warning. Most findings can still be fixed while the PR is a draft, so an unchecked error is no reason to forbid the push, but a severe and certain vulnerability should not appear on the remote first. When `gosec` cannot complete its report there is no evidence, and that stops publication too.

Scenario 3 in the March 2026 evaluation shows what this Gate adds. With and without the skill, the hardcoded `ghp_` token was found and marked as blocking. With the skill, regex scanning and security tools backed the finding, and the run explicitly advised against pushing or creating the PR. Without the skill, the token was found by reading the code, there was no tool evidence, and the advice not to push was only partial. The evaluation is older than the scan of the whole pushed range, the scan of commit messages, the policy taken from the base branch, and the grading of `gosec` findings, so it says nothing about those four.

This design improves:

- how consistently PRs are scanned, including changes that look harmless (in Scenario 1, the run without the skill did no security scan),
- clarity around whether the issue is confirmed or merely suspicious,
- the evidence basis for deciding whether to publish and whether the PR is draft or ready.

### 4.7 Documentation and Compatibility Must Be Clear Before Review Starts

Gate F checks whether docs, README, or changelog updates are needed, and requires compatibility and breaking-change implications to be made explicit.

This rule corrects a common misunderstanding: many teams treat documentation updates and compatibility notes as something to clean up after merge, but reviewers often need that information *during* review:

- Does this change alter external behavior?
- Is there migration cost?
- If rollout fails, how do we roll back?
- If the change is breaking, what exactly is affected?

Without this information, reviewers see only a code diff, not a complete delivery unit. Gate F makes clear that a PR is not just code for review. It is also a change explanation for review.

Three rules make this concrete:

- Compatibility has three values, and `unknown` is not a pass. The Gate stays `SUPPRESSED`, and the PR body says that compatibility was not assessed instead of calling the change non-breaking.
- Every PR needs a stated problem and approach. A high-risk change also needs its own risk and rollback text, and a breaking change needs migration steps that can be executed.
- The example configuration deliberately leaves `docs_status` and `compat_status` unset, because a value written there would apply to every future PR.

When a required text is missing or compatibility has not been assessed, the PR can still be opened, but it stays in draft.

### 4.8 Commit Hygiene and PR Title Are Checked Together

Gate G checks both the commit set and the PR title, and requires both to follow Conventional Commits. It especially enforces:

- `<type>(<scope>): <subject>` formatting,
- subject length of at most 50 characters,
- imperative mood, no trailing period.

This has a very practical reason, and the reason is why *both* are checked rather than one. Under GitHub's default squash message, a PR with two or more commits lands as the PR title plus the commit list, while a **single-commit PR lands as that commit's own title and message** — the PR title is not used at all. A repository can also switch the format to the PR title, the title plus commit details, or the title plus the whole description. Checking only one of the two therefore leaves a real path to poor main-branch history, whichever one you pick. See `references/merge-strategy-guide.md` for the documented matrix.

So the skill effectively extends commit hygiene from the commit level to the PR level. It prevents situations such as:

- commits are acceptable, but the PR title is vague or sloppy,
- unrelated commits are mixed into the range,
- reviewers have to infer what the PR should have been called.

The two do not weigh the same when they fail. An invalid PR title stops publication. A bad commit subject, a commit body line over 72 characters, or a `git diff --check` finding only keeps the PR in draft. A long URL in a commit body and a Markdown hard line break (two trailing spaces) are ordinary causes, and blocking the push over them left no way to open even a draft. Merge commits are skipped, because git writes their subject and merging `main` is one of the two remedies Gate B gives for a branch that is behind.

The skill expects one PR to solve one problem, but the script cannot judge whether every commit belongs to the change. Gate G therefore passes only after the author has reviewed the full diff and confirmed it with `--confirm-self-review`; until then the PR stays in draft.

### 4.9 It Introduces a `confirmed / likely / suspected` Confidence Model

One of the most important parts of `create-pr` is that it does not jump directly to a binary `draft` vs `ready`. It first assigns one of three confidence levels:

- `confirmed`
- `likely`
- `suspected`

The level says how complete the evidence is. One Gate that could not be verified gives `likely`; several of them, or a failed Gate, give `suspected`. The level does not decide the PR state by itself: `confirmed` means ready and `suspected` means draft, but `likely` can be either. It is ready when the remaining gap carries little risk, and draft when the gap could hide a defect that should block the merge. For a `likely` PR the script therefore reads the state from the Gate results, not from the label. The only gap it accepts for a ready PR is branch protection that is missing, incomplete, unreadable, or not checked because the check is switched off.

This matters because real PR states are not always binary:

- Some PRs have all major Gates executed and passed. They can confidently be marked ready.
- Some PRs are almost ready but still have one non-blocking gap.
- Some PRs have multiple unverified Gates or unresolved high-risk issues and clearly should stay draft.

Without a confidence layer, the process easily collapses into subjective judgment: "it probably looks fine; let us mark it ready." When the level and the state both come from the Gate results, draft / ready becomes an evidence-based conclusion instead of a mood.

### 4.10 The PR Body Structure Is Fixed

`create-pr` requires the PR body to contain at least eight sections:

1. Problem/Context
2. What Changed
3. Why This Approach
4. Risk and Rollback Plan
5. Test Evidence
6. Security Notes
7. Breaking Changes / Migration Notes
8. Reviewer Checklist

This is not about making PR descriptions longer. It is about making information predictable. Reviewers should be able to find a known type of information in a known location.

The design problem it solves is not "can someone write a PR description?" It is "does the PR description support a high-quality review?" It groups the exact categories reviewers care about:

- the background,
- what changed,
- why it changed that way,
- where the risk is,
- what was tested,
- whether security concerns exist,
- whether the change is breaking,
- what reviewers should pay special attention to.

When the author has not supplied a required text, the generated body says that it was not provided instead of inventing a generic rationale or rollback plan, and the PR cannot be ready.

The March 2026 evaluation shows that this is one of the largest gaps between with-skill and without-skill output: all eight sections were present in every scenario with the skill and in none without it. Without the skill, descriptions may still be readable, but they often omit risk, rollback, security, or compatibility sections that heavily affect review quality.

### 4.11 Post-Create Verification Is Still Worth Keeping

Gate H verifies after the PR is created that:

- the base is really `main`,
- the head is really the current branch,
- the title and body rendered correctly,
- the PR is open,
- the draft / ready state matches the actual Gate results.

Many workflows stop once `gh pr create` succeeds. `create-pr` prefers one more verification pass, because successful creation is not the same as correct creation:

- the base branch may be wrong,
- the title or body may render incorrectly because of escaping or formatting,
- a PR that should be draft may end up ready.

Gate H is a blocker as well: it fails unless every one of these fields matches what was requested. An earlier version of the script read the fields but never compared them, so a broken PR could still be reported as a success. Only `gh pr checks` is optional and informational, because CI may still be running at that point.

If the branch already has an open PR, the skill updates it instead of creating a second one. Only a PR from the same repository counts: `gh pr list --head` filters by branch name alone, so a fork's PR with the same branch name is listed too, and it must never be edited.

### 4.12 Required `Uncovered Risk List`

The skill does not allow unverifiable areas to pass silently. It requires them to be listed explicitly in `Uncovered Risk List`.

This is essential because real projects are not always in an ideal state:

- a tool may not be installed,
- branch protection status may be unavailable,
- a test environment may not be runnable at the moment,
- an equivalent upstream control may exist, but local direct evidence may still be missing.

Without `Uncovered Risk List`, these gaps either disappear or get buried in free-form prose. Once they are explicit, the team can actually discuss:

- whether the risk is acceptable,
- who owns the follow-up,
- why the PR should or should not be marked ready before the gap is closed.

A Gate may be skipped for only three reasons: it does not apply to the changed files, its tool is unavailable, or an equivalent upstream check, named in the report, already proves the condition. Switching off the secret scan, the conflict-marker scan, or the Go security tools is recorded in the same list and keeps the PR in draft. Switching off the branch-protection check is recorded as well, but the PR can still be ready.

### 4.13 Some Failures Stop Publication, Others Only Keep the PR in Draft

When a Gate does not pass, the script records the consequence in two separate flags. `blocks_publish` means that nothing is pushed and no PR is created. `blocks_ready` means that the PR may be opened, but only as a draft.

| Gate | Stops publication | Keeps the PR in draft | Warning or note only |
|------|-------------------|-----------------------|----------------------|
| A | Not authenticated, no permission, no `origin`, no `main` on the remote, or a repository identity that does not match | — | Branch protection missing, incomplete, unreadable, or not checked because the check is switched off |
| B | Head is `main`, the requested head is not the checked-out branch, dirty working tree, unresolved conflicts, or `origin/main` cannot be fetched or compared | Behind `origin/main`, or conflict-marker scan switched off | Branch name outside the convention |
| C | The diff cannot be read | — | Change size, high-risk areas |
| D | — | A check failed, or test, lint, or build is uncovered | — |
| E | A credential or sensitive file in what would be pushed, a commit range that cannot be read in full, a `gosec` finding of high severity and high confidence, an incomplete `gosec` report, or a failing `govulncheck` | Another high-confidence `gosec` finding, secret scan switched off, or a Go security tool missing or switched off | `gosec` findings of medium or low confidence, or no Go module to check |
| F | — | Docs not updated, compatibility not assessed, or required problem, approach, risk, rollback, or migration text missing | — |
| G | Invalid PR title, no commits to publish, or `git diff --check` cannot run | Commit format problems, `git diff --check` findings, or self-review not confirmed | — |

The dividing line is what a draft can undo. Once a credential is pushed it stays in the remote history, and another commit cannot remove it. A missing test or an unwritten rollback plan can still be added while the PR is a draft.

A warning has no such consequence, so it is only useful if somebody reads it. Findings and warnings therefore go into the Gate's evidence line, which both the report and the PR body show. A matched secret appears there only as file, line, and kind, because the PR body is published on GitHub.

All publication blockers are checked before `git push`; an earlier version of the script could push the branch or open a PR before every check had finished. The script runs the Gates in order and ends at the first one that stops publication, so the later Gates are not run.

### 4.14 Publishing Requires a Decision by the User

The last action of `create-pr` changes the remote repository, so the skill does not start or publish on its own:

- `disable-model-invocation: true` lets only the user start the skill. The reason is its last action, `git push` and `gh pr create`.
- `allowed-tools` pre-approves only commands that collect evidence, and only in their check forms: `make test`, not `make*`, which would also approve `make release`. `git push`, `gh pr create`, `gh pr edit`, `gh api`, and `scripts/create_pr.py` match no pattern, so each of them asks the user first. The script is left out because it pushes by itself when `--create-pr` is given, and a pattern cannot require `--dry-run`.
- The script publishes only when told to. `create_pr` is off by default, and a switch in the configuration must be a real boolean. A quoted `"false"` once counted as true and turned a report-only run into one that pushes, so a value of the wrong type now stops the run instead of being guessed.

`allowed-tools` is not a sandbox. The approved check commands run repository code, and some of their flags write files or start programs, such as `git diff --output=<file>` and `go test -exec <program>`. The skill therefore asks the user to read the Gate report before approving the push.

## 5. Problems This Design Addresses

Cross-referencing `SKILL.md` and the evaluation report, the skill mainly addresses the following engineering problems:

| Problem | Corresponding design | Practical effect |
|---------|----------------------|------------------|
| PR creation starts from false assumptions | Gate A authentication and repository preflight | Prevents continuing from the wrong repo state or permission context |
| Branch state is not reviewable | Gate B branch convention and sync checks | Dirty trees and unresolved conflicts stop the push, and a stale branch stays in draft |
| Review burden does not match change size | Gate C risk classification and line-count tiers | Helps the team decide whether splitting or extra explanation is needed |
| Quality verification has no visible evidence | Gate D quality evidence recording | Reviewers can directly see what was run, what passed or failed, and which dimension has no evidence |
| High-confidence security issues enter review | Gate E multi-tool security scanning | Secrets and severe, certain findings stop the push, so a detected secret does not enter the remote history; other high-confidence findings keep the PR in draft |
| Documentation and compatibility context is missing | Gate F docs and compatibility checks | Reviewers can understand external impact and rollback expectations |
| Commit history and squash result drift apart | Gate G commit hygiene + PR title rules | Keeps main-branch history aligned with PR intent |
| Draft / ready is decided by intuition | Confidence model + Gate-driven decision | Makes PR state evidence-based rather than subjective |
| The created PR can still be wrong after success | Gate H post-create verification | Ensures the created result matches the intended one |
| Verification gaps disappear silently | `Uncovered Risk List` | Makes residual risk visible, assignable, and trackable |
| A draft could not undo the damage | `blocks_publish`, checked before `git push` | Nothing is pushed and no PR is created |
| A PR is published without anyone deciding to | Started only by the user, publishing commands not pre-approved | Each publishing command asks the user first |

The March 2026 evaluation supports this clearly: `create-pr` passed all 34 assertions across 3 scenarios, while without-skill strict pass rate was only `29%`; even on the 12 substantive checks that do not depend on flow-structure assertions, with-skill was `100%` and without-skill only `58%`. So the value is not just "better organization." It is **a major increase in completeness and reliability at the PR creation stage.** In that evaluation the agents followed the written steps and did not use the bundled script. The split between publication blockers and draft-only gaps, the grading of quality per dimension, and the scan of the whole pushed range were added later and have not been evaluated.

## 6. Key Highlights

### 6.1 It Turns "Opening a PR" into a Delivery Process

This is the skill's central strength. It does not treat PR creation as a final click. It treats it as a formal delivery action before team review begins.

### 6.2 It Uses Gates to Lock Down the Steps Most Commonly Skipped

Many baseline behaviors can perform some of these checks part of the time. The advantage of `create-pr` is not that any single rule is magical. It is that auth, branch convention and sync checks, quality evidence, security, documentation, commit hygiene, and post-create verification are connected into one reliable chain. Each Gate also states what its failure means: stop publication, keep the PR in draft, or only warn.

### 6.3 The Confidence Model and Gate Results Reduce State Misclassification

The `confirmed / likely / suspected` layer is especially valuable. It shows how complete the evidence is, while the state itself follows from the Gate results, so `draft` / `ready` does not collapse into a rough binary switch. In the March 2026 evaluation, the run without the skill recommended draft for the clean change, for a reason unrelated to any check; with the skill, all three scenarios got the expected state.

### 6.4 It Prepares the Information Reviewers Actually Need

The fixed PR body and output contract both serve the same purpose: reducing reviewer comprehension cost. Reviewers do not have to hunt through prose to answer:

- why this change exists,
- what changed,
- where the risk is,
- what was tested,
- what remains uncovered.

The structure puts those answers in predictable places.

### 6.5 It Adds the Most Value Where the Baseline Is Weakest

The March 2026 report compares three skills, and `create-pr` has the largest pass-rate delta of the three (`+71 pp`). That is a strong signal that PR creation is not a naturally strong area for the baseline model and benefits heavily from a dedicated structured workflow.

## 7. When to Use It — and When Not To

| Scenario | Suitable | Reason |
|----------|----------|--------|
| Opening a formal PR to `main` | Yes | This is the core use case |
| Changes touching security, migrations, concurrency, public APIs, or infra config | Especially yes | Risk classification, Gate flow, and body structure materially improve delivery quality |
| Team uses squash merge | Especially yes | The main-branch commit takes its title from the PR title or from the only commit, and the skill checks both |
| The repository is not hosted on github.com | No | Gate A accepts only `github.com` remotes and stops otherwise |
| You only want a quick incomplete draft link and do not care about evidence or explanation | Not really | That runs against the skill's design goal |
| The task is writing code, fixing a bug, or reviewing code | No | Those belong to other skills or workflows |

## 8. Conclusion

The real strength of `create-pr` is not that it can call `gh pr create`. It is that it systematizes the decisions around PR creation that are easiest to skip or handle by feel. Through its Gates, it turns repository assumptions, branch convention and sync checks, quality evidence, security checks, compatibility notes, commit discipline, PR structure, and final state into a checkable delivery loop.

From a design perspective, the skill is a clear example of production-grade delivery principles: **confirm the operating assumptions first, then organize the review material; stop before the push when a draft could not undo the damage; make the risks explicit before asking others to review; state what is verified and what is still uncovered before deciding whether the PR is ready.** The March 2026 evaluation measured an earlier version of the skill, which already showed a large quality gain in a workflow area where the baseline model is especially weak.

## 9. Document Maintenance

This document should be updated when:

- the Gate flow, confidence model, non-negotiables, pre-approved tools, or output format in `skills/create-pr/SKILL.md` changes,
- the quality evidence rules, PR template, checklists, or configuration example in `skills/create-pr/references/` change,
- `skills/create-pr/scripts/create_pr.py` changes which failures stop publication and which only keep the PR in draft,
- key data in `evaluate/create-pr-skill-eval-report.md` that supports the claims here changes,
- the project's conventions around PRs to main, PR title rules, breaking-change disclosure, or rollout / rollback expectations change.

Review quarterly; review immediately if the `create-pr` skill undergoes substantial refactoring.

## 10. Further Reading

- `skills/create-pr/SKILL.md`
- `skills/create-pr/references/quality-evidence-rules.md`
- `skills/create-pr/references/pr-body-template.md`
- `skills/create-pr/references/create-pr-checklists.md`
- `skills/create-pr/references/create-pr-config.example.yaml`
- `skills/create-pr/references/merge-strategy-guide.md`
- `skills/create-pr/references/bundled-script-guide.md`
- `skills/create-pr/scripts/create_pr.py`
- `skills/create-pr/scripts/tests/COVERAGE.md`
- `evaluate/create-pr-skill-eval-report.md`
