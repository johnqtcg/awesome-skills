# Bundled Script — create_pr.py

Use `scripts/create_pr.py` for one-click gate execution, PR body generation, and PR create-or-update.

## Behavior

- If the current branch already has an open PR to `main`, the script updates title/body instead of creating a duplicate PR. Only a same-repository PR (`isCrossRepository: false`) counts: `gh pr list --head` takes a branch name and no owner, so a fork PR whose branch has the same name is listed too, and it is never edited.
- Without `--pr-body-out`, the body goes to a new file in the temp directory (`$TMPDIR` when set), and the report prints its path as `pr_body:`.
- Config switches must be booleans and `docs_status` / `compat_status` must take the CLI's values; anything else fails the load (exit 2) instead of being guessed. A quoted `create_pr: "false"` used to read as true. An unquoted YAML `yes` / `no` for `docs_status` is accepted.
- `--repo` may name any directory of the repository. The gates, `--check-cmd`, and the configured commands run from the top of its work tree, and `.create-pr.yaml` is read from there.
- Draft/ready state is reconciled from gate results: `confirmed` is ready; `likely` (one suppressed gate) is ready only when that suppression has low residual risk; `suspected` (a failed gate, or several suppressed ones) and any ready-blocking gap stay draft.
- Hard publication blockers are checked before `git push`. Repository/auth mismatch, unsafe branch state, incomplete security evidence, high-confidence secret findings, Go security findings that `SKILL.md` (Gate E) grades as publication blockers, and invalid PR titles create no remote side effect.
- A gate's findings and warnings are in its evidence line, which the report and the PR body both show. A matched secret appears there as `path:line [kind]` only. Only `--json-out` carries a gate's `details`, and those include the matched line: keep that file out of the repository and the PR.
- Gate A validates the fetch URL, **every** push URL (`git remote get-url --push --all origin` — one push writes to all of them) and `gh repo view` as a single identity; any mismatch or unparseable URL blocks publication.
- Gate D grades test / lint / build separately. A dimension with no executed command becomes an uncovered risk and keeps the PR in draft; declare it with `quality.<dimension>_cmd`, `--test-cmd` / `--lint-cmd` / `--build-cmd`, or `--quality-na <dimension>`.
- Dimension credit is derived from a command's argv, not its text. Only simple known commands (optionally prefixed `cd <dir> &&`) and named task-runner targets are classified; wrappers and shell expressions stay unclassified and need an explicit declaration.
- A recognised tool in a non-executing mode (`make -n`, `make -sn`, `pytest --collect-only`, `cargo test --no-run`, `mvn -DskipTests`, `--help`, `--version`) earns nothing: a correct command name is not evidence that the check ran. Flags are tracked per tool (`make -n` and `pytest -n` mean opposite things), bundled short options are expanded left to right over the raw token (so `make -snj2` and `make -nf./Makefile` are refused while `make -sj2` is credited), and `go` is exempt from expansion because Go flags do not bundle.
- Dimension attribution and execution-mode validation are separate steps, and **both** apply to `quality.<dimension>_cmd` / `--test-cmd` / `--lint-cmd` / `--build-cmd`. Declaring a dimension for `make -n test` does not make it count; the gate reports `uncovered: test was declared via config:test_cmd but the command runs no check`.
- Quality and security commands run under `/bin/sh -c` with the environment the script inherited; no login profile or `~/.zshenv` is read on top of it, and no zsh is required. Execution-mode validation reads that same environment: `MAKEFLAGS`, `GNUMAKEFLAGS`, `GOFLAGS`, `PYTEST_ADDOPTS`, and `MAVEN_ARGS` are parsed both from assignments in the command and from the inherited value. An exported `MAKEFLAGS=n` therefore stops even the auto-discovered `make test` from counting. Duplicate assignments resolve last-wins, a shell prefix replaces the inherited value, and a make-style argument assignment is cumulative with it — the gate refuses if either layer carries a non-executing switch.
- A test command that exits 0 still earns no test credit when its output shows that no test ran: `go test -run '^$' ./...` prints `[no tests to run]`, and `pytest -k slow` whose selection is all skipped prints `N skipped`. A direct `go test` must report at least one test that ran; other commands lose the credit only on an explicit zero report. The gate reports `uncovered: <cmd> exited 0 but its output reports that no test ran (…)` and keeps the PR draft. Details and limits: `references/quality-evidence-rules.md`.
- Gate B finds conflict markers with `git grep --no-color -z -n -a -E '^(<<<<<<<|>>>>>>>)( |$)'` over tracked files — every extension, any size, files marked `-diff` included — and by default reports only the files the branch changes. The output is read as bytes, so a non-UTF-8 byte in any tracked file cannot crash the gate, and a match git reports but the parser cannot read is a scan failure, never a pass. A branch that is behind `origin/main` fails Gate B as a ready blocker only: the PR can be published as a draft. A disabled conflict scan leaves Gate B `SUPPRESSED` with an uncovered risk, draft only. A failed `git grep`, fetch, or `merge-base` comparison blocks publication, and so does `main` as the head whatever `--base` says.
- Gate G blocks publication only for an invalid effective PR title (or a check that could not run). Commit subjects, body lines over 72 characters, and `git diff --check` findings keep the PR in draft. Merge commits are skipped, and without `--title` the default title is the newest non-merge commit subject.
- Gate E scans added lines and sensitive filenames for the net diff **and** for every commit in `git rev-list origin/main..HEAD`; findings that exist only inside the pushed history are reported with their commit. Paths come from git's NUL-separated `--name-only --diff-filter=ACMR` output (so binary, empty, and renamed files count) with `core.quotePath=false` (so non-ASCII paths are not escaped). Every commit **message** in the range is scanned too, with the structural patterns only (armored private keys, AWS, GitHub classic and `github_pat_`, Slack, Google `AIza…`); a match is a publication blocker. Allow patterns match credential values, never paths: only `secret_scan.exclude_paths` exempts a path from the filename check.
- Gate E runs `gosec -fmt=json -exclude-dir=testdata ./...` and `govulncheck ./...` in the directory of every changed Go module that holds Go files, also when no `go.mod` exists at the repository root (a `go.mod` below `testdata` is a fixture and does not count), and grades the results by the table in `SKILL.md` (Gate E).
- Gate H reads `body` as well as base/head/title/draft state and fails unless every field matches the requested PR.
- The script reads repo config from `.create-pr.yaml` / `.create-pr.yml` / `.create-pr.json` by default. **Its `secret_scan` section is taken from `origin/main`, not from the branch:** the file is part of the push, so a branch could otherwise disable or allow-list the scan of its own commits. When the branch's copy differs, Gate E prints `NOTE: secret_scan in … differs …` and scans with the base revision's settings (built-in defaults if the file is not on `origin/main`); the change applies once merged. `--config <path>` and `--no-secret-scan` are explicit user decisions and are honoured as given.
- CLI flags override config values.
- Branch protection validation is enabled by default and can be controlled by config/CLI. Switched off, it leaves Gate A `SUPPRESSED` with an uncovered risk, the same as a rule the script cannot read; the PR may still be ready.

## Examples

```bash
# Run Gate A-G and generate PR body only (no push / no PR changes)
python "<path-to-skill>/scripts/create_pr.py" \
  --repo "." \
  --base main \
  --dry-run \
  --docs-status yes \
  --compat-status compatible

# One-click: run gates, generate body, then create-or-update PR to main
python "<path-to-skill>/scripts/create_pr.py" \
  --repo "." \
  --title "feat(api): add quota guard" \
  --issue "ABC-123" \
  --problem "Unbounded requests can exhaust the shared worker pool." \
  --approach "Reject excess work at the API boundary behind a feature flag." \
  --risk "Valid burst traffic may be throttled." \
  --rollback "Disable the quota guard flag; no data rollback is required." \
  --monitoring "Watch rejection rate and worker saturation." \
  --migration-notes "No migration is required." \
  --confirm-self-review \
  --reviewers "alice,bob" \
  --create-pr

# Use repository config (recommended)
cp "<path-to-skill>/references/create-pr-config.example.yaml" ./.create-pr.yaml
python "<path-to-skill>/scripts/create_pr.py" --repo "." --create-pr

# Override config at runtime
python "<path-to-skill>/scripts/create_pr.py" \
  --repo "." \
  --config ".create-pr.yaml" \
  --branch-protection \
  --check-cmd "go test ./..." \
  --check-cmd "golangci-lint run" \
  --build-cmd "go build ./..." \
  --quality \
  --security-tools \
  --create-pr

# Run the full skill regression suite (contract + golden + script tests)
bash "<path-to-skill>/scripts/run_regression.sh"
```

## Exit Codes

- `0`: all required gates passed (ready).
- `1`: at least one gate is suppressed/uncovered; the result is ready only for explicitly low-residual-risk suppression, otherwise draft.
- `2`: at least one gate failed. Hard publication failures stop before push; softer quality/body failures may publish only as draft.
