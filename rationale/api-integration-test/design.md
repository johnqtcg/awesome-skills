---
title: api-integration-test skill design rationale
owner: awesome-skills maintainers
status: active
last_updated: 2026-12-29
applicable_versions: current repository version
---

# api-integration-test Skill Design Rationale

`api-integration-test` is a safety-oriented execution framework for internal API integration tests. Its core idea is: **integration testing should first establish whether the test type is correct, whether the available configuration is sufficient, whether the runtime path is safe, and whether the resulting test can be understood, executed, and audited by the team over time.** That is why the skill turns scope validation, Go-version adaptation, configuration completeness, execution mode, safety gates, build-tag isolation, and structured reporting into a fixed workflow. It also applies one rule to every run: a run that verified nothing must not be reported as a pass.

## 1. Definition

`api-integration-test` is a skill for gated integration tests against internal Go HTTP / gRPC APIs. It is designed to create, maintain, and run integration tests with real configuration, focusing on contract verification, failure diagnosis, and safe controlled execution. Its output is not just test code. It also includes execution mode, degradation level, required environment variables, exact run commands, and a structured result report.

## 2. Background and Problems

The skill is not solving "people do not know how to write Go tests." It is solving "many so-called integration tests are not reliable in scope, safety, executability, or long-term maintainability."

Without a clear framework, problems usually fall into seven categories:

| Problem | Typical consequence |
|---------|---------------------|
| Wrong scope classification | Third-party API tests, unit tests, and internal API integration tests get mixed together and the whole approach is wrong |
| Incomplete configuration is still written as if runnable | Tests contain guessed hosts, credentials, or IDs that only *look* executable |
| Integration tests enter normal `go test ./...` by default | Missing build tags increase CI compile time or even fail in environments without the right dependencies |
| Production protection is too weak | Mis-set environment variables cause tests to hit production services |
| Timeout, retry, and failure-path rules are too loose | Tests hang, retry forever, or only prove success but never prove that failure modes behave correctly |
| A run that verified nothing counts as a pass | Every test skips, or Go returns a cached result, and CI still passes |
| Output is not a real deliverable | A few code snippets exist, but no one knows the prerequisites, degradation reason, missing inputs, or exact reproduction command |

The design goal of `api-integration-test` is to decide first whether the task should be done, to what degree it can be done, and whether doing it is safe, before deciding what test code should be generated.

## 3. Comparison with Common Alternatives

Before looking at the details, it helps to compare the skill with a few common alternatives:

| Dimension | `api-integration-test` skill | Asking a model to "write an integration test" | Treating integration tests like ordinary unit tests |
|-----------|------------------------------|-----------------------------------------------|----------------------------------------------------|
| Scope recognition | Strong | Weak | Weak |
| Configuration completeness checks | Strong | Weak | Weak |
| Production safety protection | Strong | Weak | Weak |
| Build-tag isolation | Strong | Weak | Weak |
| Real-config executability | Strong | Medium | Weak |
| Auditability of output | Strong | Weak | Weak |
| Timeout / retry discipline | Strong | Medium | Weak |
| CI integration friendliness | Strong | Medium | Weak |

The skill does not replace general testing ability. It turns "real integration tests against internal APIs" from a vague request into a controlled workflow that can be safely adopted.

## 4. Core Design Rationale

### 4.1 Scope Validation Comes Before Test Authoring

The skill has seven Mandatory Gates. They run in a fixed order, and a failure in any of them blocks every later step. The first one is Scope Validation. It requires the task to be classified before any test code is written.

This matters because many testing requests sound similar on the surface but require fundamentally different handling:

- Internal HTTP / gRPC API integration tests: in scope for this skill
- Pure unit tests: should be redirected to `unit-test`
- Third-party vendor API tests: should be redirected to `thirdparty-api-integration-test`
- Browser end-to-end journeys: not part of this workflow at all

If this step is skipped, every later best practice may be applied to the wrong problem. `Eval 2` in the March 2026 evaluation shows why this matters: with-skill correctly identified the GitHub API as a third-party case and named the right skill for it, but still went on to write the tests.

The report traced this to wording that did not force a stop. Today the gate is a hard stop: when a target is out of scope, the skill outputs only the scope verdict, the recommended skill or approach, and the reason. It writes no test code and enters none of the later gates. The evaluation has not been repeated with this wording, so its effect has not been measured.

### 4.2 Go Version Is Its Own Gate

The second Mandatory Gate is the Go Version Gate. It requires reading `go.mod` and adapting the test implementation to the actual Go version.

This gate is not about showing off modern Go features. It is about making sure the generated test style really fits the project. For example:

- `t.Setenv` requires Go 1.17+
- before Go 1.22, range-variable closure capture still needs explicit care
- `t.Chdir` requires Go 1.24+; older versions use `os.Chdir` with `t.Cleanup`
- `t.Parallel()` combined with `t.Setenv` or `t.Chdir` panics on **every** Go version (process-wide state) — never mix them; there is no release where it became safe

Without this step, the generated code may look idiomatic in isolation but still be mismatched to the target repository or subtly unsafe in test behavior. If `go.mod` is not found, the skill states that the Go version is unknown and uses the most conservative patterns.

### 4.3 Configuration Completeness Matters More Than "Just Write Something"

The third Mandatory Gate is Configuration Completeness. It splits the outcome into three levels:

- `Full`
- `Scaffold`
- `Blocked`

This is one of the most important design choices in the skill, because one of the biggest integration-test failures is **writing something that looks runnable when the necessary config is not actually known**.

The skill refuses to do that:

- if configuration is complete, generate full tests;
- if some inputs are missing, generate a scaffold with `t.Skip(...)` and `// TODO:` markers;
- if critical inputs are unknown, for example the service address or the scope of the test, stop and output only the variable checklist, an example command, setup instructions, and the reason for stopping.

This has three practical benefits:

- it avoids guessed endpoints, credentials, or test identifiers,
- it makes missing prerequisites explicit,
- it keeps the generated artifact aligned with its true execution status.

The skill would rather produce an honest scaffold than a fake-complete test that cannot really run.

A scaffold has one restriction. Its tests skip, and `go test` reports a run in which every test skipped as successful. Scaffold tests therefore stay out of the official CI gate, for example behind a separate build tag, until the missing values are filled in. After that, a missing required variable is no longer a reason to skip: if the run was requested, the test fails (see 4.13).

### 4.4 Execution Mode Is Selected Up Front

The fourth Mandatory Gate is Execution Mode. It automatically classifies the task into `Smoke`, `Standard`, or `Comprehensive`.

This aligns test depth with scenario risk:

| Mode | Typical use | Timeout and retries | Design purpose |
|------|-------------|---------------------|----------------|
| `Smoke` | Connectivity checks, first-time environment validation, one read-only endpoint | 5s, no retry | Answer "does this path work at all?" |
| `Standard` | Most normal internal API integration tests | 15s, at most 1 retry | Balance success-path, failure-path, and business-level assertions |
| `Comprehensive` | Broad coverage, migration validation, high-risk APIs | 30s, at most 2 retries | Add concurrency, large payloads, pagination, rate limiting, and fuller path coverage |

If the user asks for a specific mode, that choice takes priority over the automatic one.

Without mode selection, the workflow usually distorts in one of two ways:

- simple checks become too heavy to use,
- risky APIs are reduced to a shallow "200 OK" smoke check.

### 4.5 Production Safety Must Be a Hard Gate

The fifth Mandatory Gate is Production Safety. It does not trust the `ENV` label alone, because an endpoint can point at production while `ENV=dev`. It requires:

- a target that is not production. The run is refused when `ENV` is `prod` / `production`, or when the host in the base URL looks like production,
- explicit opt-in through `INTEGRATION_ALLOW_PROD=1` to lift that refusal, and then only for read-only tests,
- a dedicated test tenant that is listed in `TEST_TENANT_ALLOWLIST`. Without that list the run is refused,
- an additional explicit gate, `INTEGRATION_ALLOW_DESTRUCTIVE=1`, for destructive operations, together with a `NONPROD_HOST_ALLOWLIST` that names the test hosts. No combination of flags allows destructive operations against production.

Once the run has been requested, a refusal fails the test with `t.Fatalf` before any call is made; it does not skip the test quietly. Only a destructive test that has not been enabled is skipped (see 4.13).

A simpler check would miss several cases. The rules are written with them in mind:

- `url.Parse` accepts `api.production.internal` without an error and returns an empty host. The base URL must therefore be an absolute `http(s)` URL with a host, and anything else is treated as production.
- A real production tenant can be named `acme-main`, which a list of forbidden words would not catch. The tenant check therefore accepts only the exact IDs on its list.
- A production host can be named `api.company.com`. If `NONPROD_HOST_ALLOWLIST` is not set, the skill can only search the host name for `prod`, `production`, or `live`, and this host would pass. That is why the skill prefers the list: once it is set, every host that is not on it is treated as production. Destructive operations require it.

This is the strongest safety layer in the skill. The evaluation report also identifies a production gate as a skill-only capability: with-skill was correct in all three scenarios, while without-skill missed it in all three. The evaluation measured an earlier form of the gate, which checked only `ENV` and skipped the test. The current checks are verified by the skill's own tests, which compile the documented helper functions and run them under many environment settings.

The problem it solves is direct and serious: many integration tests can become production incidents if a gate variable is accidentally enabled. Without this layer, a "test" may become a real write path into production.

And the protection is not a single check. It is defense in depth:

- one gate controls whether integration tests are allowed to run at all,
- another gate ensures that even when running is allowed, production is still blocked by default,
- a third gate keeps destructive operations disabled until they are enabled separately, even outside production.

That is why the evaluation report treats it as a safety-critical dimension.

Tests that create and delete their own data go through the destructive gate as well. Their cleanup must report a failure instead of ignoring it, because leftover data eventually breaks the test environment.

### 4.6 Build-Tag Isolation Is Not a Minor Detail

The skill requires every integration test file to include:

- `//go:build integration`
- `// +build integration`

These two lines may look like a small file-header detail, but they are a major design feature.

The evaluation report shows that without-skill missed them in all three scenarios. The consequences are concrete:

- `go test ./...` still compiles the integration test files,
- CI compile time increases,
- environments without the right integration dependencies may fail before tests even reach the skip path.

So build-tag isolation is not "slightly better style." It is an explicit declaration in code that **this test is not part of the default test path and must be deliberately enabled.**

### 4.7 The Skill Insists on Real Transport Paths vs. Mocking the Core Client

The skill explicitly rejects "integration tests" that mock out the client or transport being integrated against. Once the real `http.Client` or gRPC connection is replaced with a fake, the task has effectively turned back into a unit test.

The design principle here is: **the value of an integration test is to validate the real transport path, real config resolution, and real protocol contract, not merely a business function's return value.**

That is why the skill requires:

- a real client instance that talks to a deployed endpoint, or to the real handler with its real dependencies behind `httptest.Server`,
- request construction through production code paths,
- both protocol-level and business-level assertions.

Using `httptest` does not settle the question by itself. What decides is what sits behind the server:

| Layer | Behind the server | Integration test? | Build tag |
|-------|-------------------|-------------------|-----------|
| Adapter / component test | A stub handler written in the test | No, it is a unit test and belongs in `unit-test` | None |
| In-process integration test | The real handler with real dependencies | Yes | `//go:build integration` |
| System integration test | A separately deployed endpoint | Yes | `//go:build integration` |

This gives the skill a clear separation from pseudo-integration tests that only imitate the shape of integration.

### 4.8 Timeouts and Retries Are Strictly Bounded

The skill is very explicit about `context.WithTimeout`, bounded retry policy, and checking `ctx.Done()`.

The goal is not "make the test more persistent." It is "make the test more stable without hiding real failures."

If retries and timeouts are left loose, common failures include:

- infinite retries that mask the actual defect,
- hanging tests where it is unclear whether the service is stuck or the test is,
- use of convenience helpers like `http.Post` / `http.Get` that do not accept context and make cancellation behavior opaque.

`Eval 3` in the evaluation report illustrates this clearly: without-skill used `http.Post` directly and lost unified timeout control; with-skill preserved consistent context-based timeouts.

By default the skill does not retry at all, and each execution mode sets an upper limit (see 4.4). Only transient failures are retried: a per-call timeout, or a response with status 429, 502, 503, or 504. Errors such as 400, 401, 403, 404, and 409 are never retried, because they are not transient.

Whether a timeout may be retried cannot be decided from the error alone, because the error does not say whose deadline expired. In Go, a per-call timeout from `http.Client.Timeout` or from a dialer also matches `context.DeadlineExceeded`. A classifier that tests for that error first would refuse to retry every timeout, including the per-call ones that are the main reason to retry. The skill's classifier therefore takes the caller's `ctx` and first checks whether the caller's own time is used up or the call was cancelled.

### 4.9 The Skill Requires Both Protocol-Level and Business-Level Assertions

`api-integration-test` is not satisfied with `HTTP 200` or `require.NoError` alone. It requires both:

- protocol-level contract checks: status codes, gRPC codes, required response fields;
- business-level invariants: identity mapping, state transitions, numeric constraints, and similar semantics.

This matters because one of the most common distortions in API integration testing is: "the request succeeded, therefore the test passed." But a successful request does not prove that the returned data or behavior is semantically correct.

The value of this design is that it upgrades the goal from simple connectivity to contract-and-semantics verification. The March 2026 evaluation found no difference on this point: without-skill also wrote both kinds of assertions in all three scenarios.

`Smoke` mode is the exception: it checks only connectivity, the status, and that the response is not empty. For an expected failure, the test must assert the specific status or error code, not only `require.Error`. Values that change on every call, such as timestamps and request IDs, are not compared.

### 4.10 Structured Output

The skill explicitly requires the shared Output Contract to be loaded when reporting results. The contract asks for these fields:

- Execution Mode
- Integration Target
- Degradation Level
- Gate Variables and required environment variables, each marked as set or missing
- Exact Commands
- Timeout / Retry Policy
- Result Summary
- Failure Classification, if a test failed: one of config, auth, network, timeout, contract, business assertion, or test pollution, with the evidence and a suggested fix
- Missing Prerequisites, if there are any
- Quality Scorecard verdict, whenever test code was written or reviewed

This solves a very practical problem: many teams may get test code, but still have no idea:

- which environment variables it depends on,
- whether the result is full or scaffold-only,
- whether anything actually ran,
- why something was skipped,
- what exact command should be used to reproduce it.

The scorecard sorts its checks into Critical, Standard, and Hygiene. A single failed Critical check, such as a missing production gate or an unbounded retry loop, fails the whole result. The report must name each failed check and what would fix it. Otherwise a reviewer would know that something failed, but not what.

The purpose of structured output is to turn "some test code" into an actual testing deliverable. That is why the evaluation report treats Output Contract as a skill-only differentiator.

### 4.11 Degradation Exists vs. a Binary "Can Write / Cannot Write"

The skill does not reduce the world to "full success" or "total failure." It deliberately supports `Full / Scaffold / Blocked`.

This is a mature design choice because real projects often start from partial information. If the model is given only two outcomes, it tends to fall into one of two bad behaviors:

- writing a fake-complete test when key information is missing,
- stopping entirely at the first missing input and producing nothing useful.

The degradation model allows a third path: an honest, intermediate artifact that can still be completed later. In practice, that is much more valuable than a polished output built on guesses.

### 4.12 CI Integration Comes Last, Not First

The skill does not begin with GitHub Actions or Make targets. It first defines scope, safety, configuration requirements, and execution constraints, and only then talks about CI integration.

That ordering reflects a strong design choice: **make sure the test itself is correctly defined before deciding how to wire it into CI.**

Otherwise it is easy to invert the whole process:

- the CI step exists,
- the test appears to run,
- but the test still lacks build tags, prod safety, or explicit gate variables.

Seen this way, CI is an amplifier. The earlier safety and boundary decisions are the foundation.

When the CI step is added, the skill first looks for an existing integration target in the project's Makefile and uses it instead of adding another one. The target that the skill itself provides is named `test-api-integration`, the name that `go-makefile-writer` and `go-ci-workflow` also use. Calling this target counts as requesting the run, so the target sets `INTERNAL_API_INTEGRATION=1` itself. The test environment, such as `API_BASE_URL` and the tenant, always comes from the caller and never from the Makefile. Destructive tests and scaffold tests run in separate jobs, so that their skips cannot make the main job pass.

### 4.13 A Requested Run That Is Misconfigured Must Fail, Not Skip

`go test` exits 0 when every test skips. If a configuration problem only caused a skip, a CI job that has lost its configuration, or that points at the wrong place, would pass without checking anything. The skill therefore separates a run that was not requested from a run that was requested but is misconfigured or dangerous:

| Situation | Result | Reason |
|-----------|--------|--------|
| `INTERNAL_API_INTEGRATION` is not `1` | `t.Skip` | The run was not requested |
| Requested, but a required variable is missing | `t.Fatalf` | A skip would hide the configuration error |
| Requested, but the target is production and `INTEGRATION_ALLOW_PROD=1` is not set | `t.Fatalf` | A dangerous mistake must be visible, and it is refused before any call |
| Destructive test without `INTEGRATION_ALLOW_DESTRUCTIVE=1` | `t.Skip` | It has to be enabled separately, in its own CI job |
| Scaffold test | `t.Skip` + `// TODO` | It is unfinished by design and stays out of the official gate |

The message must also say which variable to set. The skill lists `missing configuration` as a bad message, because the reader cannot tell which variable is meant.

### 4.14 A Run Counts as a Pass Only If It Verified Something

The sixth Mandatory Gate is Execution Integrity: the skill must never claim that tests were executed when they were not. If nothing ran, the report says `Not run`, gives the reason, and shows the exact command to reproduce the run.

Exit status 0 is not enough evidence. `go test` also exits 0 when:

- every test skipped, or `-run` matched no test,
- the result came from the cache. Go's cache does not take the external service into account, so a `(cached)` line means that the service was not contacted,
- a test with subtests is reported as passed although all of its subtests skipped, because Go still prints `--- PASS` for the parent.

Every real run therefore passes `-count=1`. The skill's runner, `scripts/run_integration.sh`, also reads the test output. It reports success only when a test whose name contains `Integration` has really passed; if that test has subtests, at least one innermost subtest must have passed. The exit codes separate the cases:

| Exit code | Meaning |
|-----------|---------|
| `2` | Usage error, a missing or malformed env file, or a variable or argument that the runner refuses (see 4.15) |
| `3` | `INTERNAL_API_INTEGRATION` is missing or is not exactly `1` |
| `4` | `go test` exited 0, but no integration test passed |
| other | The exit status of `go test` itself |

The report must describe `3` and `4` as not run. `thirdparty-api-integration-test` uses `2`, `3`, and `4` in the same way, so a CI step can handle them alike for both runners. There, `3` also covers other missing safety variables and a refused production target, and an additional code, `5`, reports that a credential value appeared in the output. The `test-api-integration` Make target applies the same check to the test output, and a test makes sure that the two copies stay identical.

### 4.15 The Runner Reads the Env File as Data and Limits What It May Set

A run needs several variables at once. The skill puts them into an env file that is not committed and passes this file to the runner, instead of writing `VAR=1 … go test …` on one line. There are two practical reasons: only the runner and the bare command `make test-api-integration` are approved automatically, and variables exported in one Bash call are not available in the next one. The runner belongs to the skill, so it is always called through `${CLAUDE_SKILL_DIR}`; a bare `scripts/` path would point into the target repository.

The runner parses the file as `KEY=VALUE` lines and never loads it with `source`. The file holds tenant IDs and possibly tokens, and `source` would execute any shell code hidden in it. Parsing alone is not enough, however. With `GOFLAGS=-exec=<script>` in the file, Go runs that script instead of the test binary, and a failing test is reported as passed. The runner therefore refuses:

- variables that can change which program runs or how it is built, such as `GOFLAGS`, `GOENV`, `CGO_*`, `PATH`, and `HOME`. Go's own variables are recognized by the pattern of their names, because a hand-written list had missed `GOENV`,
- every extra argument except test selection, a timeout between 1 second and 1 hour, and a few switches such as `-v` and `-race`.

The runner has to check the arguments itself, because its permission entry approves any arguments. These checks cover only runs that go through the runner. The skill therefore approves only one other command automatically, the bare `make test-api-integration`. A permission pattern cannot exclude a single flag: if `go test` were approved, `go test -exec=<program>` could run any program without a question and without the runner's checks. A direct `go test`, `go vet`, or `go build` command asks for permission first, and so does `make` with anything added to the command line.

### 4.16 References Are Loaded Only When They Are Needed

The seventh Mandatory Gate decides which reference files to load. The configuration gate and the Output Contract are always loaded. The checklists, the HTTP / gRPC patterns, and the advanced patterns are loaded only when the task needs them.

The March 2026 evaluation noted that an ordinary HTTP test loaded every reference, because `internal-api-patterns.md` is needed for any HTTP test, and it recommended trimming that file. Today the patterns for adapter tests, test data, and CI are in a separate file, `advanced-patterns.md`, which an ordinary HTTP test does not load.

## 5. Problems This Design Addresses

Cross-referencing `SKILL.md`, the runner, and the evaluation report, the skill mainly addresses the following engineering problems:

| Problem | Corresponding design | Practical effect |
|---------|----------------------|------------------|
| Wrong test-type classification | Scope Validation Gate | Distinguishes internal APIs, third-party APIs, and unit-test scenarios |
| Generated test style does not fit project Go version | Go Version Gate | Avoids patterns that are invalid or unsafe for the target Go version |
| Incomplete configuration presented as runnable | Configuration Completeness Gate + degradation levels | Keeps output aligned with true executability |
| Integration tests leak into default test runs | Build-tag isolation | Prevents ordinary `go test ./...` from compiling and triggering them |
| Tests accidentally hit production | Production Safety Gate | Checks the host and the tenant as well as `ENV`, blocks production by default, and forbids destructive operations there |
| A misconfigured or skipped run looks like a pass | Fail instead of skip + Execution Integrity Gate + runner exit codes | A pass means that an integration test really passed |
| An env file or an extra argument makes Go run another program | Refused variables + argument allowlist in the runner | The result comes from the real test binary |
| Timeout / retry behavior is uncontrolled | `context.WithTimeout` + bounded retry rules | Improves stability without masking real defects |
| Tests only prove "it responds," not "it is correct" | Protocol-level + business-level assertions | Brings tests closer to real contract verification |
| Outputs are not reusable or auditable | Output Contract | Makes prerequisites, result state, gaps, and reproduction commands explicit |

The March 2026 evaluation supports part of this design: for build-tag isolation, Production Safety Gate, and Output Contract, with-skill was `3/3` and without-skill was `0/3`. So the value is not merely "more complete test code." It is **turning integration testing into a safer, clearer, and more maintainable delivery artifact.**

That evaluation measured an earlier version of the skill, so it says nothing about the host and tenant checks, the rule that a misconfigured run must fail, or the runner. Those are verified by the skill's own tests, which do not only search for keywords: they also execute the helper functions, the runner, the Make target, and the retry classifier. Most of these tests need Go and are skipped on a machine without it. The runner's rule for what counts as a pass and its timeout limit are also tested without Go, with recorded `go test` output.

The test suite also contains a grader for model answers. It runs the test that a model wrote under several environment settings, because an answer can describe every gate correctly and still contain a test that skips on missing configuration. So far the grader has been checked only with hand-written good and bad examples, not with the answers of a live model.

## 6. Key Highlights

### 6.1 It Asks "Should This Test Be Written?" Before "How Should It Be Written?"

This is the skill's most important strength. Scope validation comes first, which is intended to prevent effort from being invested in the wrong test category. In the March 2026 evaluation, with-skill recognized a third-party API that without-skill did not, but it still wrote the tests. The gate is now worded as a hard stop, and that wording has not been evaluated yet.

### 6.2 Its Safety Gates Are Unusually Strong

Production Safety Gate, destructive-operation gating, and build-tag isolation work together to make the skill much safer than the baseline in terms of preventing accidental production impact. The production gate checks the actual host and tenant, not only the `ENV` label. A URL without a host is treated as production, and a missing tenant allowlist stops the run.

### 6.3 It Handles Incomplete Information Honestly

The `Full / Scaffold / Blocked` model is extremely practical. It avoids both extremes: stopping immediately whenever data is missing, and pretending everything is fine when it is not.

### 6.4 The Goal Is Not Just to Run Tests, but to Make Them Diagnosable

Output Contract, Exact Commands, Timeout / Retry Policy, and the Quality Scorecard all show that the skill is not merely trying to generate a test file. It is trying to generate something the team can run, skip, diagnose, and audit.

### 6.5 Its Biggest Advantages Appear Exactly Where the Baseline Is Weakest

The evaluation report shows that most of the skill's unique value appears in the places the baseline most often misses:

- build tags,
- production safety,
- scope recognition,
- structured reporting.

So the skill does not win mainly by "knowing a bit more HTTP / gRPC." It wins by systematically controlling the delivery boundary of integration testing. The same report also shows where there was no difference: in all three scenarios the baseline also wrote an environment variable gate, both kinds of assertions, success and failure paths, and actionable skip messages.

### 6.6 It Does Not Accept a Run That Verified Nothing

A CI job in which every test skipped looks the same as a job that passed, because `go test` exits 0 in both cases. The skip rules, `-count=1`, the runner, and the Make target all deal with this problem, so that success is reported only when an integration test has really passed.

## 7. When to Use It — and When Not To

| Scenario | Suitable | Reason |
|----------|----------|--------|
| Writing integration tests against internal HTTP / gRPC APIs with real configuration | Yes | This is the core use case |
| Triage of failing internal API integration tests | Yes | A checklist sorts each failure into one of seven classes and names a first action; the report adds the evidence and a suggested fix |
| Introducing gated integration tests into CI | Yes | Build tags, environment gates, and structured reporting fit this workflow well |
| Pure unit tests | No | Redirect to `unit-test` |
| Testing a client against a stub server | No | This is an adapter test and belongs in `unit-test` |
| Third-party vendor API tests | No | Redirect to `thirdparty-api-integration-test` |
| Browser end-to-end flows | No | This is outside API integration-test scope |

## 8. Conclusion

The real strength of `api-integration-test` is not that it can write a request and an assertion. It is that it systematizes the parts of internal API integration testing that most often go wrong: validate scope first, confirm Go version and config state, choose the right execution mode, and then constrain the final artifact with production safety, build tags, timeout / retry rules, contract assertions, and structured reporting. Finally, it accepts a run as a pass only when an integration test has really passed.

From a design perspective, the skill is a strong example of production-grade integration-testing principles: **make sure the test type and runtime assumptions are correct before chasing coverage; set the safety boundary before allowing execution; make missing coverage explicit before calling the result "done"; and make sure a run verified something before counting it as a pass.** That is why it is especially well suited to real internal API environments rather than as a generic replacement for all testing work.

## 9. Document Maintenance

This document should be updated when:

- the Mandatory Gates, Skip vs Fail, Execution Modes, Test Taxonomy, Safety Rules, Execution Commands, or Output Contract in `skills/api-integration-test/SKILL.md` change,
- the configuration gate, output format, mode examples, quality checklists, retry classifier, or advanced patterns in `skills/api-integration-test/references/*.md` change,
- the refused variables, allowed arguments, success check, or exit codes in `skills/api-integration-test/scripts/run_integration.sh` change,
- key data in `evaluate/api-integration-test-skill-eval-report.md` or `evaluate/api-integration-test-skill-eval-report.zh-CN.md` that supports the claims here changes,
- the project's conventions for internal API integration tests, production protection, CI execution, gate environment variables, or the shared target name `test-api-integration` change.

Review quarterly; review immediately if the `api-integration-test` skill undergoes substantial refactoring.

## 10. Further Reading

- `skills/api-integration-test/SKILL.md`
- `skills/api-integration-test/references/common-integration-gate.md`
- `skills/api-integration-test/references/common-output-contract.md`
- `skills/api-integration-test/references/checklists.md`
- `skills/api-integration-test/references/internal-api-patterns.md`
- `skills/api-integration-test/references/advanced-patterns.md`
- `skills/api-integration-test/scripts/run_integration.sh`
- `skills/api-integration-test/scripts/tests/COVERAGE.md`
- `evaluate/api-integration-test-skill-eval-report.md`
- `evaluate/api-integration-test-skill-eval-report.zh-CN.md`
