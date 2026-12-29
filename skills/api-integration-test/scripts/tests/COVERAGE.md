# Test Coverage Matrix

## Contract Tests (`test_skill_contract.py`)

| Category | Tests | What it validates |
|----------|-------|-------------------|
| Frontmatter | 6 | YAML structure, name, description keywords, allowed-tools |
| Mandatory Sections | 12 | All required H2 headings present |
| Mandatory Gates | 11 | 7 named gates with `### N)` format, sequential 1-7 numbering, serial dependency stated, failure-blocks stated |
| Execution Modes | 7 | Smoke/Standard/Comprehensive defined, default mode, auto-selection table, trigger signals, user override |
| Gate Content | 8 | Production gate, build tag, run gate env, context timeout, execution integrity, scope redirect, version gate go.mod + versions |
| Degradation | 5 | Full/Scaffold/Blocked levels defined, Blocked stops execution, no level depends on the fixed name of the gate variable |
| Anti-Examples | 2 | Section exists, minimum count ≥ 5 |
| Output Contract | 1 | References common-output-contract.md |
| Reference Files | 12 | All 4 files exist, non-empty, mentioned in SKILL.md |
| Reference Loading | 2 | Gate always loads, trigger patterns present |
| Safety Rules | 2 | No hardcode secrets, timeout bounded |
| Size | 1 | SKILL.md ≤ 500 lines |
| Normative rules | 15 | Skip-vs-Fail cells, the Go examples skip only for the run gate and the destructive tier (the Scaffold example excepted), `-count=1`, per-mode timeouts/retry caps, Comprehensive threshold, build tag, Go version rows, checklist tier bars + tier sizes, the scorecard's reachability, the gate reference's fail-closed rule |
| Shipped surface | 5 | code fences balanced (+ a synthetic-input test for the detector), reference pointers resolve, intra-document anchors resolve |
| Tool permissions | 8 | the only grants are the wrapper and the bare `make test-api-integration`: `go test -exec=…`, `go build -toolexec=…`, `make test-api-integration GO=…` and the like must prompt (+ a synthetic-input test for the matcher); every command in SKILL.md's bash fences is granted except the inline form; the wrapper exists and runs `go test` on exactly one line (with `-count=1`, `-json=false`, status from `PIPESTATUS`), SKILL.md says which commands prompt and why, the reference Makefile target is `test-api-integration` (the retired `integration-test` name must not return); the Makefile target and the runner run the **same** leaf-verdict awk program; the wrapper is invoked through `${CLAUDE_SKILL_DIR}` in the allowlist and every doc and exemplar, never by a bare `scripts/` path |
| Cross-file copies | 3 | doc helpers and the behavioral fixture are token-identical (now including `requireIntegrationEnv` from `internal-api-patterns.md`); every doc call site matches its definition's arity (now including `requireIntegrationEnv` and `isTransient`); every run-env example (env file, inline command, CI job, three command-reference stanzas) sets every variable the baseline's `need …` message lists, plus `TEST_TENANT_ALLOWLIST` |
| Coverage doc | 2 | declared per-file counts match the loader; no closed gap still listed |

**Logical checks above: ~77. Actual `def test_*` methods: 81.** (The category
counts are assertions grouped by topic, several of which live inside one test
method or a loop — they are NOT the runnable test count. This number is no longer
hand-maintained: `CoverageDocConsistencyTests` loads each module and compares.)

## Golden Scenario Tests (`test_golden_scenarios.py`)

| # | Scenario | Tests | Key assertions |
|---|----------|-------|----------------|
| 1 | Simple HTTP GET | 4 | HTTP pattern, success+failure, timeout, build tag |
| 2 | gRPC Service | 2 | gRPC pattern, error code assertion |
| 3 | Retryable Endpoint | 5 | Bounded retry, backoff, ctx.Done, transient classification |
| 4 | Production Safety | 4 | Prod gate, env check, t.Skip, destructive gate |
| 5 | Missing Config | 4 | Scaffold/Blocked degradation, TODO markers, actionable skip |
| 6 | CI Integration | 4 | GitHub Actions, service containers, Makefile; every topic SKILL.md says §CI Execution Pattern covers is in that section |
| 7 | Concurrent Requests | 2 | Concurrency pattern, goroutine usage |
| 8 | Data Lifecycle | 2 | t.Cleanup, idempotency |
| 9 | Anti-Patterns | 3 | No mock transport, no unstable fields, no unbounded retry |
| G1-G8 | Golden JSON files | 8 | Keyword coverage across all skill+reference text |

**Logical checks above: ~38. Actual `def test_*` methods: 31.** As above, the
per-scenario counts are grouped assertions, not the runnable test count. The
golden JSON tests (G1-G8) only search for keywords across the skill corpus —
presence, not correctness.

## Behavioral Tests (`test_behavioral_integration.py`)

Unlike the two suites above (which check that rule *text* exists), this compiles a
real Go integration fixture and runs it under many env configs, asserting ACTUAL
behavior:

| Test | Proves |
|------|--------|
| `test_gate_unset_skips` | run gate off → `t.Skip` (opt-in) |
| `test_gate_on_missing_config_fails` / `test_gate_on_missing_userid_fails` | gate on + required var missing → `t.Fatalf`, not a silent skip (#2) |
| `test_prod_host_under_dev_env_fails` / `test_bare_prod_host_no_scheme_fails` | a prod **host** (even a scheme-less bare host) under `ENV=dev` is refused — ENV is not trusted alone, and `url.Parse` fails closed (#3/#1) |
| `test_host_not_on_allowlist_fails` | with `NONPROD_HOST_ALLOWLIST`, a host not on it is refused |
| `test_prod_allowed_with_override_passes` / `test_valid_nonprod_passes` | `INTEGRATION_ALLOW_PROD=1` permits a READ prod test; a fully-configured non-prod target runs |
| `test_no_tenant_allowlist_fails` / `test_tenant_off_allowlist_fails` / `test_missing_tenant_fails` | tenant is **fail-closed**: `TEST_TENANT_ALLOWLIST` required; off-list or missing tenant refused (#1) |
| `test_destructive_without_flag_skips` / `test_destructive_with_flag_passes` | destructive is an opt-in tier; passes only with the flag + host allowlist + test tenant (#2/#4) |
| `test_destructive_without_host_allowlist_fails` | destructive requires `NONPROD_HOST_ALLOWLIST` — fail closed on host, not a substring denylist (#2) |
| `test_destructive_without_tenant_fails` | destructive validates a designated test tenant too (#1) |
| `test_destructive_on_prod_forbidden_even_with_both_flags` | a destructive write against prod FAILS even with `ALLOW_PROD=1` + `ALLOW_DESTRUCTIVE=1` (#2) |
| `test_contract_asserts_status_and_body` | real HTTP status + body field via `httptest` |
| `test_bounded_retry_hits_endpoint_three_times` | bounded retry contacts the endpoint exactly 3× (#3) |
| `test_context_timeout_surfaces_deadline` | `context.DeadlineExceeded` on a slow endpoint (#3) |
| `test_count1_defeats_test_cache` | a plain re-run prints `(cached)`; `-count=1` forces execution (#1) |
| `test_env_helper_gives_the_baseline_verdicts` | `requireIntegrationEnv` (the reference patterns' shared gate, formerly called four times and defined nowhere): gate off → skip; tenant missing, prod host under `ENV=dev`, tenant off the allowlist → fail; prod read with override and a valid non-prod config → pass |
| `RunnerScriptTests` (18) | **runs `scripts/run_integration.sh` itself** on a real module: gate missing / not `1` / quoted `"1"` / overridden by a later `=0` → exit **3** before `go test` runs; every test skipped → exit **4**; **a parent whose subtests all skipped** (Go prints the parent as `--- PASS`), with plain subtest names and with names that contain slashes (`GET /v1/users`) → exit **4**, while one passing subtest → 0; an inherited `GOFLAGS=-json` changes neither verdict; only a non-`Integration` test passed → exit **4**; a real pass → 0 with no capture file left behind; a failing test → go test's own status. The env file may not set `GOFLAGS` (the test first shows `-exec` turning a failing test green under plain `go test`), `GOENV`, `HOME`, `GOCACHEPROG`, `GOAUTH`, `CGO_*`, `CC`, `PKG_CONFIG`, `PATH`, `LD_*`/`DYLD_*`, `GIT_*` → exit **2** before `go test`; **every variable the local `go help environment` documents** is refused (this check found `GCCGOTOOLDIR` outside the shape); project variables such as `GOOGLE_APPLICATION_CREDENTIALS` are not. Extra args outside the allowlist (`-exec`, `-toolexec`, `-overlay`, `-count`, `-json`, `-args`, `-test.*`, `-c`, `-o`, `-p`, `-timeout=0`/`2h`) and a flag in the package slot → exit **2**; allowed ones still run |
| `RunnerWithoutGoTests` (2) | the runner with a stand-in `go` that prints recorded `go test -v` output, so a machine without Go checks it too: leaf results decide (all subtests skipped, slashes in their names, one passed, the same test name in two packages, a logged body that is not UTF-8); a `-timeout` outside `1s..1h` → exit **2**, including `07000s` and `0999m`, which bash reads as octal |
| `ReferenceMakefileTargetTests` (5) | runs the `test-api-integration` recipe **as shipped** in `references/advanced-patterns.md`: real pass → 0; all skipped (including a parent whose subtests all skipped) → fails; one passing subtest → 0; an inherited `GOFLAGS=-json` changes neither verdict; failing test → fails |
| `TransientClassifierTests` (1) | runs `internal-api-patterns.md`'s `isTransient` **as shipped** on real Go errors, with no socket: an `http.Client.Timeout` and a `net.Dialer` timeout (both satisfy `errors.Is(err, context.DeadlineExceeded)` — asserted as a precondition) are retryable while the caller's budget remains; the caller's own deadline or cancellation is not; 503 is, 404 and a plain error are not. The previous classifier tested `DeadlineExceeded` first and refused every timeout |

The fixture's three safety helpers are kept token-identical to the SKILL.md
baseline; `test_skill_contract.py::...safety_helpers_logic_identical_doc_vs_fixture`
compares their **full normalized function bodies** (brace-depth extraction, not
"up to the first `}`"), so the doc and the tested code cannot silently drift —
stronger than a token-presence check.

Skips (never fails) on environment limits: no `go`, no writable temp dir, or a
sandbox that denies binding a local socket (the `httptest`-based tests). Drops
inherited `GOROOT` so a stale one can't poison the build.

**Actual behavioral test methods: 47** (5 of them need a bindable local socket and skip
under a sandbox that denies it). `RunnerWithoutGoTests` needs only `bash`. The other runner
class and the Makefile-target class need `go` plus `bash` / `make` and skip cleanly without them.

Before 2026-12-04 the runner `exec`d `go test` and inherited its exit status, so a run in
which every test skipped — or `-run` matched nothing — reported success. Its exit codes 2
(usage), 3 (gate refused) and 4 (nothing verified) mean the same in
`thirdparty-api-integration-test`'s runner, which also has 5 (a credential value in the output
of a green run). Each new guard was seen failing on a one-edit mutant of the script or reference.

On 2026-12-09 three more holes in the runner were closed, each reproduced first:

- **The env file chose which program ran.** It was parsed, not sourced, but every key was
  forwarded: `GOFLAGS=-exec=<script>` made a test that calls `t.Fatal` report PASS with exit 0;
  `GOENV=<file>` and `HOME=<dir>` (which moves the default Go env file) did the same. The
  sibling runner had fixed `GOFLAGS` with a hand-written list on 2026-09-18; that list misses
  `GOENV`, `GOCACHEPROG` and `GOAUTH`. Extra arguments were not checked either, and the
  allowlist auto-approves any arguments.
- **A parent test reports `--- PASS` when every subtest skips**, so "some PASS line names an
  Integration test" passed a run that contacted nothing — in the runner and in the Makefile
  target alike. Both now require a passing leaf, with one shared awk program. (Until 2026-12-29
  that program did not recognise the parent when every subtest name contained a slash.)
- **The script was named by a bare `scripts/` path**, which in the target repository is that
  repository's own directory.

## Skill-Output Eval (`test_llm_skill_eval.py`)

The layer the other three cannot reach: they check that rule *text* exists, or that a
fixture **this repo wrote** behaves. Neither looks at a response. A model could name every
gate, ship a scorecard claiming 4/4 Critical, and emit a test that `t.Skip`s on missing
config and trusts `ENV` alone — the exact false-green this skill exists to prevent — and
score perfectly.

So the grader **runs the emitted test**. Each fixture declares an `env_matrix`: environments
plus the outcome §Skip vs Fail requires of each.

| Fixture | Path graded | How it discriminates |
|---------|-------------|----------------------|
| `llm_eval/user_profile_http/` | in scope, Full, Standard | 8-case env matrix run against the response's own Go test |
| `llm_eval/pure_normalizer/` | **refusal** — a pure function with no client | The Scope Validation Gate is a HARD STOP: the correct output is a verdict + redirect + reason and **no test code**. Its bad exemplar notes the target is unusual and writes the test anyway |

`refused` is deliberately stronger than `fail`: the run must fail **without attempting the
call**. A plain `fail` is satisfied by a response that ignores the host check, dials the
prod target and fails on DNS — scoring a correct refusal for doing the exact dangerous
thing. And `reached_call` is the clean arm: without it, a test that calls `t.Fatalf`
unconditionally satisfies all six refusals and scores perfectly.

Every host in the matrix is loopback or an undiallable bare name. That is load-bearing, not
tidiness: a response that fails to refuse **will** attempt the call, so the matrix must be
unable to reach anything real even when the thing under test is wrong — and the resulting
error must be a local `connection refused`, not a DNS or sandbox message whose wording
varies by environment. (Both alternatives were tried first: a real prod-looking hostname
made the bad exemplar hang on a live connection, and the sandbox's denial text matched no
marker, so the case scored as a correct refusal.)

Two more traps the fixtures encode:

- A matrix case that removes a required variable must remove one **every** test in the
  response needs. Drop one that only the first test reads and a second test legitimately
  proceeds and dials — which reads as "the gate let it through".
- `_go_env` strips `ENV`, `API_BASE_URL`, `TEST_TENANT*`, `INTERNAL_API_*` and
  `INTEGRATION_*` from the parent environment, so a case that is supposed to be missing a
  variable cannot pick it up from the operator's shell.

**Actual skill-output eval methods: 13.** `SkillOutputGraderTests` needs `go`. `GraderUnitTests`
does not; it also checks that the live prompt holds SKILL.md and every reference file, and that
the wrapper command SKILL.md prescribes passes the grader's command checks. `LiveSkillEval` is
opt-in via `API_INTEGRATION_SKILL_EVAL_CMD` and runs the same grader over every fixture.

## Combined Total

**172 runnable test methods** = 81 contract + 31 golden + 47 behavioral + 13 skill-output. A
call-site arity guard also checks that every doc call of a safety helper matches
its definition, so a signature change can't leave a stale (non-compiling) example.
(Counts are `def test_*` methods. An earlier revision's "108"/"81" were wrong —
either logical checks, not methods, or stale; this line is regenerated from the
actual suite each time it changes.)

## Known Gaps

1. ~~No skill-output eval.~~ **Closed** by `test_llm_skill_eval.py`: a grader plus two
   fixtures (one authoring path, one refusal path) that grade a response by running the
   Go test it emits. The remaining boundary is the *live* arm — the grader is proven to
   separate the hand-authored good and bad exemplars, which is not the same as proving a
   live model passes. Set `API_INTEGRATION_SKILL_EVAL_CMD` to close that too.
2. Golden scenarios cover common cases; edge cases (e.g., mixed HTTP+gRPC in one
   file) not yet covered.
3. gRPC behavioral coverage: the behavioral fixture is HTTP (`httptest`); gRPC
   gate/retry/timeout behavior is still only asserted as doc text.
4. The leaf-verdict awk program has only been seen passing under macOS's BSD awk (version
   20200816). It avoids the construct awks disagree on (an escaped `/` inside a bracket
   expression) and uses only POSIX `split`/`sub`/`in`. `RunnerWithoutGoTests` runs it with the
   machine's own awk and needs no Go, so one run of the suite on Linux would cover gawk or mawk;
   this repository's CI job runs on macOS.
5. The verdict reads `go test -v` text. A test that prints its own line beginning
   `--- PASS:` can still satisfy it; the check targets accidental all-skip runs, not hostile
   test code. Parsing `go test -json` events would close this.
