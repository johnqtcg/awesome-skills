---
name: thirdparty-api-integration-test
description: Create and run gated Go integration tests for third-party APIs with real external calls, strict configuration gates, bounded timeouts, and safe runtime controls. Use for vendor/client contract verification and failure triage.
disable-model-invocation: true
allowed-tools: Read, Write, Grep, Glob, Bash(bash ${CLAUDE_SKILL_DIR}/scripts/run_vendor_integration.sh *)
---

# Third Party API Integration Test

Write Go integration tests for real third-party API calls using explicit run gates, predictable safeguards, and strong contract assertions.

## Scope

- Validate external API integration end-to-end with real config and real client.
- Keep tests opt-in by default so normal CI/unit workflows are not blocked.
- Follow the host repository's existing style — its assertion library (`testify/require`,
  `testify/assert`, or stdlib `t.Fatalf`), its config loader, and its test-package convention.
  The examples below use `testify/require` and `config.MustLoad()` as one common shape; mirror
  what the repo already does rather than importing a new dependency. Clear skip conditions and a
  bounded timeout are required regardless.
- Apply to any third-party API integration.
- Treat the `<VENDOR>` examples in `references/vendor-examples.md` as templates, not scope limits.
- The NON-NEGOTIABLE parts are the safety gates (run gate, prod/host/account fail-closed checks,
  destructive gating, bounded budget, ID/URL redaction) — not the choice of assertion or config library.

## Scope Validation Gate

Confirm the task targets a third-party vendor API:
- Third-party HTTP or gRPC API client → proceed
- Internal service/handler (own HTTP server) → redirect to `$api-integration-test`, **STOP**
- Pure unit test → redirect to `$unit-test`, **STOP**
- Full end-to-end browser journey → out of scope, inform user, **STOP**

**Hard stop**: If the target is not a third-party vendor API, the entire remaining workflow is skipped. Output only: (1) scope verdict, (2) recommended skill or approach, (3) reason. Do NOT generate test code, do NOT proceed to subsequent gates.

## Required Pattern

1. Keep file name as `<client>_integration_test.go`, in the package the repo uses for tests
   (same package, or its `_test` external package — match the surrounding convention). **Name each
   integration test function with an `Integration` marker** (e.g. `TestStripe_CreateCharge_Integration`):
   the runner refuses to report success unless at least one `…Integration` test actually PASSED,
   which keeps a plain unit test from masquerading as a passed integration run (override the marker
   via `VENDOR_TEST_NAME_MATCH` in the shell or CI job — the env file may not set it).
2. Add **both** build constraints at file top (for backward compatibility):
   - `//go:build integration`  (Go 1.17+)
   - `// +build integration`   (Go <1.17 compat)
3. Add the run gate `THIRDPARTY_INTEGRATION=1`, otherwise `t.Skip(...)`. The helpers and the runner
   check this name; a vendor-specific variable can only be required in addition, never instead.
4. Validate required runtime env vars up front (`ENV`, `CONFIG_DIR`, the API base URL, the vendor test account, target IDs). When the run gate is set but a required var is missing/empty, `t.Fatalf` — do NOT `t.Skip` (see §Skip vs Fail (CI Integrity)).
5. Block production/live vendor targets by ENV **and** by resolved host and account (never ENV alone):
   - refuse if `ENV` is `prod`/`production`, OR the base-URL host is not on the explicit sandbox allowlist (`VENDOR_SANDBOX_HOSTS`) — unless `INTEGRATION_ALLOW_PROD=1`, which admits READ-only calls;
   - refuse if the vendor account is not a designated test account (`VENDOR_TEST_ACCOUNTS`) — under every flag: `INTEGRATION_ALLOW_PROD=1` does not lift the account check;
   - when the gate is set, both refusals are `t.Fatalf`, not `t.Skip`. Use `requireVendorIntegration` (§Go Implementation Baseline).
6. Parse and validate env var payloads:
   - Always `strings.TrimSpace` before comparison or use
   - Use `strconv.ParseInt` for numeric IDs
   - Split comma-separated lists and validate each element
   - Log only **non-sensitive** parsed values at `t.Logf`; **mask identifiers** with `maskID` and **never log secrets/tokens** (raw account/customer/tenant/target IDs are sensitive)
7. Load runtime config via the project's existing config loader (e.g. `config.MustLoad()` — use
   whatever the repo already uses; do not introduce a new config mechanism for the test).
8. Build real third-party client with production code path, its `http.Client` transport set to
   `newVendorTransport(t, base)` — the transport that refuses non-sandbox hosts and production
   writes per request and charges the call budget. Never call the vendor through
   `http.DefaultClient` or `http.Get`/`Post`/`PostForm`/`Head`: they skip both checks, and the runner
   cannot tell such a call from one to a local test server. Only checklist item C3 catches it.
9. Use `context.WithTimeout(...)` to prevent hanging requests.
10. Use bounded retry policy only when justified:
   - default: no retry
   - if enabled: **max 2 retries (3 total attempts)**, bounded backoff, no infinite loop. Rate-limit (`429`/`Retry-After`) retries count toward this same budget — `getHonoringRateLimit` is called with `maxRetries=2`. A `Retry-After` longer than the helper's cap fails as `rate-limit` instead of retrying early.
11. Execute real API call and assert both:
   - protocol-level contract (status/code/required response fields)
   - business-level invariant (identifier consistency, semantic constraints)
12. For expected failure paths, assert explicit error type/code (not only `require.Error`).
13. Define test data lifecycle explicitly:
   - setup source, idempotency key strategy, cleanup or safe reuse policy.

## Skip vs Fail (CI Integrity)

`t.Skip` on a *misconfigured* run is a false green: `go test` exits 0 when every test
skips, so a CI job that lost its config — or points at a live vendor — passes silently.

| Situation | Behavior |
|-----------|----------|
| Run gate unset (`THIRDPARTY_INTEGRATION != 1`) | `t.Skip` (not requested) |
| Gate set, a required var missing/empty | `t.Fatalf` |
| Gate set, target is prod/live (ENV, or host not on `VENDOR_SANDBOX_HOSTS`) without `INTEGRATION_ALLOW_PROD=1` | `t.Fatalf` |
| Gate set, account not on `VENDOR_TEST_ACCOUNTS` (no flag lifts this) | `t.Fatalf` |
| Gate set, destructive op without `INTEGRATION_ALLOW_DESTRUCTIVE=1` | `t.Skip` (opt-in tier — keep in a separate CI job) |

Once `THIRDPARTY_INTEGRATION=1` is set, the only acceptable `t.Skip` is a destructive/scaffold
opt-in tier that the base gate does not depend on. Everything else becomes `t.Fatalf`.

An individual test calling `t.Skip` is fine, but a *whole run* in which **every** test skipped
verified nothing — `run_vendor_integration.sh` treats that (and a `-run` pattern matching nothing)
as a failure, not a green PASS. So point an all-destructive CI job at its own package/`-run` scope
and give it `INTEGRATION_ALLOW_DESTRUCTIVE=1`; a destructive job that skips everything is a
misconfiguration the runner surfaces.

## Go Implementation Baseline

The canonical prod/account/destructive safety helpers — `requireVendorIntegration`,
`assertTestAccount`, `isProdVendorTarget`, `assertVendorDestructiveSafe`, `maskID`, `redactURL`,
`unwrapURLErr`, `parseRetryAfter`, `vendorTransport` (host + method guard and call budget, per
request), `spendVendorCall`, `getHonoringRateLimit`, and the gRPC counterparts
`grpcTargetHost` / `isProdGRPCTarget` / `redactGRPCTarget` / `requireVendorGRPCIntegration` /
`assertVendorGRPCDestructiveSafe` — live in:
- `references/go-baseline.md`

Copy them into the test package as written, in one `_test.go` file per package, keeping the
`go-baseline <date> (helpers sha256:…)` line so a copy's version can be compared with the skill's
later. They fail CLOSED (a sandbox host must be on `VENDOR_SANDBOX_HOSTS`; a test account must be
on `VENDOR_TEST_ACCOUNTS`) and are kept token-identical to the regression fixture, which is why
they are a separate reference rather than inlined here — do not paraphrase the safety logic.

`references/vendor-examples.md` shows a full test that calls a real endpoint through the
project's vendor client using these helpers: every HTTP call goes through `vendorTransport`,
Retry-After is honored by `getHonoringRateLimit`, IDs are masked, and gRPC RPCs charge the same
budget with `spendVendorCall`. gRPC vendors use `isProdGRPCTarget` for the sandbox check.

## Configuration Gate (Mandatory)

Before generating or updating test code, apply the gate in:
- `references/common-integration-gate.md`

## Vendor-Specific Safety Additions (executable rules)

These are concrete, testable rules — not principles. The regression suite runs the helpers they
name in a compiled Go fixture. What a test does around those helpers (for example rule 8's
`status.Code`, `conn.Close()` and per-RPC deadline) is checked only when you score the test
against `references/checklists.md`.

1. **Sandbox host allowlist (fail closed).** A vendor target is non-prod only if its host is
   on `VENDOR_SANDBOX_HOSTS`. Unset or non-matching host → treated as production (refuse).
2. **Test account allowlist (fail closed).** `VENDOR_TEST_ACCOUNTS` is required; the account/
   project/tenant must be on it (`assertTestAccount`). A prod account like `acct_live_9` is refused.
3. **Production writes forbidden under ALL flags.** `INTEGRATION_ALLOW_PROD=1` permits READ-only
   prod tests, never writes. A destructive call against a prod/live target fails even with
   `ALLOW_PROD=1` + `ALLOW_DESTRUCTIVE=1` (`assertVendorDestructiveSafe`). `vendorTransport`
   enforces it per request as well: to a non-sandbox host it sends only `GET`/`HEAD`/`OPTIONS`,
   and only with `ALLOW_PROD=1` — so a write is refused in a test that never called the gate
   helper, and a sandbox host that redirects to production is stopped at the redirect.
4. **Mutations require an idempotency key.** Destructive/write calls must pass a non-empty
   `Idempotency-Key` (also protects against duplicate charges on retry).
5. **Bounded call budget (cost control).** Cap real calls per package run — one test binary,
   all its tests together, not each test — with `VENDOR_MAX_CALLS` (default 20). Every HTTP call
   goes through `vendorTransport`, which charges each request it sends (a client's internal
   retries included) and errors past the cap; a call that cannot go through it (gRPC, an SDK's
   own transport) calls `spendVendorCall(t)` first, which `t.Fatalf`s past the cap — a runaway
   loop against a paid API must not silently rack up cost.
6. **Retry-After / 429 handling.** On `429`, honor the `Retry-After` header (do not hammer), and
   classify the failure as `rate-limit`, never `contract`. A `Retry-After` longer than the
   helper's cap is a `rate-limit` failure at once: retrying after the cap would send the request
   before the vendor allows it. Assert `X-RateLimit-Remaining`/`Retry-After` when the vendor sends them.
7. **Mask sensitive IDs and secrets.** Never log tokens, API keys, or raw customer/tenant/account
   IDs. Mask IDs in `t.Logf`/assertions with `maskID` (`acct_live_12345` → `ac***45`; IDs of 8
   characters or fewer → `***`); redact `Authorization`. As a backstop the runner replaces
   credential values from the env file with `[REDACTED]` in its output and fails the run (exit 5).
8. **gRPC specifics** (when the vendor is gRPC): gate reads with `requireVendorGRPCIntegration`
   and writes with `assertVendorGRPCDestructiveSafe` (same rules as their HTTP counterparts), and
   charge each RPC with `spendVendorCall(t)`. Assert `status.Code(err)` (not string matching),
   `defer conn.Close()`, and set a deadline via `context.WithTimeout` on every RPC. Map vendor
   codes to your domain errors at the boundary. gRPC calls do not pass `vendorTransport`, so the
   per-request host/method guard is HTTP-only; the gate helpers are the gRPC enforcement point.
9. **Retry policy bounded and explicit.** Default no retry; if enabled, max 1-2 with bounded
   backoff, honoring `ctx.Done()` — no hidden infinite retries.

## Safety Rules

- Use dedicated test tenant/account identifiers only (validated against `VENDOR_TEST_ACCOUNTS`).
- Prefer idempotent or low-risk API operations.
- Never hardcode secrets/tokens in test source; never log tokens or raw customer/tenant IDs (mask them).
- **Skip vs Fail**: `t.Skip` only when the run gate is off (or for a destructive/scaffold opt-in tier). When the gate is set but a required var is missing, or the target is prod/non-sandbox, `t.Fatalf` — a silent skip false-greens CI. See §Skip vs Fail (CI Integrity).
- Keep timeout strict (for example 10-30s) and avoid unbounded retries.
- Refuse production/live targets by ENV and host unless `INTEGRATION_ALLOW_PROD=1` (reads only); refuse a non-test account under every flag.

## Execution

Use vendor-specific run commands documented in:
- `references/vendor-examples.md`

Run the tests only through the runner, from the **target repository root** (so a relative
package like `./internal/...` resolves against that repo), with exactly this command prefix:

```bash
bash ${CLAUDE_SKILL_DIR}/scripts/run_vendor_integration.sh --env-prefix <VENDOR>_ .env.integration ./internal/pkg/thirdparty/<vendor> -run Integration
```

- **Why a runner.** Separate Bash invocations do not carry env vars forward, so an "`export` …
  then `go test`" recipe is unreliable under a strict tool runtime; the runner does it in one.
- **The env file is data with allowlisted keys.** The runner **parses** the gitignored env file
  as `KEY=VALUE` (it never `source`s it — sourcing would execute shell hidden in the file) and
  accepts only the gate keys, `ENV`, `CONFIG_DIR`, and keys under a prefix declared with
  `--env-prefix` (e.g. `--env-prefix STRIPE_` for `STRIPE_BASE_URL`, `STRIPE_TOKEN`). Anything
  else — `GOFLAGS`, `GOCACHEPROG`, `GOENV`, `PATH`, `HOME`, proxies, `LD_*` — is refused: those
  change what `go test` runs and belong in the shell or CI job.
- **Fixed flags.** `-json=false -tags=integration -count=1 -timeout=<bounded> -p=<n> -parallel=<n> -v`.
  Extra args are limited to a strict allowlist (`-run`/`-skip`/`-shuffle` + value,
  `-v`/`-race`/`-short`/`-failfast`), so neither `-count`/`-timeout`/`-tags`/`-p`/`-parallel` nor
  their `-test.count`/`-test.timeout` binary-flag forms, nor `-args`, can slip through; a package
  starting with `-` is refused.
- **Bounds.** `VENDOR_TEST_TIMEOUT` (default 300s) must be within `[1s, 3600s]` and
  `VENDOR_TEST_PARALLELISM` (default 1, serial) within `[1,4]`. A value outside its range is
  refused with exit 2, not adjusted.
- **Credential redaction.** Values (8+ characters) of env-file keys whose name looks like a
  credential (`*TOKEN*`, `*SECRET*`, `*PASSWORD*`, `*_KEY`, …) are replaced with `[REDACTED]` in
  the streamed output, and a green run in which one appeared exits 5.
- **Anti-false-green.** A green run is reported as failure (exit 4) unless at least one test
  whose name contains the marker (`VENDOR_TEST_NAME_MATCH`, default `Integration`) actually
  PASSED — so an all-skip run (e.g. a destructive tier without `INTEGRATION_ALLOW_DESTRUCTIVE=1`)
  or a bad `-run` pattern never false-greens. A parent test prints `--- PASS` when every one of its
  subtests skipped, so the runner counts only results that have no subtests below them.

**Tool permissions.** `allowed-tools` auto-approves only this runner, by its absolute path:
Claude Code expands `${CLAUDE_SKILL_DIR}` both here and in `allowed-tools`, so the command above
matches. `go test` / `go build` / `go vet` are deliberately not auto-approved — a trailing-`*`
rule for them also approves `-exec`, `-toolexec` or `-vettool`, which run an arbitrary program
and skip every check above. A compile check (`go vet -tags=integration <pkg>`) therefore asks
for permission. The regression suite under `scripts/tests/` is maintainer tooling
(`python3 -m unittest`), intentionally outside this skill's runtime allowlist.

## Output Contract

Use the output contract in:
- `references/common-output-contract.md`

## References (Load Selectively)

1. **Always read**: `references/common-integration-gate.md` — gate design, resolved-host + account validation, degradation levels, skip-vs-fail. _Parallel to `$api-integration-test`'s gate (same safety bar, plus vendor rules) — it is a **separate file**, not shared; edits do not propagate between skills._
2. **Always read**: `references/common-output-contract.md` — structured report format. _Parallel to `$api-integration-test`'s — a separate file, not shared._
3. **Always read when writing test code**: `references/go-baseline.md` — the canonical Go safety helpers; copy them into the test package verbatim, in one file per package, version line included (kept token-identical to the regression fixture).
4. **Read if authoring new tests or triaging failures**: `references/checklists.md` —
   when you author or review test code you MUST then score it against that file's
   §Test Quality Checklist and report the verdict (output-contract field 9): any single
   **Critical** FAIL is an overall FAIL, Standard needs ≥4/5, Hygiene ≥3/4.
5. **Read if no vendor pattern exists in the repo**: `references/vendor-examples.md` — generic template and run commands
