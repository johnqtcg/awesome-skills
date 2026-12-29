# git-commit — why the contracts are what they are

**Load this only when maintaining the skill.** `SKILL.md` states the rules an
invocation needs; this file holds the measured evidence behind them, so the
operational instruction stays short and the reasoning is not lost. Every claim
below was reproduced, not assumed. Verified environments are listed at the end.

## Reads fail closed, at every stage

In a pipeline the shell reports the **last** command's status, so `git … | awk`
returned awk's `0` even when git died — and an empty result is indistinguishable
from "nothing found". Injecting a failing `git diff` made `secret-scan.sh` exit 0
with empty stdout while a staged AWS key and a `.pem` went unreported.

Checking git alone was not enough either: with a broken `awk` the scan still
exited 0, having printed only the filename check. Every script now sets
`set -o pipefail` and checks each pipeline, and each failing stage reports itself
by name — two failed stages print two `SCANNER_ERROR` lines.

*Unknown is not none.* `detect-ecosystems.sh` uses empty output to mean "no
ecosystem", which §4 turns into "quality gate: not detected"; a failed read there
would have skipped the gate silently, so it exits 2 instead.

## Paths are read raw, never in git's display form

`--name-only` honours `core.quotePath`, so `源码/模块/配置.py` arrives as
`"\346\272\220…"`. The extension then parses as `py"`: a stage of CJK-named
sources selected **no gate at all**, `*.pem` stopped matching, and a reported
path could not be reopened with `git show`. Path lists now use `-z`; the patch
stream runs under `-c core.quotePath=false`; and §1, §2 and §7 do the same,
because the agent shows those paths to the user and feeds them back to `git add`.

`tr '\0' '\n'` splits a path containing a literal newline. That over-reports
(an extra candidate), which is the safe direction for a scanner and for scope
(extra candidates omit the scope rather than invent one).

The scoping snippets in `quality-gate-*.md` read their lists the same way since
2026-12-29. Before that a module named `支付` mapped to no directory and dropped
out: staged next to an ASCII-named module, only the ASCII one was tested, and
nothing said so. What else decided their form, all run on macOS:

- An unquoted `$LIST` splits at spaces in bash and not at all in zsh. The lists
  are arrays, expanded as `"${LIST[@]}"` (same result in bash 3.2, bash 5.3 and
  zsh 5.9).
- BSD `paste -sd,` needs an operand. Without the `-` it prints its usage, the
  Maven list came out empty, and every stage ran the full `mvn test`.
- A `for` loop returns the status of its last round, so a failing crate followed
  by a passing one exited 0. Each round now ends in `|| exit`.
- Maven 3.9.12 accepts `-pl "core,支付,my mod"`. Go 1.26 refuses an import path
  with a non-ASCII letter or a space, but not such a file name: `api/配置.go` is a
  legal package, which the old snippet passed on as `./"api`.

`GateReferenceSnippetTests` runs the snippets out of the reference files with stub
build tools.

## Deletions select their gate

`--diff-filter=d` once excluded them, so `git rm helper.py` alongside a
JavaScript edit selected only the Node gate — while the Python package no longer
imported. Removing a file is the change most likely to break its ecosystem's
build. `--no-renames` additionally makes `foo.py -> foo.txt` show both sides.

## Detection and the redaction cut are separate decisions

One function once did both, so the 20+ character blob rule could only run as a
fallback: `SESSION=<40 chars> password = x` cut at `password` and printed the
session token in full — on the finding line itself, not merely in context.
`detect_at()` decides whether a line is a finding; `cut_at()` takes the earliest
of credential shape, sensitive key, and blob. The blob rule never creates a
finding (every long identifier would become one) but always constrains the cut.

The keyed pattern was also case-sensitive and required `=`, so `"password": "x"`
in JSON and `PASSWORD =` in a properties file were invisible — and, being
undetected, printed verbatim in context. Matching is now case-insensitive over
`:` and `=`, via `tolower()` under `LC_ALL=C` (a locale-aware `tolower` can
change byte length and slide the cut).

Residual risk, stated rather than papered over: a short literal not attached to a
sensitive key is not maskable by shape and will print.

## The awk interval probe

Most credential patterns are length-anchored — `AKIA[0-9A-Z]{16}`,
`ghp_…{36}`, `github_pat_…{82}`, the `{20,}` blob rule. An awk without regex
interval support treats `{16}` as literal braces, matches **nothing**, and the
scan prints a confident clean result. This is not hypothetical: **Debian 12's
default `mawk 1.3.4 20200120` is such an awk** (Ubuntu 24.04's `mawk 1.3.4
20240123` is not — same nominal version, different snapshot). Rewriting those
patterns without intervals is not viable, so the script probes the capability —
both the literal and the runtime-compiled form it uses — and refuses to run.

## Context rendering is fed by redirect, not a pipe

The extractor stops at `NR > n + 2`. Fed by a pipe, that leaves the writer
mid-write on a large blob: SIGPIPE, exit 141, and `pipefail` turns a **completed**
render into a scan failure. Clean at 3 lines, exit 2 at 20 001 lines
(`PIPESTATUS = 141 0`) — and it fired even for an allowlisted path. Process
substitution keeps the early exit (context renders once per finding, so a full
scan each time is O(findings × lines)) and structurally excludes the writer. A
here-string also works but can spill to a temp file on bash < 5.1, and this
script must run where `TMPDIR` is unwritable.

## One timeout code, and no silent degradation

Expiry sends `TERM`, and a gate that ignores it survives. The coreutils manual
demonstrates this exactly: `timeout -s INT 5s env --ignore-signal=INT sleep 20`
→ *"'sleep' terminates regularly after the full 20 seconds, still 'timeout'
returns with exit status 124"*. So `TERM` alone cannot back the "process tree is
dead" promise; `--kill-after` is required, and a tool that lacks it is **skipped
in favour of one that can**, because reporting a timeout you cannot deliver tells
the caller the gate is dead while it may still hold locks and ports. If nothing
on the host qualifies, the enforcer exits 2.

Three implementations then disagree on the code: GNU returns 124, or 137 when
the KILL was needed; **BusyBox does not implement the 124 convention at all** and
reports the child's signal death (143 plain, 137 with `-k`; verified on BusyBox
v1.37.0). 137 and 143 also occur when something else kills the gate. So the tool
runs as a child (not `exec`) and a signal death **at or past the deadline** is
normalised to 124 — elapsed time is the implementation-independent evidence that
the deadline is what fired. Callers have one rule: **124 means timed out**.

## gitleaks: exit codes and versions

Verified against real binaries:

| gitleaks | `git` subcommand | `--exit-code 10` | default |
|----------|------------------|------------------|---------|
| v8.24.3  | present          | 10               | 1       |
| v8.18.4  | **absent**       | 1                | 1       |

The default findings code is 1, which is also what gitleaks returns on execution
errors — hence pinning to 10 and treating everything outside `{0,10}` as a
scanner failure. On v8.18.4 the documented invocation does not exist and exits 1,
so the script fails closed; its `SCANNER_ERROR` names the ≥ 8.19 requirement.

Note for fixture authors: gitleaks **allowlists `AKIAIOSFODNN7EXAMPLE`** (AWS's
documentation key) and reports "no leaks found" for it. Tests that need the real
scanner to fire must use a non-allowlisted value.

## Scope rules live in a script

The §5 rules are purely mechanical — count, threshold, strip, match — so leaving
them as prose forced the golden tests to re-derive them in Python, and a test
asserting "my Python agrees with my Python" proves nothing. `resolve-scope.sh` is
the single source and the fixtures drive it against real repositories. That also
allowed a rule prose could not express cleanly: a canonical scope is adopted only
when **no second canonical scope** appears in the staged set, so a commit
spanning `auth/` and `billing/` is left unscoped instead of labelled with
whichever is more frequent.

## Subject length is counted in characters (2026-12-04)

The §6 guard used `${#SUBJECT}`, which follows the shell's locale: under `LC_ALL=C` the
26-character subject `fix(账户): 修复余额并发更新导致的数据丢失问题` measured 64 and was refused,
while the same shell under a UTF-8 locale measured 26. The guard now deletes UTF-8
continuation bytes (`LC_ALL=C tr -d '\200-\277'`) and counts what is left — one byte per
character in every locale, POSIX tools only. Measured equal to Python's `len()` for CJK,
accented Latin and an emoji under both `C` and `en_US.UTF-8`. The unit is code points:
commitlint counts JavaScript string length, so an astral emoji is 1 here and 2 there.
`test_cjk_subject_is_counted_in_characters_in_any_locale` runs the real block under `LC_ALL=C`.

## allowed-tools is approval, not restriction (2026-12-04)

`Bash(git stash*)` pre-approved `git stash clear`/`drop`, and `make*`, `npm*`, `yarn*`,
`pnpm*`, `bun*`, `deno*`, `./gradlew*`, `npx nx*` pre-approved `make deploy`, `npm publish`,
`./gradlew publish`, `npx nx release` — matched the way the permission layer matches
(`fnmatch`). The contract test checked only that the needed commands were covered. Now each
tool is narrowed to the forms the references use (`npm run lint`, `deno task test`,
`./gradlew :app:test`, `make test`, …), `DOCUMENTED_GATE_COMMANDS` must stay covered, and
`NEVER_AUTO_APPROVED` must stay uncovered. What no prefix rule can do: exclude a later
argument. `git commit*` still approves `--amend`/`--no-verify`, and the `run-gate.sh` /
`stash-guard.sh` approvals cover whatever command they wrap — SKILL.md says so; enforcing it
would mean an allowlist inside the wrappers themselves.

The script approvals used to start with a wildcard (`Bash(bash *run-gate.sh*)`), because
the docs named the skill directory with a `<path-to-skill>` placeholder. Matched the same
way, that pattern approved ANY file of that name — the target repository's own
`bash scripts/run-gate.sh npm publish`, a `./secret-scan.sh` a pull request added, a
`stash-guard.sh` under `/tmp`. Since 2026-12-10 the docs and the patterns both use
`${CLAUDE_SKILL_DIR}`, which Claude Code substitutes in SKILL.md and in `allowed-tools`
alike, so only the bundled files match; `NEVER_AUTO_APPROVED` carries those three
commands. The wrapped-command limit above is unchanged.

Since 2026-12-29 a gate command without a variable argument is granted exactly as the
reference words it (`golangci-lint run`, `npm run lint`, `npx nx affected --target=test
--base=HEAD`). The patterns with a `*` had also approved `golangci-lint run --fix`,
`npm run lint:fix`, `go vet -fix ./...` (Go 1.26 rewrites the files), `mvn test -pl core
deploy` and `npx nx affected --target=deploy`. Where an argument varies the `*` stays, and
with it `mvn test -pl core deploy -am -q`, `./gradlew :app:publish :app:test`, `go test ./...
-update` and `npm test -- -u` stay approved; for these, as for wrapped commands, the Hard
Rule is all there is. Two details of the matching:

- §1, §2 and §7 run `git -c core.quotePath=false status|diff|show …`. No `git status*` rule
  matches that text, so each of the three forms has its own.
- The space in `git diff *` keeps longer words out: `git diff*` also covered `git difftool -x
  <program>`, which runs the program. The bare command stays covered (Claude Code 2.1.331).

Three documented forms have no grant of their own: `go build -o /dev/null …`, `go vet -tags=…`
and `bun run test`. They are approved inside `run-gate.sh`, through which §4 runs every gate
command; a grant for `go vet -tags=*` would also cover `go vet -tags=x -fix ./...`.
`ONLY_THROUGH_RUN_GATE` in the contract test lists them.

An exact grant is lost with any rewording, so the contract tests read the commands out of
SKILL.md and the references. And a command that is granted literally has to be right first:
`npm exec tsc --noEmit` hands `tsc` no option (npm 10.9.3, and likewise Yarn 1.22.22), and a real `tsc` then
wrote `a.js` next to `a.ts`; with `--` npm, Yarn 1, Yarn 4 and pnpm all pass it on. An
unquoted `--filter=...[HEAD]` never reaches turborepo in zsh, which stops at "no matches
found".

## What the plain gate commands do not show (2026-12-29)

Measured on Go 1.24.0, 1.26.1 and 1.27.4 unless noted:

- `go build ./...` writes an executable when it matches exactly one package and that is `main`;
  with `-o /dev/null` nothing is written, for one package or several. cmd/go treats the null
  device as "do not write" (`runBuild` in `work/build.go`); on Windows it accepts `NUL` — read in
  the source, not run.
- `go vet ./...` and `go test ./...` pass a `main` package without `func main` (Go 1.26.1); only
  the build links it.
- A file behind `//go:build integration` with a type error passes `go build`, `go vet` and
  `go test ./...`; `go vet -tags=integration` reports it (Go 1.26.1). `-tags=tools` fails on a
  correct `tools.go`: Go refuses to import a `main` package. `-tags=ignore` pulls in programs of
  the standard library that are marked the same way and fails there.
- Named on the command line, a deleted package fails `go build` and `go vet`; so does a package
  whose files are all behind a tag; one with only tests fails `go build` (Go 1.26.1).
- `bun test` does not read `package.json`: with a `"test"` script that runs another program, it ran
  `*.test.ts` itself, and exited 1 where there was none. `bun run test` ran the script and passed
  extra arguments on, with or without `--` (Bun 1.3.12).

## Before the first commit, leftovers stop the gate (2026-12-29)

`git stash` fails in a repository without a commit, so `stash-guard.sh` cannot set leftover changes
aside there. It refuses (exit 2) and names two ways out. Running the gate in a temporary copy of the
staged files, with the ignored files linked in, was written, tested and dropped. Two cases, both
measured before the first commit:

- **The gate tested the wrong code.** The stage held `add` returning `a - b`, the working tree the
  corrected `a + b`. With an editable install (a `.pth` in the ignored `.venv` that names the user's
  `src/`) pytest passed in the copy; so did the test script of an npm workspace (npm 10.9.3), whose
  `node_modules/@s/lib` links to `../../packages/lib`. After an empty first commit the same pytest call
  failed, as it should. Copying the ignored folders does not help the first case: a `.pth` holds an
  absolute path.
- **The gate changed the user's environment.** `uv run` in the copy installed the project again
  through the linked `.venv`, now with the path of the copy. The copy was deleted, and `import demo`
  in the user's `.venv` then failed with `ModuleNotFoundError` (uv 0.11.4). After an empty first commit
  the same call left the `.venv` as it was.

The empty commit needs `--only`. With files staged, `git commit --allow-empty` commits them, before
any secret scan or gate; `git commit --allow-empty --only` makes an empty commit and leaves the stage
alone (git 2.51.0 and Apple's 2.50.1; documented under `--only`). It puts a commit into the user's
history, so it needs their consent.

## Verified environments

`scripts/run_cross_env_probe.sh` needs only bash, git and awk (no python), and
`scripts/run_portability_matrix.sh` with `MATRIX_DOCKER=1` reproduces the
container rows. Results as of 2026-09-07:

| Environment | awk | intervals | force-kill | Full suite |
|-------------|-----|-----------|------------|------------|
| macOS 15.6 / bash 5.3 | BSD awk 20200816 | yes | perl watcher | pass |
| Debian 12 / git 2.39.5 | mawk 1.3.4 20200120 | **no** | GNU timeout `-k` | pass, 36 skipped (script refuses — correct) |
| Debian 12 + gawk | GNU Awk 5.2.1 | yes | GNU timeout `-k` | pass |
| Ubuntu 24.04 / git 2.43.0 | mawk 1.3.4 20240123 | yes | GNU timeout `-k` | pass |
| Alpine 3.24 / git 2.54.0 | BusyBox awk | yes | BusyBox timeout `-k`, **no perl** | pass |

Alpine has no perl, so it is the row that exercises "nothing else qualifies →
refuse" for real rather than through a shim. Real gitleaks v8.24.3 was exercised
on Linux; v8.18.4 confirmed the fail-closed path.

**Still unverified:** Windows/WSL, `original-awk`, gitleaks on macOS, and any
agent-in-the-loop decision testing beyond `scripts/eval/` (see its README).
