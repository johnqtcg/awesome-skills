# Create-PR Skill — Test Coverage Matrix

Counts in the table below are **verified by** `test_skill_contract.py::test_coverage_doc_matches_the_real_test_counts`,
which loads each module and compares its test count to this file. A hand-edited
number that drifts from reality fails the suite instead of quietly misreporting.

| Module | Tests |
| --- | ---: |
| `scripts/tests/test_create_pr.py` | 107 |
| `scripts/tests/test_integration_repo.py` | 84 |
| `scripts/tests/test_skill_contract.py` | 75 |
| `scripts/tests/test_golden_scenarios.py` | 17 |
| **Total** | **283** |

## Script Unit Tests (`test_create_pr.py`)

- added-line parsing, allowlists, environment references, high-signal tokens, comments, and alphabetic-only passwords;
- **git path decoding**: C-style quoted paths (`\"`, `\\`, `\n`, octal escapes) resolve to the real path, including inside a patch `+++` header;
- **allow patterns scoped to the matched credential**: an `example` comment on the same line does not exempt a real token; a matching placeholder *value* still does;
- **push-range evidence**: commit attribution on findings, deduplication preferring the net-diff position, fail-closed on `rev-list` failure and above `SECRET_SCAN_COMMIT_LIMIT`, and Gate E turning incomplete range evidence into a publication blocker;
- `.env` variants plus sensitive `.pem`, `.key`, `.p12`, and related filename detection;
- file filtering, config merging, GitHub remote-slug parsing, and branch-protection parsing;
- Conventional Commit subject length, trailing-period, and imperative-mood heuristics;
- **repository identity**: fetch URL, **every** push URL (`git remote get-url --push --all origin`), and `gh repo view` must agree; a second push URL pointing at another repository or at a non-GitHub target is a hard publication blocker, and the evidence line must name every compared source;
- **Gate D per-dimension coverage**: missing linter, unclassifiable `make ci`, explicit `--test-cmd/--lint-cmd/--build-cmd` declarations, declared `not_applicable`, failing-vs-uncovered distinction, Makefile target probing without executing `make`;
- **argv-based classification**: a command that only prints tool names (`printf '%s' 'go test ./...; golangci-lint run'`) and shell expressions earn no dimension, while quoted arguments (`go test -run 'A;B'`) stay classifiable;
- **non-executing run modes**: 22 dry-run / list-only / skip / help / version forms earn nothing, while 11 genuinely executing forms stay credited — including the per-tool traps `pytest -n 4`, `mvn -q test`, and `ctest -V`;
- **bundled short options**: 21 bundles earn nothing — including value-bearing ones (`make -snj2`, `make -nf./Makefile`, `make -nj2`, `gradle -qmi`, `ctest -Nj4`) — while 30 forms whose bundle letter consumes a value stay credited (`make -sj2`, `make -fMakefile.test`, `make -Onone`, `mvn -T4`, `mvn -Vq`, `gradle -Pver=1`, `ctest -R^smoke$`, `go test -run TestNoop`); the value-taking letter table is itself asserted (`mvn -o` must not be in it);
- **declaration vs execution**: `quality.<dimension>_cmd` pointing at a dry run is refused and reported against its dimension; `find_non_executing_segment` scans each shell segment and leaves unrecognised wrappers declarable;
- **assignment precedence**: duplicate assignments resolve last-wins in both layers (`MAKEFLAGS=s MAKEFLAGS=n` refused, `MAKEFLAGS=n MAKEFLAGS=s` credited), a shell prefix replaces the inherited value, a command-line assignment is cumulative with it, and `VAR=value` counts as an assignment only for make/just/task;
- **run modes from the environment**: 9 flag-carrying assignments refused (`make MAKEFLAGS=n`, `MAKEFLAGS=sn make`, `GOFLAGS=-n go test`, `PYTEST_ADDOPTS=--collect-only`, `MAVEN_ARGS=-DskipTests`, …) and 10 harmless ones credited (`MAKEFLAGS=s`, `MAKEFLAGS=`, `MAKEFLAGS=j2`, `make TESTS=1 build`, `CGO_ENABLED=0 go test`, `PYTEST_ADDOPTS=-n 4`, …); make's bare-letter bundle semantics, per-tool variable scoping, and command-over-environment precedence;
- **the check shell**: commands run under `/bin/sh -c` with the inherited environment, which is what the run-mode check reads; a variable exported only from `$ZDOTDIR/.zshenv`, `.zprofile`, `.profile`, or `$ENV` does not reach them (the previous `zsh -lc` read the first two);
- **zero-test reports** (outputs captured from go 1.26.1, pytest 8.4.2 and unittest on Python 3.9.6; cargo/ctest samples from their documented format): `[no tests to run]`, `[no test files]`, `-v` runs whose tests all skip, `-json` events, `-cover` and cached lines, pytest summaries with only skips, `-qq` with no summary, unittest `Ran 0` and all-skipped runs, cargo `0 passed`, ctest `No tests were found`, and an unrelated `… in 0.5s` line that must not read as a pytest summary; a direct `go test` must report a test that ran (under `-bench`, `-fuzz`, or `-exec` — in the arguments or in GOFLAGS, prefixed or inherited — only `-v`/`-json` counts), a `go test` whose report is redirected away earns nothing, other commands lose credit only on an explicit zero, and through a wrapper `[no test files]` is no zero report (a polyglot `make test` that also runs jest stays credited); colour-forced pytest and Python 3.14 unittest summaries are read after stripping escapes; Gate D reports the withheld test as uncovered with its own action;
- **GOFLAGS from go's env file**: `go env -w GOFLAGS=-n` (a temporary `GOENV` file) is read through `go env GOFLAGS` and refuses `go build ./...`; an empty `GOFLAGS=` prefix does not clear it, while an empty `MAKEFLAGS=` prefix still clears make's inherited value;
- **PR body honesty**: `compat_status=unknown` renders `unknown — not assessed` plus the open questions, never `non-breaking`; quality coverage table rendering;
- **conflict-marker detection by `git grep`**: every tracked text file whatever its extension or size (`.rs`, `Dockerfile`, `.kt`, a file over 1 MiB, a non-ASCII name), while inline markers, heading underlines, indented and eight-character markers, and a binary with a marker mid-line are ignored and a failed scan is reported; the holes found in the first `git grep` version are pinned: a `-diff` lockfile (skipped by `-I`), a Latin-1 byte on a marker line (crashed the decode), a lone CR, a path with a leading space, `color.ui=always` (zero hits parsed), and git reporting a match the parser cannot read (now a failed scan, never a pass);
- low-risk versus ready-blocking suppressions;
- tailored PR body rendering and mandatory breaking-change migration narrative;
- existing-PR updates, hard-blocker/query-failure no-push behavior, and Gate H metadata/body assertion failures;
- **2026-12-16 review**: a fork PR with the same branch name is never edited (alone, and listed before the user's own PR); the default body path is a fresh `mkstemp` file under `$TMPDIR`; config switches must be real booleans (`create_pr: "false"`, `secret_scan.enabled: "no"`, …) and `docs_status` / `compat_status` must take the CLI's values (`non-breaking` refused, YAML `no` → `no`);
- **2026-12-29**: a switched-off branch-protection check leaves Gate A `SUPPRESSED` with an uncovered risk (PR `likely`, still ready); several suppressed gates are `suspected` and draft; one failing command makes its dimension `FAILED: <cmd>` although another command for it passed; discovery runs in every changed Go module, also when no `go.mod` is at the repository root, and a changed module whose run shows no test keeps the test dimension uncovered; `|`, `<type>`, and line breaks keep the PR body tables intact; a label that `gh` refused is named in Gate H's evidence line.

## Repository Integration Tests (`test_integration_repo.py`)

Real local Git repositories with a bare `origin`:

- clean, requested-head mismatch, oversized, and conflict-marker branches; the size warning counts the same lines whatever words the file names contain (`a/file changed.go`);
- **a branch behind main** fails Gate B as a ready blocker only (`can_publish` true, mode draft), unless a publication blocker such as a dirty tree is also present;
- **conflict markers in `.rs`, `.c`, `Dockerfile`, `.kt`, and `.txt` files**, each missed by the former extension list; by default a marker in a file the branch does not change is not reported, `scan_changed_files_only: false` reports it, and `exclude_paths` still drops `vendor/`;
- **real test runners that exit 0 without running a test**, on a suite whose only test fails: `go test -run '^$'`, `go test -skip .`, `go test -run '^$' -bench XXX`, `go test -exec true`, `GOFLAGS='-run=^$ -bench=XXX' go test`, and `go test -run '^$' ./... > /dev/null` leave test uncovered while `go test ./...` fails; a `make test` wrapper whose output shows `[no tests to run]` is not credited; a real pytest run whose selection is all skipped is not credited, and the full run fails;
- content secrets, `.env` filenames, docs-comment passwords, environment-reference exemptions, and safe deletion of a sensitive file;
- **assignment precedence against real make**, 10 rows across both layers and both directions (`s → n` and `n → s`), each asserting the marker count before the verdict;
- **Gate D against a real Makefile**, graded by side effect: targets that write marker files are credited (`make test lint build`, `make -sj2 …`, `MAKEFLAGS= make …` under a hostile environment, and an exported `MAKEFLAGS=s` → three markers, PASS), and are not under `make -n`, `make -sn`, `make -snj2`, `make -nf./Makefile`, `make -nj2`, `make MAKEFLAGS=n …`, **an exported `MAKEFLAGS=n` with no custom command at all (auto-discovered targets)**, or when any of those is declared through `quality.test_cmd`/`lint_cmd`/`build_cmd` (no markers, SUPPRESSED, three uncovered risks) — while a declared wrapper that really runs them (`make ci`) stays PASS;
- **secret and sensitive filename introduced in one commit and deleted in the next** — clean net diff, still a publication blocker, finding attributed to its commit;
- **binary (`client.p12`), empty (`id_rsa`), and renamed (`server.pem`) sensitive files that exist only inside the pushed history** — none of these produce a `+++` patch header;
- **a non-ASCII path (`配置.go`) carrying a hardcoded password** — the escaped display form used to drop the file from the content scan;
- **paths needing quoting** (`a b.go`, `q"uote.go`, `back\slash.go`, and a filename containing a newline) — all four must be scanned, which requires both the NUL-separated name list and decoding the quoted `+++` header;
- **a clean multi-commit branch records how much history the gate read** (`push range scan: N commit(s)`);
- user-supplied invalid PR titles;
- explicit commit-scope/full-diff self-review confirmation and 72-character commit-body enforcement;
- **publication tiers** (`PublicationTieringTests`, 2026-12-16): a long commit-body line, a Markdown hard line break (`git diff --check`), and a non-conventional commit subject fail Gate G as ready blockers only; merging `origin/main` into the branch stays PASS with the default title taken from the non-merge commit; an invalid PR title and an unrunnable `git diff --check` still block publication; `main` is refused as head with `--base develop`; a disabled conflict scan is `SUPPRESSED` with an uncovered risk; `examples/…/client.p12`, `resampled-data/.env.production`, and `dummy-service/id_ed25519` are flagged by filename while `exclude_paths` still exempts a path;
- **the default body path end to end** (`DefaultBodyPathTests`): the script, run without `--pr-body-out`, prints its report and writes the body under `$TMPDIR`; Gate C's size warning appears in the evidence line;
- **credentials Gate E let through until 2026-12-04** (`SecretScanCoverageTests`, each reproduced on a real repository before the fix): all seven armored private-key headers in a plain `.txt` (RSA, EC, DSA, OPENSSH, ENCRYPTED, PKCS#8, PGP — only PKCS#8 was caught), a Google API key and a fine-grained `github_pat_` token, a branch whose own `.create-pr.json` disables, allow-lists or path-excludes the scan (FAIL plus a `NOTE:` naming the ignored change), and a token in a commit message. The pass side is pinned too: a public certificate and public key, an allow pattern already merged on `origin/main`, an explicit `--config`, and a commit message that merely says `password: reset_flow…`. Since 2026-12-29 also a token in a file whose name begins or ends with a space, and one in a `b/` directory under `diff.noprefix`, `diff.mnemonicPrefix`, or `diff.dstPrefix`, in the net diff and in a commit that a later one reverts;
- **Go security tools** (`GoSecurityToolTests`, 2026-12-29, stand-in `gosec` / `govulncheck` on PATH): both run once in every changed module and in no other, including a repository whose only `go.mod` is in a subdirectory, module directories named `a b` and `服务`, a change that touches only non-ASCII file names (added, renamed, deleted), a file moved from one module to another (both are checked), a module that lost its last Go file (left out: the real `gosec` exits 1 there without a report), and a run started in a subdirectory; a missing or switched-off tool is a recorded gap; a change outside every module says so. `gosec` findings are graded by severity and confidence (six combinations, one of them an unknown grade), a report that is unreadable, lists a package it could not analyse, or fails without a finding blocks publication with its reason, and so does a failing `govulncheck`;
- **what the author sees** (`EvidenceLineTests`, 2026-12-29): the printed report and the PR body both show the branch-name warning, an ignored secret policy, an ignored `not_applicable` entry, a quality command that earned no credit although another one covers its dimension, and the place of conflict markers, secrets, whitespace errors, long commit lines, and title errors; the text of a matched token appears in neither;
- **exit codes** (`ExitCodeTests`, 2026-12-29): six combinations of Gate A and Gate H through `main()`, among them a Gate H failure after a suppressed gate (2, not 1) and a dry run (0).

## Contract and Prose/Script Consistency Tests (`test_skill_contract.py`)

- portable two-field frontmatter and an executed fail-closed validation-runner failure path;
- Gates A–H, hard-publication/readiness semantics, title/body rules, reference links, and output order;
- size thresholds, gate statuses, confidence levels, secret-scan semantics, and prose/script consistency;
- **push-range scan, fail-closed range failure, allow-pattern scope, push-URL verification, quality dimensions, and compatibility labels are pinned on both sides** (SKILL.md prose ⇄ `create_pr.py`);
- **the SKILL.md fallback range-scan loop is executed** against a repository whose secret exists only in an intermediate commit — a documented recipe is untested code until it runs — and again for a typed RSA key that exists only in history plus a token in a commit message;
- **credential formats are checked by matching, not by keyword**: twelve real-shaped samples (seven private-key headers, AWS, GitHub classic/OAuth/fine-grained, Slack, Google) must match a script pattern *and* every Gate E `grep -En` pattern in SKILL.md, run through a real `grep -E`; a certificate and a public key must match none; the net-diff and per-commit patterns must be identical strings;
- **allowed-tools pre-approves nothing that publishes or writes**: `npm publish`, `cargo publish`, `make release`, `make test release` and `Write`/`Edit` are rejected the way the permission layer matches, while `make test|lint|build` stay covered;
- **GitHub squash-message rules are pinned to the documented behaviour** (1 commit → that commit's title and message; 2+ → PR title plus commit list; only "title and description" carries body text) and the previous over-claims are forbidden strings;
- PR body/checklist/config/merge-guide contracts; conflict-marker command correctness in both directions (markers match, a lone `=======` heading underline does not);
- **the Gate B conflict-marker command in SKILL.md and the script are run on one real repository** and must report the same eight lines in `.rs`, `.c`, and `Dockerfile` files and a `-diff` lockfile, nothing in a heading underline or an inline marker, and nothing in a file already on `main` that the branch does not touch;
- **Gate D's specification is split on purpose**: SKILL.md must state the three conditions and name `references/quality-evidence-rules.md`, and must not regrow the per-tool tables; every run-mode, precedence, and zero-test rule is checked against the union of the two; the documented check shell is the script's `CHECK_SHELL`;
- this coverage document's own counts;
- **2026-12-16 review** (`ReviewFixContractTests`, plus the allowed-tools tests): the Quick Reference blocker column matches the publication tiers; the Command Playbook passes `--draft` after the Gate E step and uses no fixed `/tmp` path; the example config sets no repo-wide `docs_status` / `compat_status` and loads under strict validation (PyYAML); `git fetch` / `git ls-remote` with `--upload-pack` are not approved, and the approved forms that still write or execute (`git diff --output`, `go test -exec`, `go vet -vettool`) are pinned and named in SKILL.md;
- **2026-12-29**: the Fixed Process and the Quick Reference are numbered without gaps and decide draft or ready before `gh pr create`; the Gate C and Gate E path commands of SKILL.md are run on a repository with `证书.pem`, `a b.key`, and `配置.go`; every verdict that Gate D renders is named in SKILL.md, the checklist, and each row of the body template.

## Golden Scenario Tests (`test_golden_scenarios.py`)

Nine fixtures cover ready flow, low-risk branch-protection suppression, behind-main draft-only publication, high-risk changes, oversized changes, quality gaps, existing PR updates, squash-title priority, and secret publication blocking.

Fixtures do not test prose presence alone: each fixture constructs real `GateResult` inputs and executes `determine_confidence`, `determine_pr_mode`, and `can_publish` against its expected outcomes.

## Running

```bash
bash skills/create-pr/scripts/run_regression.sh   # frontmatter + CLI smoke + full suite
python3 -m unittest discover -s skills/create-pr/scripts/tests -p "test_*.py"
```
