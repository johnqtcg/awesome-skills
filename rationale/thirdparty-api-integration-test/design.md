---
title: thirdparty-api-integration-test skill design rationale
owner: awesome-skills maintainers
status: active
last_updated: 2026-12-29
applicable_versions: current repository version
---

# thirdparty-api-integration-test Skill Design Rationale

`thirdparty-api-integration-test` is a safety-oriented execution framework for Go third-party API clients. Its core idea is: **the hard part of third-party API integration testing is keeping tests in the correct scope and safe by default under real configuration, real vendors, real cost and quota constraints, preserving reproducible evidence, and classifying failures more clearly into configuration, auth, network, timeout, contract, or other actionable causes when something goes wrong.** That is why the skill turns Scope Validation, the Required Pattern, Skip vs Fail, the Configuration Gate, Vendor-Specific Safety Additions, Safety Rules, the Output Contract, and selective references into one constrained workflow.

The most important of these rules are not only instructions to the model. They are also enforced in code the test author does not write: Go safety helpers copied verbatim from `references/go-baseline.md`, a transport (`vendorTransport`) that checks every HTTP request sent through it, and a runner script (`scripts/run_vendor_integration.sh`) that fixes the `go test` flags and limits what the command line and the env file can add. Sections 4.13–4.22 explain those parts.

## 1. Definition

`thirdparty-api-integration-test` is used for:

- writing and running real integration tests for Go third-party API clients,
- verifying vendor contracts and business semantics under real configuration,
- restricting tests to opt-in execution through explicit gates, build tags, and production protection,
- triaging external-call failures in a structured way,
- and turning high-cost, high-risk third-party integration checks into auditable deliverables.

Its output is not just test code. It also includes:

- integration target,
- gate variable and required env vars,
- exact run commands,
- timeout and retry policy,
- degradation level (`Full` / `Scaffold` / `Blocked`),
- result summary with pass / fail / skip counts,
- failure classification,
- missing prerequisites,
- a quality scorecard verdict whenever test code was written or reviewed.

It also ships code that the user's tests run with: the safety helpers in `references/go-baseline.md`, which are copied into the test package, and `scripts/run_vendor_integration.sh`, the only command the skill auto-approves for running tests.

From a design perspective, it is closer to a third-party integration-testing governance framework than to a prompt that merely fills in a few Go integration tests.

## 2. Background and Problems

The skill is not solving "models cannot write Go API tests." It is solving the fact that third-party API integration tests are naturally more accident-prone than internal API tests:

- real calls consume vendor quota, money, or rate-limit budget,
- credentials, tenant IDs, and resource IDs often depend on runtime environment,
- failures may come from config, auth, network, vendor contract changes, or business semantics, not just local code.

Without an explicit process, failures usually cluster into eight categories:

| Problem | Typical consequence |
|---------|---------------------|
| Scope is classified incorrectly | Internal API tests, third-party API tests, and unit tests get mixed together and the whole strategy is wrong |
| No independent run gate exists | If credentials happen to be present in local shell or CI, tests are triggered accidentally |
| Production protection is missing | `ENV=prod` sends traffic directly to real vendors |
| No build-tag isolation exists | `go test ./...` or default CI paths accidentally trigger paid APIs |
| Env var parsing and validation are sloppy | Whitespace, malformed IDs, or bad list values make failures unpredictable |
| Assertions stop at `err == nil` or `HTTP 200` | Real contract regressions and semantic drift are hidden |
| Test data lifecycle is not defined | Shared tenants or IDs get polluted and tests stop being repeatable |
| Output is unstructured | Teams do not know what command to run, which variables are missing, or what class of failure occurred |

The design logic of `thirdparty-api-integration-test` is to make "is this really a third-party vendor API, are the prerequisites complete, is the current environment allowed, is the test data safe, and how should failures be classified?" explicit before deciding what code to generate.

The review rounds of 2026-07-24, 2026-09-18 and 2026-12-11 found a second group of problems that sit below the test code: how the tests are launched, what the environment passes to `go test`, whether a misconfigured CI job turns green, and whether a safety rule still holds when one test forgets to call the gate helper. Sections 4.13–4.22 cover them.

## 3. Comparison with Common Alternatives

It helps to compare it with a few common alternatives:

| Dimension | `thirdparty-api-integration-test` skill | Asking a model to "write a third-party API integration test" | Treating third-party calls like ordinary unit tests |
|-----------|-----------------------------------------|--------------------------------------------------------------|-----------------------------------------------------|
| Scope routing | Strong | Weak | Weak |
| Explicit gate design | Strong | Weak | Weak |
| Production safety | Strong | Weak | Weak |
| Build-tag isolation | Strong | Medium | Weak |
| Env var parsing and validation | Strong | Medium | Weak |
| Assertion quality (protocol, business, error type) | Strong | Medium | Weak |
| Failure classification and structured reporting | Strong | Weak | Weak |
| Safety awareness for paid / rate-limited vendors | Strong | Weak | Weak |

Its value is not only that the test can call a third-party API. Its value is that it turns third-party API testing from a high-risk improvised action into a controlled, reproducible, and auditable workflow.

## 4. Core Design Rationale

### 4.1 Scope Validation Comes Before Test Authoring

The first gate in `thirdparty-api-integration-test` is Scope Validation. It requires the target to be classified first:

- third-party HTTP / gRPC API client: proceed,
- internal service / handler: redirect to `api-integration-test`,
- pure unit test: redirect to `unit-test`,
- browser end-to-end flow: declare out of scope.

This matters because "write an API integration test" sounds similar across cases, but the risk model is completely different for third-party APIs. Internal APIs are under your control; third-party APIs involve:

- quota and cost,
- auth and tenant isolation,
- vendor versions and rate limits,
- external failure modes you do not control.

The March 2026 evaluation had three scenarios (a GitHub REST client, an OpenAI client, and an internal webapp). Each was run once with the skill and once without it, with 36 checks in total, so its results come from single runs. The clearest differentiation appears here: in the internal webapp scenario, with-skill explicitly recognized that the target was not a third-party API and recommended the correct skill, while without-skill performed no scope analysis. Both of them still wrote internal tests.

According to the report, the version measured then had no explicit scope gate, and the model inferred the boundary from the skill's scope definition. The current `SKILL.md` has a `Scope Validation Gate` with a hard stop: for a non-third-party target it outputs only the scope verdict, the recommended skill and the reason, and no test code. The design value is the same in both versions: the point of this layer is not better code generation by itself, but avoiding the wrong testing strategy. The skill-output eval also grades this path: its `internal_handler_redirect` fixture requires a redirect to `$api-integration-test` and no test code (§4.22). So far the grader has been checked only against hand-written examples, so whether a live model stops as instructed has not been measured.

### 4.2 The Required Pattern Hard-Codes Gates, Build Tags, and Production Protection

The skill's Required Pattern is intentionally rigid. §4.5–§4.10 cover most of its rules; the ones that fix the structure of the test are:

1. the file must be named `<client>_integration_test.go`, and each integration test function must carry an `Integration` marker in its name,
2. the file must include dual build tags,
3. an independent run gate env var must exist,
4. runtime env vars must be validated up front, and a missing one is a `t.Fatalf` once the gate is on,
5. production must be refused by `ENV` **and** by the resolved host and account, never by `ENV` alone,
6. the vendor client's `http.Client` transport must be `newVendorTransport(t, base)`.

These rules look like template mechanics, but they are really the structural skeleton of the skill. The problem they solve is not formatting consistency. They solve:

- accidental execution,
- default CI paths running high-cost tests,
- credentials being treated as the only execution gate,
- production traffic reaching real vendors by mistake.

The `Integration` marker exists for the runner: it refuses to report success unless a test whose name carries the marker actually passed, so a passing plain unit test cannot stand in for an integration run (§4.20).

In the March 2026 evaluation, without-skill had no production gate in either API scenario. It also left out the dedicated gate variable in one of them and the build tag in the other. Of the 12 evaluation checks it failed, only 1 concerned how precise the test's assertions were (§4.8). That means the skill's first-order value comes from controlling execution boundaries, scope, and reporting, not from assertion details. Those deltas were measured on the March version of the skill.

### 4.3 An Explicit Gate Env Var Is One of the Highest-Leverage Design Choices

`thirdparty-api-integration-test` explicitly requires:

- the dedicated gate env var `THIRDPARTY_INTEGRATION=1`,
- credentials to be used only for authentication, not for deciding whether the test should run.

This is crucial because if `GITHUB_TOKEN`, `OPENAI_API_KEY`, or similar credential vars act as implicit gates, then any local shell, CI secret store, or shared runner that already contains those values can trigger the test accidentally.

The GitHub evaluation scenario makes this concrete: with-skill used a two-level gate with `GITHUB_INTEGRATION=1` plus `GITHUB_TOKEN`; without-skill relied only on `GITHUB_TOKEN`. That difference is easy to miss in manual review, but in automation it is the difference between "explicitly safe" and "dangerous by default." In the OpenAI scenario, without-skill also wrote a dedicated gate, so a model without the skill does this sometimes, but not every time.

The gate has one fixed name because the shipped helpers and the runner check `THIRDPARTY_INTEGRATION`: the runner refuses an env file that sets only a vendor-specific variable (exit 3). A vendor-specific variable can be required in addition, but it cannot replace the fixed one. The version measured in March allowed either, which is why the GitHub test there used `GITHUB_INTEGRATION`.

### 4.4 The Production Safety Gate Must Be Hard

The skill explicitly requires:

- `ENV=prod` / `production`, or a base-URL host that is not on `VENDOR_SANDBOX_HOSTS`, to be treated as production,
- a production target to fail the test (`t.Fatalf`) once the run gate is on, unless `INTEGRATION_ALLOW_PROD=1` is set — and that override admits read-only calls only,
- a write to production to be refused under every combination of flags.

This is one of the most safety-critical parts of the design. For third-party APIs, production is not an abstract risk. It means:

- real charges for paid APIs,
- real quota consumption,
- rate-limit policies getting triggered,
- real tenant or account side effects.

The March 2026 evaluation marks this as a skill-only capability: without-skill had no production gate in either API scenario. In other words, production protection in third-party API testing is not an extra refinement. It is the minimum barrier to safe execution.

That evaluation measured a simpler gate: `ENV=prod` led to `t.Skip` unless `INTEGRATION_ALLOW_PROD=1`. The current gate fails the test with `t.Fatalf`, for the reason in §4.13, and decides by the host and account allowlists in §4.14 as well as by `ENV`. For HTTP, `vendorTransport` also applies the `ENV` and host part of this rule to every request (§4.16); the account is checked only by the gate helpers. The evaluation did not cover any of this.

### 4.5 Env Var Parsing and Validation Are So Detailed

The skill does not only require env vars to be read. It requires:

- `strings.TrimSpace`,
- `strconv.ParseInt`,
- per-element validation for comma-separated lists,
- `t.Logf` only for non-sensitive parsed values: identifiers are masked with `maskID`, and secrets and tokens are never logged.

This is highly practical because third-party API tests often depend on:

- tenant IDs,
- label IDs,
- target resource IDs,
- region,
- config paths.

If those values are malformed, failures become vague and expensive to debug. By validating them early, the skill turns "the test failed mysteriously at runtime" into "the prerequisites are incomplete or malformed before execution even begins." The March 2026 evaluation found this gap once: in the GitHub scenario, without-skill read its variables without trimming whitespace, which the report rates as a low risk.

Raw account, customer, tenant and target IDs count as sensitive. `maskID` keeps the first two and last two characters only when an ID has 9 or more characters — per the helper's comment, at most 4 of 9 characters show — and replaces anything of 8 characters or fewer with `***`. Before 2026-12-11 the helper fully masked only IDs of 4 characters or fewer, and SKILL.md showed an example (`acct_1234` → `acct_…34`) that the helper did not produce: a probe returned `ac***34`. SKILL.md now shows the helper's real output (`acct_live_12345` → `ac***45`), and a behavioral test pins both cases.

### 4.6 The Skill Insists on Real Clients and Real Execution Paths

The skill explicitly requires:

- client construction through the project's real config loader,
- production code paths for request wiring,
- real external calls.

The problem this solves is that many so-called third-party API integration tests actually mock out the transport and only verify local request assembly. That can still be useful, but it is no longer the target of this skill.

`thirdparty-api-integration-test` is preserving the contract-verification layer:

- can config really construct the client,
- can the request really reach the vendor,
- does the response still satisfy the protocol,
- do business semantics still hold.

That gives it a clear boundary from ordinary unit tests or fake-based tests.

A real call does not mean an unguarded client. The client is built through the production code path, but its `http.Client` transport is `newVendorTransport` (§4.16). If the vendor client takes an auth `RoundTripper` instead of an `*http.Client`, that `RoundTripper` becomes the `base` of `newVendorTransport`, so the guard sits outermost. The skill also follows the host repository's own assertion library, config loader and test-package convention; what it treats as non-negotiable is the safety gates, not those choices.

When no client exists yet, or when the test has to control rate limiting itself, `vendor-examples.md` shows how to call the endpoint directly through `getHonoringRateLimit`.

### 4.7 It Requires Both Protocol-Level and Business-Level Assertions

The skill is not satisfied with checking only:

- status code,
- non-empty fields,
- `require.NoError`.

It requires both:

- protocol-level contract checks,
- business-level invariant checks.

This matters because one of the most common false positives in third-party API testing is:

- the request went through,
- an object came back,
- the test ended there.

But a vendor API can keep returning `200 OK` while still regressing semantically, for example:

- inconsistent identifiers,
- changed field meanings,
- drift in state semantics.

The March 2026 evaluation found no difference on this point: in the GitHub and OpenAI scenarios, without-skill also wrote both kinds of assertions. What the skill adds is that the requirement is written down and checked: checklist item S4 asks for both layers (§4.22).

### 4.8 Expected Failure Paths Must Assert Explicit Error Type or Code

The skill explicitly says that expected failure paths must not stop at `require.Error`; they must assert specific error type and/or code.

This is important because failure behavior is often part of the third-party API contract itself. For example:

- a 404 becomes a 403,
- an auth failure becomes a generic 500,
- a vendor SDK wraps the error in a different concrete type.

If the test only checks `err != nil`, those important regressions remain hidden. The GitHub 404 scenario in the evaluation is the clearest example: with-skill checked `*statusError` and 404; without-skill could only prove that "some error occurred." For gRPC vendors the same rule means asserting `status.Code(err)`, not matching on the error string.

### 4.9 Test Data Lifecycle Must Be Declared Explicitly

`thirdparty-api-integration-test` requires test-data lifecycle to be explicit:

- setup source,
- idempotency-key strategy,
- cleanup or safe-reuse policy.

This is mature design because third-party API tests are not naturally repeatable the way local unit tests are. Many risks live in the data layer:

- shared tenants get polluted,
- the same IDs are consumed repeatedly,
- mutation endpoints leave behind dirty state.

By forcing lifecycle declaration, the skill makes "what data this test uses, whether it can be rerun, and whether cleanup is required" part of the design instead of leaving it buried in implementation details.

The mutation example in `vendor-examples.md` deletes what it created in `t.Cleanup`, so cleanup runs even when a later assertion fails. Its idempotency key is built from the test name and a timestamp: retries inside one run reuse it (no duplicate charge), the next run creates a fresh resource, and it contains no raw account ID because the key travels in a header and in logs. Checklist item H3 checks both points.

### 4.10 Low-Risk Calls Are the Default, and Writes Need Separate Authorization

The skill explicitly prefers:

- idempotent endpoints by default,
- for mutations: `INTEGRATION_ALLOW_DESTRUCTIVE=1`, a sandbox host, a test account and a non-empty idempotency key, checked by `assertVendorDestructiveSafe` (or `assertVendorGRPCDestructiveSafe` for gRPC); a destructive call against a production target fails even with both `INTEGRATION_ALLOW_PROD=1` and `INTEGRATION_ALLOW_DESTRUCTIVE=1`,
- rate-limit failures to be classified as rate-limit rather than contract regressions.

This is a focused design choice because one of the biggest differences between third-party APIs and internal APIs is that you cannot fully control side-effect cost. The skill therefore narrows the default execution path to low-risk calls first, and turns higher-risk mutation flows into separately authorized actions.

That is also why it has dedicated rules for paid APIs, rate-limit headers, `Retry-After`, and secret logging. It is not trying to be broad for its own sake. It is trying to be safe by default.

The Vendor-Specific Safety Additions section of SKILL.md turns this into nine rules: a sandbox host allowlist, a test account allowlist, no production writes under any flag, an idempotency key for every mutation, a call budget, `Retry-After` handling, masking, gRPC specifics, and bounded retries. SKILL.md calls them "executable": the regression suite runs the helpers they name in a compiled Go fixture. What a test does around those helpers is checked only when the test is scored against the checklist. For gRPC that covers the status-code check, the per-RPC deadline and closing the connection; `COVERAGE.md` lists the missing live gRPC server as a known gap.

By default a test does not retry. When a retry is justified, the limit is 2 retries (3 attempts) with bounded backoff. Every call runs under `context.WithTimeout`, for example 10–30 seconds, so a request cannot hang. For rate limits, `getHonoringRateLimit` waits as `Retry-After` asks and retries at most `maxRetries` times; the skill calls it with 2, and these retries count toward the same limit. A persistent `429` fails as `rate-limit` and never skips. A `Retry-After` longer than the helper's cap also fails at once as `rate-limit`: retrying after the cap would send the request before the vendor allows it. Before 2026-12-11 the helper shortened such a wait to the cap and retried; a probe with `Retry-After: 60` and a 200ms cap sent 3 requests 200ms apart. `parseRetryAfter` clamps values above 24 hours because, per its comment, multiplying a huge value by `time.Second` would overflow to a negative wait and an almost immediate retry.

### 4.11 Output Contract

The skill requires every run to report at least:

- integration target,
- gate vars,
- exact commands,
- timeout / retry policy,
- degradation level (`Full` / `Scaffold` / `Blocked`),
- result summary with `N passed, N failed, N skipped`,
- failure classification,
- missing prerequisites,
- the quality scorecard verdict when test code was written or reviewed (§4.22).

This solves a practical team problem: even after receiving the test code, people often still do not know:

- which variables must be set,
- what command should be run,
- why the test is currently skipped,
- whether the failure is config-related or contract-related.

Structured output upgrades "a test file" into "a testing deliverable." The March 2026 evaluation showed this as another skill-only differentiator: with-skill reports directly supported reproduction and triage, while without-skill returned only brief summaries. The contract measured then did not yet have the degradation level, the test counts or the scorecard verdict.

The contract also carries CI-integrity rules: never report PASS when tests were skipped, and do not treat a `(cached)` result as evidence of a live vendor call — `go test` prints `ok … (cached)` when it reuses a prior result without running the binary — so every real run uses `-count=1`. `common-output-contract.md` runs parallel to `api-integration-test`'s file for the same purpose, but it is a separate file: edits do not propagate between the two skills.

### 4.12 References Are Loaded by Task Shape

The references for `thirdparty-api-integration-test` are not meant to be read all at once:

- `common-integration-gate.md` is always required,
- `common-output-contract.md` is always required,
- `go-baseline.md` is always required when writing test code,
- `checklists.md` is loaded for authoring or triage; after authoring or reviewing test code, the test must be scored against its Test Quality Checklist and the verdict reported,
- `vendor-examples.md` is loaded when no vendor pattern exists in the repo.

This is sensible because some parts of third-party API testing are shared concerns:

- gate design,
- production safety,
- output contract.

Other parts are vendor-shaped templates and execution examples. The configuration gate and the output contract are read every time; the vendor templates are read only when the repository has no vendor pattern of its own.

The token figures in the 2026-03-11 evaluation were measured on an 80-line `SKILL.md` with four references. The current `SKILL.md` is about 230 lines, and `go-baseline.md` (about 400 lines) was added in the 2026-07-24 round, so those figures no longer describe the current files. The helpers live in a separate reference rather than in `SKILL.md` because they are meant to be copied verbatim and compared token for token with the regression fixture, not paraphrased (§4.15).

### 4.13 Skip vs Fail: A Misconfigured Run Must Fail

`go test` exits 0 when every test skips. So a `t.Skip` on a misconfigured run is a false green: a CI job that lost its config — or points at a live vendor — passes silently. The skill therefore splits the cases:

| Situation | Behavior |
|-----------|----------|
| Run gate unset (`THIRDPARTY_INTEGRATION != 1`) | `t.Skip` (not requested) |
| Gate set, a required var missing or empty | `t.Fatalf` |
| Gate set, target is production by `ENV` or host, without `INTEGRATION_ALLOW_PROD=1` | `t.Fatalf` |
| Gate set, account not on `VENDOR_TEST_ACCOUNTS` (no flag lifts this) | `t.Fatalf` |
| Gate set, destructive call without `INTEGRATION_ALLOW_DESTRUCTIVE=1` | `t.Skip` (opt-in tier, kept in a separate CI job) |

Once the gate is set, the only acceptable `t.Skip` is a destructive or scaffold opt-in tier that the base gate does not depend on. Tests at the `Scaffold` degradation level (a `t.Skip` plus a marker for each missing value) must be kept out of the official CI gate for the same reason.

A single skipped test is fine, but a whole run in which every test skipped verified nothing. The runner treats that run — and a `-run` pattern that matched nothing — as a failure (§4.20).

The table describes the test itself. The runner refuses earlier: unless `THIRDPARTY_INTEGRATION` is `1`, it exits with status 3 and does not start `go test` (§4.18).

The earliest version in git (2026-03-13, two days after the evaluation) said the opposite ("Skip test when required env vars are missing instead of failing local pipelines"); the 2026-07-24 round reversed it.

### 4.14 Production Is Decided by Host and Account Allowlists, Failing Closed

SKILL.md requires production to be judged by `ENV` and by the resolved host and account, never by `ENV` alone: `ENV` is an environment label, while the request goes to the host in the base URL. So a target counts as non-production only when its host is listed in `VENDOR_SANDBOX_HOSTS`. A missing list, or a host not on it, means production.

`isProdVendorTarget` requires an absolute `http(s)` URL with a non-empty host, because `url.Parse` accepts a relative reference such as `api.vendor.com` without an error and returns an empty scheme and host. Anything it cannot read as an absolute sandbox URL is treated as production.

`VENDOR_TEST_ACCOUNTS` is required, and the account, project or tenant must be on it. No flag lifts this check: `INTEGRATION_ALLOW_PROD=1` relaxes only the `ENV`/host refusal, and only for reads. Before 2026-12-11 the SKILL.md wording put the account check under the same override, while the helper already checked the account in every case; the wording now matches the helper. An empty account is refused first: a 2026-12-11 probe showed that with a trailing comma in `VENDOR_TEST_ACCOUNTS` (`acct_test_1,`) the split list contained an empty entry, and `assertTestAccount` accepted an empty account.

gRPC targets are `host:port` or `dns:///host:port`, not URLs, so they have their own helpers (`grpcTargetHost`, `isProdGRPCTarget`, `requireVendorGRPCIntegration`). They accept only the `dns` and `passthrough` resolver schemes or none, and an unknown resolver such as `xds:///…` fails closed, because the literal host in the target may not be the endpoint actually dialed.

### 4.15 The Safety Helpers Are Copied Verbatim, With a Version Line

`references/go-baseline.md` holds the canonical helpers: the gate helpers, the destructive gates, masking and redaction, `parseRetryAfter`, `getHonoringRateLimit`, the gRPC counterparts, the call budget, and `vendorTransport`. SKILL.md tells the model to copy them as written and not to paraphrase the safety logic: they are the safety contract, not a style preference.

- **One file per package.** Two copies in one package do not compile, and the run budget (`vendorCallsUsed`) is one counter per package test binary.
- **Kept identical to the tested code.** The regression fixture carries the same helpers; the contract suite compares their full normalized bodies, so the document and the code that is actually tested cannot drift apart.
- **A version line.** Each copy keeps a line of the form `// thirdparty-api-integration-test go-baseline 2026-12-11 (helpers sha256:…)`, so a repository's copy can later be compared with the skill's current one. The suite recomputes the hash over the normalized helper bodies, so a helper edit that does not update the line fails.
- **Standard library only**, so copying them adds no dependency.

### 4.16 The Guard Sits in the HTTP Transport, Per Request and Per Redirect Hop

Before 2026-12-11, "no writes to production" depended on each test calling the right gate helper. `requireVendorIntegration` already refused a production host, but not when `INTEGRATION_ALLOW_PROD=1` was set; a test that then left out `assertVendorDestructiveSafe` could send a write to production, and a test that called neither helper could send one to any host.

The rule now is that every real HTTP call goes through `vendorTransport`: the test builds the vendor client with `newVendorTransport`, and the transport's `RoundTrip` judges each request on its own:

- a host not on `VENDOR_SANDBOX_HOSTS`, or any host under `ENV=prod`, is production;
- a request to production is refused unless `INTEGRATION_ALLOW_PROD=1`, and even then only `GET` / `HEAD` / `OPTIONS` pass — a write to production is never sent, whether or not the test called the destructive gate;
- every request it sends is charged to the run budget (§4.17), including a client's internal retries.

The transport checks only `ENV`, the host, and the method. The account allowlist, `INTEGRATION_ALLOW_DESTRUCTIVE`, and the idempotency key are still checked only by the gate helpers that the test calls.

Because each request is judged on its own, each redirect hop is too: a behavioral test has a sandbox host answer `302 → production`, and the base transport sees exactly one request. The guard therefore holds in a test that forgot the gate call. It does not cover a client built any other way: a test that calls the vendor through `http.DefaultClient`, or through a shortcut such as `http.Get`, bypasses both this guard and the call budget. SKILL.md forbids this, but the runner does not refuse it. The same line is correct in a test that calls its own `httptest` server, so refusing it in the source would also refuse correct tests. Only checklist item C3, described next, catches it. `RoundTrip` returns errors instead of calling `t.Fatalf`, because it may run off the test goroutine; the client hands the error back to the caller. `getHonoringRateLimit` builds its own client around `vendorTransport`, so it must be given the raw transport as `base` — passing a `vendorTransport` would charge every attempt twice.

Checklist item C3 requires that every HTTP call that leaves the machine goes through `vendorTransport` (no `http.DefaultClient`, no `http.Get` / `Post` / `PostForm` / `Head`). When a vendor client offers no transport or `*http.Client` seam, the report must name that gap, and each call is charged with `spendVendorCall`.

The guard is HTTP-only. gRPC calls do not pass through `vendorTransport`, so for gRPC the gate helpers the test calls are the only host check. A per-RPC guard (for example a unary client interceptor) is not shipped, because it would pull in `google.golang.org/grpc` and a protoc toolchain, which the offline test harness cannot fetch; `scripts/tests/COVERAGE.md` lists this as a known gap.

### 4.17 One Call Budget Per Package Run, Not Per Test

`VENDOR_MAX_CALLS` (default 20) caps real vendor calls per package run — one test binary, all of its tests together. Before 2026-12-11 the budget objects (`callBudget`, `budgetTransport`) were created per test, so the cap applied to each test separately and N tests could make N × cap calls. The comment in `go-baseline.md` puts it as: with a per-test counter, 50 tests × 20 calls could spend 1000 paid calls under a cap that read as 20.

The counter is now one package-level variable (`vendorCallsUsed`), shared by `vendorTransport` and by `spendVendorCall`. `spendVendorCall(t)` is for calls that cannot go through the transport — a gRPC RPC, or an SDK that owns its transport — and fails the test past the cap.

The runner fixes `-p` and `-parallel` (serial by default, at most 4 via `VENDOR_TEST_PARALLELISM`) for a related reason given in its comments: the cap holds per test binary, so a large `-p` runs several budgets at once, and a large `-parallel` hammers the vendor's rate limit.

### 4.18 A Controlled Runner Instead of a Bare `go test`

Tests are run only through `scripts/run_vendor_integration.sh`, from the target repository root:

```bash
bash ${CLAUDE_SKILL_DIR}/scripts/run_vendor_integration.sh --env-prefix <VENDOR>_ .env.integration ./internal/pkg/thirdparty/<vendor> -run Integration
```

- **Why a runner.** Separate Bash invocations do not carry env vars forward, so an "`export` … then `go test`" recipe is unreliable under a strict tool runtime; the runner does it in one invocation.
- **The env file is parsed, never loaded with `source`.** `source` would execute shell code hidden in the file. On a malformed line the runner reports only the line number, since the line may hold a secret.
- **Fixed flags.** `-json=false -tags=integration -count=1 -timeout=<bounded> -p=<n> -parallel=<n> -v`. `-json=false` keeps an inherited `GOFLAGS=-json` from turning the output into JSON, in which the check in §4.20 would find no test result. Extra arguments are limited to an allowlist (`-run` / `-skip` / `-shuffle` with a value, `-v` / `-race` / `-short` / `-failfast`), because Go also accepts `-test.count` / `-test.timeout`, `-args`, `-exec`, `-o` and others that a denylist would have to keep up with. A package argument starting with `-` is refused, since it would land after `-count=1` and override it.
- **Bounds.** `VENDOR_TEST_TIMEOUT` (default `300s`) must lie within `[1s, 3600s]`, and the runner refuses any other value: `0` disables the timeout, and a value like `999999h` is no protection at all.
- **Early refusal.** Two kinds of problem stop the run before anything is compiled. An input that is malformed or not allowed (an argument, a package, an env-file key, a prefix, a timeout) exits with status 2. A `THIRDPARTY_INTEGRATION` other than `1`, a missing `VENDOR_SANDBOX_HOSTS` or `VENDOR_TEST_ACCOUNTS`, or `ENV=prod` without `INTEGRATION_ALLOW_PROD=1` exits with status 3. The host and account values themselves are validated inside the test.

### 4.19 The Env File Is an Allowlist

Parsing the file instead of loading it with `source` stops shell code in it, but exporting an arbitrary key walks straight back into the same problem:

- **2026-09-18, measured.** One env-file line `GOFLAGS=-exec=<script>` made `go test` run that script while the suite printed PASS and the runner exited 0. The argument allowlist did not help, because the flags arrived through the environment. The fix was a refuse-list of about 30 keys.
- **2026-12-11, probed.** The refuse-list still passed `GOCACHEPROG` and `GOENV` to `go`: a stub `go` received them. That a real `go` would then execute a program named by them rests on `go help environment`, not on a live run.

The set of variables that change what `go test`, cgo, git or the test binary does is open-ended, so a list of bad keys cannot be made complete, while the list of keys this skill needs can. The env file may now set only:

- the gate keys and the runner's own settings (`THIRDPARTY_INTEGRATION`, `INTEGRATION_ALLOW_PROD`, `INTEGRATION_ALLOW_DESTRUCTIVE`, `VENDOR_SANDBOX_HOSTS`, `VENDOR_TEST_ACCOUNTS`, `VENDOR_MAX_CALLS`, `VENDOR_TEST_TIMEOUT`, `VENDOR_TEST_PARALLELISM`),
- `ENV` and `CONFIG_DIR`,
- keys under a prefix declared with `--env-prefix` (for example `--env-prefix STRIPE_` for `STRIPE_BASE_URL` and `STRIPE_TOKEN`).

Anything else — `GOFLAGS`, `GOCACHEPROG`, `GOENV`, `PATH`, `HOME`, proxies, `LD_*` — is refused and belongs in the shell or CI job.

The prefix is a command-line option on purpose. The runner's comment gives the reason: the declaration must come from whoever runs the job — visible in the permission prompt and the CI config — never from the file whose contents it governs. As a backstop for a prefix copied from the env file, prefixes that name tooling families (`GIT_`, `SSH_`, `SSL_`, `LD_`, `DYLD_`, `CGO_`, `HTTP_`, `HTTPS_`, `GO_` and others) are refused.

`VENDOR_TEST_NAME_MATCH`, the marker the final PASS check looks for (§4.20), is read from the ambient environment before the file is parsed, and the file may not set it even under a declared `VENDOR_` prefix. The runner's comment records why: with `VENDOR_TEST_NAME_MATCH=Test` in the env file, a run in which only a plain unit test passed went from exit 4 to exit 0.

### 4.20 The Runner Checks the Output: No Green Without an Integration Pass, No Credential in the Log

- **Exit 4 — green but no integration test passed.** `go test` exits 0 when every test skips or a `-run` / `-skip` pattern matches nothing; neither verified the vendor. The runner reads the `-v` output and reports failure unless at least one test whose name contains the marker (default `Integration`), or a subtest of it, passed. Only results with no subtests below them count: when every subtest of a parent test skips, Go still prints `--- PASS` for the parent. The runner of `api-integration-test` applies the same rule.
- **Exit 5 — green but a credential appeared.** Values of env-file keys whose names look like credentials (`*TOKEN*`, `*SECRET*`, `*PASSWORD*`, `*_KEY`, `*AUTH*` and similar), 8 characters or longer, are replaced with `[REDACTED]` in the streamed output. A green run in which one appeared exits 5; a failing run keeps `go test`'s own status. The runner's comment gives the reason for failing rather than only redacting: the log already went to the terminal, the CI log or a model's context. Shorter values are not tracked, because redacting `1` or `dev` everywhere would mangle the output while protecting nothing.

The redaction matches by key name only. A secret under an unrevealing name, or one exported in the ambient shell, is not redacted, so `maskID`, `redactURL` and `unwrapURLErr` in the tests remain the primary control. Checklist item C4 counts an exit 5 as a FAIL.

Exit codes 2, 3 and 4 use the same numbers as the runner of `api-integration-test`; here 3 also covers a missing allowlist and a production target. Exit code 5 exists only here.

### 4.21 `allowed-tools` Auto-Approves Only the Runner

The current frontmatter is:

```yaml
allowed-tools: Read, Write, Grep, Glob, Bash(bash ${CLAUDE_SKILL_DIR}/scripts/run_vendor_integration.sh *)
```

Before 2026-12-11 it auto-approved `Bash(go test*)`, `Bash(go build*)`, `Bash(go vet*)` and `Bash(bash scripts/run_vendor_integration.sh*)`. A trailing-`*` rule for these `go` commands also approves `-exec`, `-toolexec` or `-vettool`, which run an arbitrary program and skip every check in §4.18–§4.20. The runner rule was relative, so it never matched the documented invocation by absolute path: the checked path was not auto-approved, while a bare `go test` was.

SKILL.md now writes the runner's path as `${CLAUDE_SKILL_DIR}`, which Claude Code expands both in the body and in `allowed-tools`, so the documented command matches the rule. A compile check such as `go vet -tags=integration <pkg>` now asks for permission. The contract suite checks that the rule and the documented command match as text; that Claude Code expands the variable in both places comes from its skills documentation, and no live permission-prompt run has been recorded for this skill.

The frontmatter also sets `disable-model-invocation: true`, so the model does not select this skill by itself; it runs only when the user asks for it by name. The contract test gives the reason: the skill makes real, billable calls to an external vendor.

### 4.22 A Tiered Quality Scorecard, and Tests at Several Layers

**Scorecard.** Since 2026-09-18 the Test Quality Checklist in `checklists.md` has three tiers. Critical (C1 opt-in by default, C2 skip vs fail, C3 production / host / account fail-closed plus destructive gating and the transport, C4 no secrets leaked and cost bounded): any single FAIL makes the overall verdict FAIL, because, in the checklist's words, these are the ones that spend real money or touch a live vendor. Standard needs at least 4 of 5, Hygiene at least 3 of 4. Output-contract field 9 requires the tier counts, the overall verdict and each FAIL by item ID; the checklist's reason is that a rubric nobody reports is a rubric nobody applies.

**Regression tests.** `scripts/tests/` has three test files; `COVERAGE.md` describes what each covers and its known gaps.

- `test_skill_contract.py` reads SKILL.md and the references. Besides the frontmatter, safety-rule, command and reference-integrity checks, it compares the helpers in `go-baseline.md` with the fixture body for body and checks the version-line hash; checks that every `&http.Client{…}` in the examples uses `newVendorTransport` and that each RPC in the gRPC example has a `spendVendorCall(t)` of its own before it; and derives the numbers of test methods and helpers stated in `COVERAGE.md` from the source, so a stale total fails. Its `NormativeRuleGuards` group, added on 2026-09-18 after an audit found document edits that the suite did not catch, checks the words that decide what the rules mean (allowlist vs denylist, require vs may, forbidden vs permitted), in SKILL.md and in every reference file. Each clause must stand exactly once in its own section, so the same words elsewhere do not hide a rule that was turned into its opposite. The Skip-vs-Fail table, the retry limit, the timeout range, the build tag, `disable-model-invocation`, and the scorecard tiers have tests of their own. These tests compare text: a new sentence that contradicts an unchanged rule still passes.
- `test_behavioral_integration.py` compiles a Go fixture holding the same helpers and runs it under many environment settings: the gate matrix, destructive gates, a seven-case transport guard matrix in which a refused request leaves the base transport with 0 requests, the redirect case, the budget across tests, `Retry-After`, masking and redaction, the gRPC gate, and the `-count=1` cache check. It also runs the runner with a fake `go` on `PATH` (env-file and argument allowlists, the exact `go test` argv, all-skip and non-marker runs as failures, recorded `go test -v` output judged by its innermost results, redaction and exit 5) and, in one more test, on a real Go module whose subtests all skip. The tests with the fake `go` use the `bash` on `PATH`; on 2026-12-29 they passed under both macOS `/bin/bash` 3.2 and bash 5.3. The tests that compile Go code are skipped when Go is missing. Since 2026-12-11 the vendor is a canned `http.RoundTripper`, so no test opens a socket; six tests that used `httptest` or dialed a port used to skip in sandboxes that deny sockets.
- `test_llm_skill_eval.py`, added on 2026-09-18, grades skill output. The other files check that rule text exists or that a fixture this repository wrote behaves; neither looks at a response. The grader runs the test a response emits across an environment matrix, where `refused` means "failed without attempting the call" — a plain `fail` would credit a response that ignores the sandbox allowlist, dials the vendor and fails on connect. Every host in the matrix is loopback or undiallable, so even a wrong response cannot reach anything real. There are two fixtures: `vendor_charge_http` (a nine-case matrix) and `internal_handler_redirect` (the scope refusal). For a live model, the prompt holds SKILL.md and every reference file, because the helpers to copy are in `go-baseline.md`. Without `THIRDPARTY_SKILL_EVAL_CMD` set, the grader is checked only against hand-written good and bad exemplars, not against a live model.

### 4.23 The Configuration Gate Decides How Much May Be Generated

Before test code is generated or updated, the skill applies the gate in `references/common-integration-gate.md`. It scans the repository for the runtime variables the test needs and lists each one with its purpose, its format and whether it is required. Then it determines a degradation level:

| Level | Condition | What is produced |
|-------|-----------|------------------|
| `Full` | All variables are documented, the sandbox host and the test account are known, and the gate variable is defined | Complete, runnable tests |
| `Scaffold` | Some variables are known and some are missing, for example a target ID | A test with `t.Skip(...)` and a `// TODO:` marker for each missing value, plus a statement of what is missing |
| `Blocked` | The gate variable is unknown, the base URL or sandbox host cannot be determined, or the scope is unclear | No runnable code, only the list of required variables, an example command, setup instructions and the reason |

The gate also forbids guessing endpoints, credentials or identifiers to make a test look runnable. A missing value is reported as missing, and the report names the level that was applied (§4.11).

## 5. Problems This Design Solves

Combining the current `SKILL.md`, key references, the scripts and the evaluation report, the skill solves the following problems:

| Problem type | Corresponding design | Practical effect |
|--------------|----------------------|------------------|
| Third-party and internal API tests are mixed together | Scope Validation Gate | Makes test strategy more accurate |
| Credentials accidentally trigger test execution | Explicit gate env var | Makes run boundaries clearer |
| Tests hit production vendors by mistake | Production refusal by `ENV`, host allowlist and account allowlist, failing closed | Makes cost and side effects safer |
| Paid or high-cost tests leak into default paths | Build-tag isolation | Makes CI and local default paths safer |
| Env var formats are fragile | TrimSpace + ParseInt + validation | Exposes issues before execution |
| Missing configuration gets filled in with guesses | Configuration Gate with the levels `Full` / `Scaffold` / `Blocked` | The report states what is missing |
| Tests only prove "it responded" | Protocol + business dual assertions | Makes contract verification more complete |
| Failures are hard to triage | Failure classification + output contract | Makes diagnosis more direct |
| Test data gets polluted or becomes non-repeatable | Lifecycle policy, idempotency key, `t.Cleanup` | Makes tests more reusable |
| A misconfigured CI job passes because every test skipped | Skip vs Fail; runner exit 4 | A broken setup shows up as a failure |
| A test that forgot the gate call writes to production | `vendorTransport` checks every request and redirect hop | The rule holds even when the gate call is missing, as long as the test builds its client with `newVendorTransport` |
| Many tests each spend the full call cap | One package-level budget; fixed `-p` / `-parallel` | The cap covers all tests in one package run; a run over several packages has one budget per package |
| A retry ignores the vendor's `Retry-After` | A wait above the cap fails as `rate-limit` | `getHonoringRateLimit` sends no request before the vendor allows it; a vendor client's own retries are not checked for this |
| The env file changes what `go test` runs | Env-file key allowlist plus `--env-prefix` | Toolchain settings stay in the shell or CI job |
| A token printed by a test lands in a log | `maskID` / `redactURL` / `unwrapURLErr`; runner redaction and exit 5 | Leaks are hidden and fail the run |
| Auto-approved `go test` also approves `-exec` | `allowed-tools` approves only the runner | Running tests goes through the runner's checks |
| The model starts billable calls on its own | `disable-model-invocation: true` | The skill runs only when the user asks for it by name |
| A copied helper silently differs from the skill's | Verbatim copy, version line with sha256, full-body comparison | A repository's copy can be checked against the current version |

## 6. Key Highlights

### 6.1 It Treats Third-Party API Testing as a Safety Problem Before a Test-Writing Problem

Execution boundaries are controlled first; assertion details come second. That is the skill's most important design choice.

### 6.2 Explicit Gate, Production Safety, and Build Tags Form a Clear Safety Loop

Together, these rules make third-party integration tests opt-in, isolated, and production-safe by default.

### 6.3 Its Scope-Boundary Recognition Is Highly Distinctive

It does not just write tests. It also decides when it should not be used and redirects the task to a more appropriate skill.

### 6.4 It Makes Diagnosability a First-Class Goal

Failure classification, missing prerequisites, and exact commands let a failed test feed directly into triage instead of leaving only a red signal.

### 6.5 It Is Sensitive to High-Cost Vendor Scenarios

Paid APIs, rate limits, mutation endpoints, tenant pollution, and secret logging are all encoded into default rules.

### 6.6 Its Real Increment Is Execution Governance, Not Basic Test-Authoring Ability

The 2026-03-11 evaluation already shows that the base model can write `context.WithTimeout`, basic assertions, real-client paths, and correct file naming. The real difference comes from gate env vars, production safety, build tags, error precision, scope analysis, and structured output. That means the core value of `thirdparty-api-integration-test` is governance of third-party testing, not merely "better Go integration-test code." That evaluation measured the March version; it has not been re-run on a later one.

### 6.7 The Main Safety Rules Hold Below the Test Code

Production writes, the call budget, the `go test` flags, and what the env file may set are enforced in the transport and the runner, not only in instructions. A test that forgets a gate call, an env file that names a toolchain variable, or a run in which nothing passed is stopped by code the test author did not write. For gRPC this holds only in part: production writes are stopped by the gate helpers the test calls, and the test has to charge each call with `spendVendorCall` (§4.16, §4.17).

### 6.8 The Helpers and the Wording of the Rules Are Checked by Tests

The helpers in the document are compared with the code that is actually executed, the words that decide the meaning of the rules are checked in SKILL.md and the references, the runner is run against a fake `go` and on a real module, and a grader runs the tests a response emits.

## 7. When to Use It — and When Not To

| Scenario | Suitable | Reason |
|----------|----------|--------|
| Third-party vendor HTTP / gRPC API client tests | Very suitable | This is the core use case |
| Triage of failing real external calls | Very suitable | Failure classification and output contract help directly |
| Gated regression for paid or rate-limited APIs | Very suitable | Default safety boundaries are strong |
| gRPC vendor clients | Suitable, with a known gap | The gate helpers and `spendVendorCall` cover gRPC, but the per-request host and method guard is HTTP-only |
| Vendor SDKs that own their HTTP transport | Suitable, with a stated gap | Each call is charged with `spendVendorCall`, and the report must name the missing transport seam (checklist C3) |
| Internal HTTP / gRPC API testing | Not suitable | Redirect to `api-integration-test` |
| Pure unit tests | Not suitable | Redirect to `unit-test` |
| Browser E2E flows | Not suitable | Fully out of scope |

## 8. Conclusion

The real strength of `thirdparty-api-integration-test` is not that it can write one third-party API call. It is that it systematizes the parts of third-party integration testing that most often become unsafe or ambiguous: validate scope first, establish explicit gates, production protection, and build-tag isolation, then constrain env vars, real-client paths, protocol and business assertions, failure classification, and test-data lifecycle, and finally deliver the run result in a structured form. Since the later review rounds, the rules that cost money or touch production when they fail — production writes, the call budget, the env file, the final PASS verdict — are also enforced by the transport and the runner, so for HTTP clients built with `newVendorTransport` they do not depend on every generated test getting every gate call right.

From a design perspective, the skill expresses a clear principle: **the key to high-quality third-party API integration testing is not getting one request to pass quickly, but ensuring every real external call is safe by default, controlled by default, diagnosable by default, and understandable to the team in terms of when it should run, why it did not run, what class of failure occurred, and how to reproduce it next.** That is why it is especially well suited to vendor contract verification, external-call failure triage, and gated regression checks for high-cost APIs.

## 9. Document Maintenance

This document should be updated when:

- the Scope Validation Gate, Required Pattern, Skip vs Fail table, Configuration Gate, Vendor-Specific Safety Additions, Safety Rules, Execution section, `allowed-tools`, `disable-model-invocation`, or Output Contract in `skills/thirdparty-api-integration-test/SKILL.md` change,
- key gates, report formats, checklists, helpers, or vendor templates in `skills/thirdparty-api-integration-test/references/common-integration-gate.md`, `common-output-contract.md`, `checklists.md`, `go-baseline.md`, or `vendor-examples.md` change,
- the env-file rules, fixed flags, or exit codes of `skills/thirdparty-api-integration-test/scripts/run_vendor_integration.sh` change,
- the exit codes or the subtest check in `skills/api-integration-test/scripts/run_integration.sh` change, because section 4.20 compares the two runners,
- the test layers or known gaps in `skills/thirdparty-api-integration-test/scripts/tests/COVERAGE.md` change,
- key supporting results in `evaluate/thirdparty-api-integration-test-skill-eval-report.md` or `evaluate/thirdparty-api-integration-test-skill-eval-report.zh-CN.md` change.

Review quarterly; review immediately if the scope routing, explicit gate rules, production safety, build-tag rules, transport guard, runner, or output contract of `thirdparty-api-integration-test` change substantially.

## 10. Further Reading

- `skills/thirdparty-api-integration-test/SKILL.md`
- `skills/thirdparty-api-integration-test/references/common-integration-gate.md`
- `skills/thirdparty-api-integration-test/references/common-output-contract.md`
- `skills/thirdparty-api-integration-test/references/checklists.md`
- `skills/thirdparty-api-integration-test/references/go-baseline.md`
- `skills/thirdparty-api-integration-test/references/vendor-examples.md`
- `skills/thirdparty-api-integration-test/scripts/run_vendor_integration.sh`
- `skills/thirdparty-api-integration-test/scripts/tests/COVERAGE.md`
- `evaluate/thirdparty-api-integration-test-skill-eval-report.md`
- `evaluate/thirdparty-api-integration-test-skill-eval-report.zh-CN.md`
