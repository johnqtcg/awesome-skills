# Create PR Checklists

## Preflight Checklist

- [ ] Repository is valid (`git rev-parse --is-inside-work-tree`)
- [ ] Current branch is not `main`
- [ ] `origin` remote is configured
- [ ] `git remote get-url origin` resolves to the same `owner/repo` as `gh repo view`
- [ ] `git remote get-url --push --all origin` lists **every** write target and each resolves to that same `owner/repo` (a remote can hold several push URLs and one push writes to all of them; without `--all` git returns only the first)
- [ ] Fetch slug, every push slug, and the `gh` slug are compared in a single check, and the evidence line names every source compared
- [ ] GitHub auth is valid (`gh auth status -h github.com`)
- [ ] Base branch protection is validated (`gh api repos/{owner}/{repo}/branches/main/protection`), or recorded as an uncovered risk when it cannot be read or the check is switched off
- [ ] No unresolved merge conflicts/conflict markers — every changed file is scanned whatever its extension or size, including files marked `-diff` (`git grep --no-color -naE`), not a fixed extension list
- [ ] A branch behind `origin/main` is opened as a draft at most; a failed fetch or `merge-base` comparison blocks publication
- [ ] A disabled conflict scan is recorded as an uncovered risk and keeps the PR draft — never reported as a pass
- [ ] `main` is refused as the head branch whatever the base is
- [ ] `.create-pr.yaml/.json` exists or CLI overrides are explicitly provided

## Scope and Risk Checklist

- [ ] Changed files summarized against `origin/main`
- [ ] High-risk areas identified (auth, payments, migrations, concurrency, secrets, public API)
- [ ] Breaking change impact documented
- [ ] Rollback strategy documented
- [ ] Problem, approach, risk, rollback, monitoring, and migration notes contain change-specific content

## Quality Evidence Checklist

- [ ] Project-standard test command executed
- [ ] Lint/static analysis command executed
- [ ] Build/compile check executed (if applicable)
- [ ] Each of test / lint / build carries its own verdict: `executed: <cmd>`, `FAILED: <cmd>`, `N/A (declared)`, or `uncovered: <reason>`
- [ ] A dimension with no executed command is recorded as an uncovered risk and keeps the PR in draft — not reported as a pass because the other commands succeeded
- [ ] Opaque wrapper commands (`make ci`), shell expressions (`a && b`), and anything whose tool names appear only inside arguments are credited to a dimension only via explicit `quality.<dimension>_cmd` declaration
- [ ] Classification reads argv[0] and its subcommand/target — never a text search over the command string (`printf '%s' 'go test ./...'` must earn nothing)
- [ ] A recognised tool in a non-executing mode earns nothing: dry-run (`make -n`), list/collect-only (`pytest --collect-only`, `cargo test --no-run`), skip switch (`mvn -DskipTests`, `gradle -x test`, `npm run … --if-present`), `--help`, `--version`
- [ ] Run-mode rejection is per tool, not global — `make -n` is a dry run while `pytest -n 4` executes; `make -q` is a question while `mvn -q` is quiet
- [ ] Bundled short options are expanded left to right over the raw token (`make -sn`, `make -snj2`, `make -nf./Makefile` all refused), stopping only at a value-taking letter or a non-letter so `make -sj2`, `make -fMakefile.test`, `mvn -Pdev`, and `ctest -R^smoke$` stay credited
- [ ] The value-taking letter set contains only options that really take a value — a wrong entry ends the scan and hides a dry-run letter behind it
- [ ] **Explicit `quality.<dimension>_cmd` declarations pass through the same run-mode check** — declaring a dimension states intent, not execution
- [ ] Flag-carrying environment variables are parsed from the command text **and** from the environment the checks will actually inherit (`MAKEFLAGS`/`GNUMAKEFLAGS`, `GOFLAGS`, `PYTEST_ADDOPTS`, `MAVEN_ARGS`); `MAKEFLAGS=n` is `make -n`, `MAKEFLAGS=sn` is `-s -n`, and `MAKEFLAGS=` in the command clears an inherited value
- [ ] Duplicate assignments resolve last-wins (`MAKEFLAGS=s MAKEFLAGS=n` is a dry run; `MAKEFLAGS=n MAKEFLAGS=s` is not), a shell prefix replaces the inherited value, and a command-line variable assignment is cumulative with the environment — refuse if **either** layer blocks
- [ ] `VAR=value` is treated as an assignment only for tools that accept one (make/just/task), not as a path argument elsewhere
- [ ] Checks run under `/bin/sh -c` with the inherited environment, and the run-mode check reads that same environment — no login profile or `~/.zshenv` adds variables the gate never saw
- [ ] A test command that exits 0 but whose output reports that no test ran (`[no tests to run]`, `1 skipped, 3 deselected`, `Ran 0 tests`) earns no test credit; a direct `go test` must report at least one test that ran
- [ ] Every command source (explicit declaration, `check_cmd`, discovery) goes through one execution-mode gate, and a refused declaration is reported against its dimension
- [ ] Failures are included in PR body when present

## Security Checklist

- [ ] Sensitive filename scan covers `.env*`, private-key names, `.pem`, `.key`, `.p12`, and `.pfx`
- [ ] Added-line secret scan includes docs, comments, and extensionless files unless an explicit allow-pattern is justified
- [ ] Scan covers every commit in `git rev-list origin/main..HEAD`, not only the net `origin/main...HEAD` diff (a secret added then deleted is still pushed)
- [ ] Scan covers the commit messages in that range (structural patterns), since `git push` transmits them
- [ ] Every armored private key is recognised (`-----BEGIN … PRIVATE KEY-----`, including RSA, EC, OPENSSH, ENCRYPTED, PGP), not only PKCS#8 `BEGIN PRIVATE KEY`
- [ ] The secret-scan policy in effect comes from `origin/main` or an explicit `--config`, never from a config file the branch itself changed
- [ ] File paths are enumerated with `--name-only -z --diff-filter=ACMR` and `-c core.quotePath=false`, not parsed from `+++` headers — binary patches, empty new files, and pure renames have no header, and non-ASCII paths arrive escaped
- [ ] Incomplete range evidence (rev-list failure, commit cap exceeded) fails closed as a publication blocker
- [ ] Allow patterns and placeholder checks are matched against the credential value/token itself, never against the whole added line or a path; only `secret_scan.exclude_paths` exempts a path
- [ ] A finding that exists only in history is remediated by rewriting history, not by adding a deletion commit
- [ ] `gosec` executed in every changed Go module, wherever its `go.mod` is, or explicitly unavailable
- [ ] `govulncheck` executed in every changed Go module, or explicitly unavailable
- [ ] Their results are graded by the table in `SKILL.md` (Gate E), not by `gosec`'s exit status
- [ ] No unresolved high-confidence security finding before marking ready
- [ ] Any high-confidence secret finding stops publication before push, including draft publication

## PR Publication Checklist

- [ ] No `blocks_publish` result exists before running `git push -u origin HEAD`
- [ ] Effective PR title passes Conventional Commit, length, period, and imperative checks (an invalid title blocks publication)
- [ ] Non-merge commit subjects pass the same checks and commit bodies have no line over 72 characters (a failure keeps the PR draft; merge commits are skipped)
- [ ] An existing PR is updated only when it comes from this repository, never a fork PR with the same branch name
- [ ] Full diff and commit relevance were reviewed before using `--confirm-self-review`
- [ ] Branch pushed (`git push -u origin HEAD`)
- [ ] PR created or updated with `base=main`
- [ ] PR title is action-oriented and specific
- [ ] PR body includes required sections and evidence
- [ ] Reviewer list/labels/milestone applied (if requested)
- [ ] Draft/ready state matches gate results
- [ ] Gate H asserts base, head, title, body, state, and draft mode from `gh pr view`

## Skill Maintenance Checklist

- [ ] `bash skills/create-pr/scripts/run_regression.sh` passes
- [ ] Contract tests cover gate ordering, readiness confidence, output contract, and reference links
- [ ] Golden scenarios execute the script decision functions for ready/draft, suppression, blocker, and publication outcomes
- [ ] Branch-protection tests cover both protected and unprotected branches
- [ ] Secret/conflict heuristic tests cover false-positive and true-positive cases
- [ ] Push-range secret tests cover a credential that exists only in an intermediate commit
- [ ] Gate D tests cover a missing tool, an unclassifiable command, and a declared-N/A dimension
- [ ] `scripts/tests/COVERAGE.md` counts are verified against the loaded modules, not hand-maintained
- [ ] `python3 scripts/create_pr.py --help` works after changes

## Uncovered Risk Entry Format

Use this exact shape for each uncovered item:

- Area:
- Why uncovered:
- Potential impact:
- Follow-up action:
- Suggested owner:
- Due date:

## Compatibility Checklist

- [ ] `compat_status` is set to `compatible` or `breaking` — `unknown` keeps Gate F suppressed
- [ ] The rendered body states `unknown — not assessed` (never `non-breaking`) when compatibility was not assessed
- [ ] Breaking changes carry executable migration steps
