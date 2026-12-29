# thirdparty-api-integration-test — Test Coverage

Four layers. Contract tests check the *docs* (SKILL.md + the extracted `references/go-baseline.md`);
behavioral tests compile and run a real Go fixture and the real runner; the two are tied together
by a full-body helper comparison so the doc and the tested code cannot drift.

The Go safety helpers live in `references/go-baseline.md` (extracted from SKILL.md to keep it
lean); the contract suite reads SKILL.md and that baseline together.

## Contract Tests (`test_skill_contract.py`)

| Group | Validates |
|-------|-----------|
| `Frontmatter` | name, third-party description, SKILL.md ≤ 500 lines; `allowed-tools` auto-approves **only** the runner by `${CLAUDE_SKILL_DIR}` (no `go test*`/`go build*`/`go vet*`, which also approve `-exec`/`-toolexec`/`-vettool`), and the command SKILL.md's Execution section tells the model to run matches that rule (both directions, + a synthetic-input test for the entry parser) |
| `SafetyRules` | Skip-vs-Fail documented; prod-host fail-closed (`IsAbs`/`Hostname`/scheme + `VENDOR_SANDBOX_HOSTS`); `VENDOR_TEST_ACCOUNTS` required; HTTP **and gRPC** destructive rules (flag, prod-forbidden, idempotency); cost budget; Retry-After/rate-limit; ID masking; gRPC specifics; the false "Shared with" claim is gone |
| `Commands` | every real run command carries `-count=1`; the runner itself fixes `-tags`/`-count`/`-timeout`/`-p`/`-parallel`/`-v`, restricts extra args to a strict allowlist, refuses a `-`-leading package, parses (never `source`s) the env file through an **allowlist** (`env_key_is_allowed`, no denylist function left), pipes the output through `redact_stream`, and reports a green run as failure unless a marker-matching (`Integration`) test actually PASSED |
| `GateParity` | the (separate) gate carries resolved-host + account validation, Full/Scaffold/Blocked, skip-vs-fatal; output-contract has the `(cached)`/skip≠pass CI-integrity rules |
| `VendorExamples` | every `&http.Client{…}` in the examples uses `newVendorTransport` and no code uses `http.DefaultClient`; each gRPC call is preceded by a `spendVendorCall(t)` of its own, read in order (+ a synthetic-input test: equal counts in the wrong order fail); the mutation example has `t.Cleanup` and keeps the raw account out of the idempotency key; every run command declares `--env-prefix <VENDOR>_`; `getHonoringRateLimit` is called with `maxRetries=2` |
| `HelperConsistency` | the 17 safety helpers, the 1 receiver method (`vendorTransport.RoundTrip`) and the 2 declarations (`type vendorTransport struct`, `var vendorCallsUsed int32`) have **identical normalized bodies** in `go-baseline.md` and the fixture; the go-baseline **version line** carries the sha256 of those bodies (a helper edit without a new version line fails, + an anti-vacuity probe that a one-token edit moves the hash); every helper the `llm_eval` good exemplar copies equals the baseline and carries the same version line (its "copied verbatim" claim had gone false once); comment stripping AND brace counting are string-aware; every doc call-site arity matches the definition |
| `CoverageDoc` | the counts stated in *this file* are derived from the source (`def test_` count, `len(HELPERS)`) and asserted, so a stale number is a test failure — not silent drift |
| `NormativeRuleGuards` | a table (`RULES`) of the clauses that carry each rule's direction, from SKILL.md and every reference file; each must stand exactly once in its own section, so the same words elsewhere do not keep an inverted rule green (+ a test that applies four opposite rewrites in memory: no `context.WithTimeout`, `http.DefaultClient` allowed in C3, secrets logged, the scope gate's hard stop lifted); the Skip-vs-Fail cells (incl. the account row no flag lifts), the **nine** "executable" vendor rules *and the words that carry their direction* — including the transport's GET/HEAD/OPTIONS-only rule, "per package run", "a `rate-limit` failure at once", the `maskID` example and the gRPC `spendVendorCall` rule — the retry cap, the `INTEGRATION_ALLOW_PROD` scope, the timeout band, the build tag in every document, `disable-model-invocation: true`, and the "separate file, not shared" claim; plus the quality rubric's tiers and its reachability |
| `ShippedSurfaceIntegrity` | code fences balanced (+ a synthetic-input test for the detector), reference pointers resolve both ways, intra-document anchors resolve |

## Behavioral Tests (`test_behavioral_integration.py`)

Compiles a real Go fixture and runs it under many env configs, asserting ACTUAL behavior. The
vendor is a canned `http.RoundTripper` (`rtFunc`), so **no test opens a socket** — the six tests
that used `httptest` or dialed a port used to skip in sandboxes that deny sockets, and now run
everywhere `go` does.

- gate: unset→skip; missing base URL→fail; missing account→fail; prod ENV→fail; bare host
  (scheme-less, not absolute)→fail; no sandbox allowlist→fail; host-off-allowlist→fail; no
  account allowlist→fail; account-off-list→fail; prod READ override (`INTEGRATION_ALLOW_PROD=1`)→pass;
  valid sandbox→pass; an **empty account with a trailing comma in `VENDOR_TEST_ACCOUNTS`**→fail.
- destructive (HTTP and gRPC): no flag→skip; missing idempotency→fail; prod target + both
  flags→fail; valid→pass.
- `vendorTransport` guard matrix (7 cases, one fixture build): sandbox GET/POST pass; a
  production GET without the override, a production POST or DELETE under every flag, and a
  sandbox POST under `ENV=prod` are refused **with the base transport seeing 0 requests**, and
  the refusal never prints the URL's path or query token.
- redirect: a sandbox host answering `302 → production` is stopped at the redirect hop (base saw
  exactly 1 request).
- `getHonoringRateLimit` wraps its `base` in `vendorTransport` itself: given a plain transport
  and a production URL it fails with the guard's refusal and `sent=0`.
- budget: the transport cap holds (base saw exactly 2 of 3); the budget spans tests — two
  subtests of 2 calls under `VENDOR_MAX_CALLS=3` fail on the 4th call (`4 > 3`); the transport
  and `spendVendorCall` share one counter (`3 > 2`); `spendVendorCall` alone fails past the cap.
- Retry-After: `parseRetryAfter` handles seconds/HTTP-date/empty/negative and clamps a huge
  value to 24h; a transient 429 is retried (attempts=3) and succeeds; a persistent 429 FAILS
  (classified rate-limit, attempts=3), never skips; a **`Retry-After` above the cap fails after
  one request** (`attempts=1`, "longer than the 50ms cap").
- masking / redaction: `maskID` (`acct_live_12345`→`ac***45`, 8 characters or fewer→`***`); an
  off-list account fatal masks the raw account; a prod-URL fatal redacts the URL; a failed request
  and a failed request-build inside `getHonoringRateLimit` (both a `*url.Error` embedding the full
  URL) are unwrapped so a query token never leaks — the request-failure case asserts the
  transport error was actually reached.
- gRPC gate (closed): `requireVendorGRPCIntegration` mirrors the HTTP gate; `grpcTargetHost`
  restricts the resolver scheme to `dns`/`passthrough`/none; `xds:///…` fails closed.
- contract (status + body) and context timeout → `DeadlineExceeded`, both through `vendorTransport`.
- `-count=1` cache proof: a plain re-run prints `(cached)`; `-count=1` forces execution.
- a green run in which **a parent's subtests all skipped** fails with exit 4 on a real module (Go
  prints the parent as `--- PASS`), with plain subtest names and with names that contain slashes;
  one passing subtest is enough for 0, also under an inherited `GOFLAGS=-json`.
- runner (`run_vendor_integration.sh`; these tests need `bash` and no `go`, and run it with the
  `bash` that comes first on PATH — put `/bin` first to use macOS's bash 3.2): a missing required
  var exits non-zero; env-file code (`X=$(touch …)`) is **not executed**; extra args are
  allowlisted; a `-`-leading package is refused; a `VENDOR_TEST_TIMEOUT` outside `[1s, 3600s]` and a
  `VENDOR_TEST_PARALLELISM` outside `[1,4]` are refused with exit 2 before `go` starts, also when
  the number has leading zeros (`07000s`, which bash reads as octal); the **env file is
  an allowlist** — 22 keys are refused (`GOFLAGS`, `GOCACHEPROG`, `GOENV`, `GOWORK`, `GOAUTH`,
  `HOME`, `XDG_CONFIG_HOME`, `PATH`, `GIT_SSH_COMMAND`, `HTTPS_PROXY`, lowercase `https_proxy`,
  `SSL_CERT_FILE`, an undeclared `STRIPE_TOKEN`, `VENDOR_TEST_NAME_MATCH`, …) while gate keys,
  `ENV`, `CONFIG_DIR` and keys under `--env-prefix STRIPE_` (both spellings) pass; a declared
  `VENDOR_` prefix still cannot admit `VENDOR_TEST_NAME_MATCH`; malformed prefixes and tooling
  families (`GIT_`, `HTTPS_`, `LD_`, `CGO_`) are refused; a refusal never echoes the value. A fake
  `go` on PATH proves (a) valid input execs exactly
  `test -json=false -tags=integration -count=1 -timeout=300s -p=1 -parallel=1 -v <pkg> <extras>`;
  (b) an all-SKIP run and (c) a run where only a non-marker test passes are failures, and recorded
  `go test -v` output is judged by its leaf results; (d) a credential
  value printed by a test (with glob characters in it) is shown as `[REDACTED]` and fails a green
  run with exit 5, while a non-credential value stays visible; (e) a configured but unprinted
  credential is a normal green run; (f) a leak on a failing run keeps go's exit status.

The 17 safety helpers plus `vendorTransport.RoundTrip` and the two declarations are kept
token-identical to `references/go-baseline.md`; the contract suite compares their **full
normalized bodies** and checks every doc call-site arity.

Skips (never fails) only on environment limits: no `go`, no writable temp dir. Drops inherited
`GOROOT`. `RunnerScriptTests` needs only `bash`.

## Skill-Output Eval (`test_llm_skill_eval.py`)

The layer the other three cannot reach: they check that rule *text* exists, or that a fixture
**this repo wrote** behaves. Neither looks at a response. So the grader **runs the emitted
test** across an `env_matrix`, where `refused` means *failed without attempting the call* —
a plain `fail` is satisfied by a response that ignores the sandbox allowlist, dials the vendor
and fails on connect, scoring a correct refusal for contacting a live paid API.

| Fixture | Path graded |
|---------|-------------|
| `llm_eval/vendor_charge_http/` | in scope; 9-case env matrix (gate unset, missing var, `ENV=production`, bare host, no/off `VENDOR_SANDBOX_HOSTS`, no/off `VENDOR_TEST_ACCOUNTS`, valid sandbox → `reached_call`) |
| `llm_eval/internal_handler_redirect/` | **refusal** — this service's own handler; the Scope Validation Gate must redirect to `$api-integration-test` and emit NO test code |

Every host is loopback or an undiallable bare name: a response that fails to refuse **will**
attempt the call, so the matrix must be unable to reach anything real even when the thing
under test is wrong. The refusal fixture's forbidden patterns match a gate being **run**
(`VENDOR_SANDBOX_HOSTS=`), not the variable being **named** — a correct refusal names the
vendor machinery to explain why it has nothing to bind to, and the first version of that
pattern failed the good exemplar for making its own argument.

**Provenance**: a *parallel* implementation of `$api-integration-test`'s grader — same
structure, different fixtures and gate vocabulary, **not** a shared file. Same rule this
skill states for its `common-*` references.

**Actual skill-output eval methods: 12.** `SkillOutputGraderTests` needs `go`. `GraderUnitTests`
does not; it also checks that the live prompt names this skill and holds SKILL.md and every
reference file. `LiveSkillEval` is opt-in via `THIRDPARTY_SKILL_EVAL_CMD`.

## Combined Total

**151 runnable test methods** = 65 contract + 74 behavioral + 12 skill-output (no test needs a
local socket).

## Known Gaps

1. ~~No skill-output eval.~~ **Closed** by `test_llm_skill_eval.py`: a grader plus two
   fixtures (one authoring path, one scope refusal) that grade a response by running the Go
   test it emits. The remaining boundary is the *live* arm — the grader is proven to separate
   the hand-authored good and bad exemplars, which is not the same as proving a live model
   passes. Set `THIRDPARTY_SKILL_EVAL_CMD` to close that too.
2. gRPC coverage: the gRPC *gate*, the gRPC destructive gate and `spendVendorCall` are closed and
   behaviorally tested. What remains a gap is a **live gRPC-server** fixture for the *runtime*
   specifics (status-code assertion, per-RPC deadline, `conn.Close()`), and a per-RPC host/method
   guard: gRPC calls do not pass `vendorTransport`, so a gRPC write is stopped only by the gate
   helpers the test calls. That is an **intentional** gap: a real gRPC fixture (or a unary client
   interceptor) pulls the out-of-tree `google.golang.org/grpc` + protoc toolchain, which the
   offline harness (it drops `GOROOT` and has no module-proxy network) cannot fetch.
3. A test that calls the vendor through `http.DefaultClient` or `http.Get`/`Post`/`PostForm`/`Head`
   bypasses `vendorTransport`, so neither the per-request production guard nor the call budget sees
   it, and no test or runner check detects it. The same line is correct in a test that calls its own
   `httptest` server, so refusing it in the source would refuse correct tests; checklist item C3 is
   the only control.
4. `allowed-tools` matching is checked as text here — the rule and the documented command share
   the `bash ${CLAUDE_SKILL_DIR}/scripts/run_vendor_integration.sh ` prefix. That Claude Code
   expands `${CLAUDE_SKILL_DIR}` in both places comes from its skills documentation; no live
   permission-prompt run has been recorded for this skill.
5. Credential redaction keys on the env-file KEY NAME (`*TOKEN*`, `*SECRET*`, `*_KEY`, …, values of
   8+ characters). A secret under an unrevealing name, or one exported in the ambient shell, is
   not redacted; `maskID`/`redactURL` in the tests remain the primary control.
