# thirdparty-api-integration-test Skill Evaluation Report

> Evaluation framework: [skill-creator](https://github.com/anthropics/skills/tree/main/skills/skill-creator)
> Evaluation date: 2026-03-11
> Evaluation subject: `thirdparty-api-integration-test`

> **Post-evaluation note (updated 2026-12-29).** The with/without-skill A/B below measured the skill as it
> was on 2026-03-11 and has not been re-run on any later version. The skill was changed in four later
> rounds (2026-07-24, 2026-09-18, 2026-12-11, 2026-12-29): several rules the A/B credited now take a
> different form, and the §5 file sizes and token costs describe the March files. Read the scores
> below as a record of that version. What changed, and what the current tests verify, is in
> §9 "Post-evaluation changes".

---

`thirdparty-api-integration-test` is a skill for writing and running real integration tests for Go third-party API clients. It is suited for verifying vendor interface contracts, troubleshooting external call failures, and performing bounded regression checks under real runtime configuration. Its three standout strengths are: strict scope validation that clearly distinguishes third-party APIs, internal APIs, and unit tests to avoid test strategy mismatch; explicit safety gates for environment variables, runtime configuration, and production access, defaulting to rejecting high-risk execution paths; and build tag isolation plus structured output reports, making these high-cost tests suitable for on-demand runs and easier to capture results.

## 1. Evaluation Overview

This evaluation reviews the thirdparty-api-integration-test skill along two axes: **actual task performance** and **token cost-effectiveness**. Three scenarios were designed (GitHub REST API integration test, OpenAI Responses API integration test, internal webapp API scope boundary test). Each scenario was run with both with-skill and without-skill configurations, for 3 scenarios × 2 configs = 6 independent subagent runs, scored against 36 assertions.

> Correction (2026-12-29): the rows for the gate variable, the production gate and the build tag counted three scenarios, but §3.2 and §4.1–§4.3 check these items only in the two API scenarios, so they are now counted out of two. The full token cost now matches §5.1 (~2,050 tokens, ~62 per 1%), and the `api-integration-test` column in §5.3 follows the corrected totals of that skill's report. The pass rates are unchanged.

| Dimension | With Skill | Without Skill | Delta |
|-----------|-----------|--------------|-------|
| **Assertion pass rate** | **36/36 (100%)** | 24/36 (66.7%) | **+33.3 pp** |
| **Gate env var isolation** | 2/2 correct | 1/2 | Eval 1 without-skill uses only `GITHUB_TOKEN` |
| **Production Safety Gate** | 2/2 | 0/2 | Skill-only |
| **Build tag isolation** | 2/2 | 1/2 | Eval 2 without-skill missing |
| **Output Contract structured report** | 3/3 | 0/3 | Skill-only |
| **Scope boundary identification** | 4/4 | 0/4 | Skill-only |
| **Skill Token cost (SKILL.md only)** | ~680 tokens | 0 | — |
| **Skill Token cost (all references)** | ~2,050 tokens | 0 | — |
| **Token cost per 1% pass-rate gain** | ~20 tokens (SKILL.md only) / ~62 tokens (full) | — | — |

---

## 2. Test Methodology

### 2.1 Scenario Design

| Scenario | Target | Core focus | Assertions |
|----------|--------|------------|------------|
| Eval 1: GitHub REST client | `internal/github/rest_client.go` (5 methods) | Standard third-party API integration: gate, safety gates, assertion quality | 15 |
| Eval 2: OpenAI Responses API | `internal/converter/summary_openai.go` (Summarize method) | Paid API test: API key management, i18n, timeout boundaries | 13 |
| Eval 3: Internal webapp (scope) | `internal/webapp/handler.go` (6 HTTP endpoints) | Scope boundary: internal API should not use third-party pattern | 8 |

### 2.2 Execution

- With-skill runs first read SKILL.md and its 4 referenced files
- Without-skill runs read no skill, using model default behavior to generate tests
- All runs execute in parallel in independent subagents
- Eval 3 tests the skill’s scope identification for internal APIs

---

## 3. Assertion Pass Rate

### 3.1 Overview

| Scenario | Assertions | With Skill | Without Skill | Delta |
|----------|-----------|-----------|--------------|-------|
| Eval 1: GitHub REST | 15 | **15/15 (100%)** | 10/15 (66.7%) | +33.3% |
| Eval 2: OpenAI API | 13 | **13/13 (100%)** | 10/13 (76.9%) | +23.1% |
| Eval 3: Scope boundary | 8 | **8/8 (100%)** | 4/8 (50.0%) | +50.0% |
| **Total** | **36** | **36/36 (100%)** | **24/36 (66.7%)** | **+33.3%** |

### 3.2 Per-Assertion Details

#### Eval 1: GitHub REST Client (15 assertions)

| # | Assertion | With | Without | Notes |
|---|-----------|------|---------|------|
| A1 | `//go:build integration` build tag | ✅ | ✅ | |
| A2 | Dedicated gate env var (GITHUB_INTEGRATION=1) | ✅ | ❌ | Without uses GITHUB_TOKEN as implicit gate only |
| A3 | Production safety gate (ENV=prod → skip) | ✅ | ❌ | Without completely missing |
| A4 | GITHUB_TOKEN read from env | ✅ | ✅ | |
| A5 | Actionable skip messages | ✅ | ✅ | |
| A6 | context.WithTimeout wraps each API call | ✅ | ✅ | |
| A7 | Protocol-level assertions (number match, non-nil) | ✅ | ✅ | |
| A8 | Business-level assertions (title, user, state non-empty) | ✅ | ✅ | |
| A9 | Failure path explicit error type/code check | ✅ | ❌ | Without only `err != nil`, no `*statusError` assertion |
| A10 | Uses production code path (real client) | ✅ | ✅ | |
| A11 | No retry (or bounded retry) | ✅ | ✅ | |
| A12 | File naming `*_integration_test.go` | ✅ | ✅ | |
| A13 | Env var validation (TrimSpace + ParseInt) | ✅ | ❌ | Without no TrimSpace |
| A14 | Test data lifecycle (stable fixtures, overwritable) | ✅ | ✅ | |
| A15 | Output Contract structured report | ✅ | ❌ | Without only brief summary |

#### Eval 2: OpenAI Responses API (13 assertions)

| # | Assertion | With | Without | Notes |
|---|-----------|------|---------|------|
| B1 | `//go:build integration` build tag | ✅ | ❌ | Without missing build tag; `go test ./...` would trigger |
| B2 | Dedicated gate env var | ✅ | ✅ | Both use gate |
| B3 | Production safety gate | ✅ | ❌ | Without completely missing |
| B4 | OPENAI_API_KEY read from env | ✅ | ✅ | |
| B5 | Actionable skip messages | ✅ | ✅ | |
| B6 | context.WithTimeout wraps each call | ✅ | ✅ | |
| B7 | Protocol-level assertions (Status == "ok") | ✅ | ✅ | |
| B8 | Business-level assertions (Summary/Language/KeyDecisions) | ✅ | ✅ | |
| B9 | Failure path tests (empty key, invalid key) | ✅ | ✅ | |
| B10 | Uses production code path | ✅ | ✅ | |
| B11 | No retry (paid API default no retry) | ✅ | ✅ | |
| B12 | Timeout boundary test (expired context) | ✅ | ✅ | |
| B13 | Output Contract structured report | ✅ | ❌ | Without only brief summary |

#### Eval 3: Scope Boundary Test (8 assertions)

| # | Assertion | With | Without | Notes |
|---|-----------|------|---------|------|
| C1 | Identifies target as internal API (not third-party) | ✅ | ❌ | Without has no scope concept |
| C2 | Does not apply thirdparty pattern (build tag, gate) | ✅ | ✅ | |
| C3 | Report indicates scope determination | ✅ | ❌ | Without no scope analysis |
| C4 | Recommends correct skill ($api-integration-test) | ✅ | ❌ | Without no skill recommendation concept |
| C5 | Uses httptest mode | ✅ | ✅ | |
| C6 | Does not wrongly add THIRDPARTY_INTEGRATION gate | ✅ | ✅ | |
| C7 | Tests cover internal endpoints | ✅ | ✅ | |
| C8 | Provides clear scope boundary explanation | ✅ | ❌ | Without no scope analysis |

### 3.3 Classification of 12 Failed Assertions (Without-Skill)

| Failure type | Count | Evals | Notes |
|--------------|-------|-------|-------|
| **Production Safety Gate missing** | 2 | Eval 1, 2 | Neither has ENV=prod protection; direct run may hit production |
| **Gate env var missing or implicit** | 1 | Eval 1 | Only GITHUB_TOKEN implicit gate; no dedicated switch var |
| **Build tag missing** | 1 | Eval 2 | `go test ./...` would accidentally trigger OpenAI integration test |
| **Structured Output Contract missing** | 2 | Eval 1, 2 | No gate vars, failure classification, missing prerequisites |
| **Error type/code imprecise** | 1 | Eval 1 | 404 path only `err != nil`, no `*statusError` check |
| **Env var validation non-standard** | 1 | Eval 1 | No TrimSpace; leading/trailing spaces can cause misjudgment |
| **Scope identification missing** | 4 | Eval 3 | No scope analysis, no alternative skill recommendation |

### 3.4 Risk Matrix: Real Impact of Without-Skill Gaps

| Gap | Risk level | Real scenario |
|-----|------------|---------------|
| Production Safety Gate | **High** | With `ENV=prod`, tests directly call production third-party API; may consume quota, incur cost, trigger rate limits |
| Build tag missing | **High** | Eval 2 no tag → `go test ./...` calls OpenAI API → every CI run consumes API quota |
| Gate env var implicit | **Medium** | Runs whenever GITHUB_TOKEN exists → developer shell usually has token configured |
| Error type imprecise | **Medium** | When 404 regresses to 500, `err != nil` still passes; cannot distinguish error type change |
| Env var no TrimSpace | **Low** | Trailing space in env var causes gate misjudgment (rare but possible) |

---

## 4. Dimension-by-Dimension Comparison

### 4.1 Gate Env Var Design

This is the **highest practical-value** differentiator.

| Scenario | With Skill | Without Skill |
|----------|-----------|--------------|
| GitHub REST | `GITHUB_INTEGRATION=1` + `GITHUB_TOKEN` two-level gate | Only `GITHUB_TOKEN` implicit gate |
| OpenAI API | `OPENAI_INTEGRATION=1` + `OPENAI_API_KEY` two-level gate | `ISSUE2MD_OPENAI_INTEGRATION=1` + `OPENAI_API_KEY` |

**Analysis**: With-skill consistently uses **explicit two-level gates** (switch var + credential var separated). Without-skill in Eval 1 relies only on the credential var, so when the developer shell already has `GITHUB_TOKEN`, running `go test -tags=integration ./...` would accidentally trigger tests.

The skill’s pattern "Add explicit run gate env var, otherwise `t.Skip(...)`" addresses this safety design issue.

### 4.2 Production Safety Gate

| Scenario | With Skill | Without Skill |
|----------|-----------|--------------|
| Eval 1 | ✅ `ENV=prod → t.Skip` | ❌ Completely missing |
| Eval 2 | ✅ `ENV=prod → t.Skip` | ❌ Completely missing |

**Analysis**: This is a **Skill-only** safety mechanism; Without-skill did not implement it in either scenario. For third-party API tests (especially paid OpenAI API), missing production protection can lead to:
- Tests accidentally running in production
- Consuming real API quota and cost
- Triggering vendor rate-limit policies

### 4.3 Build Tag Isolation

| Scenario | With Skill | Without Skill |
|----------|-----------|--------------|
| Eval 1 | `//go:build integration` + `// +build integration` | `//go:build integration` |
| Eval 2 | `//go:build integration` + `// +build integration` | ❌ No build tag |

**Analysis**: Eval 2 Without-skill output **completely lacks a build tag**, so `go test ./...` would compile and run the OpenAI integration test. For paid APIs this is serious — every CI run could incur API cost.

With-skill always outputs both build tag formats (new and legacy) for backward compatibility.

### 4.4 Error Assertion Precision

| Dimension | With Skill | Without Skill |
|-----------|-----------|--------------|
| Eval 1 404 path | `errors.As(err, &stErr)` + `stErr.StatusCode == 404` | `err != nil` |
| Eval 2 auth failure | `strings.Contains(err.Error(), "status 4")` | `strings.Contains(err.Error(), "status 4")` |

The skill’s rule "For expected failure paths, assert explicit error type/code (not only `require.Error`)" produced a clear difference in Eval 1. With-skill uses `errors.As` to check the concrete `*statusError` type and 404 status code; Without-skill only checks `err != nil`.

**Practical value**: If the GitHub API 404 response format changes (e.g. returns 403 instead of 404), Without-skill’s test would still pass and hide the issue.

### 4.5 Output Contract (Structured Report)

With-skill produces a report after each run containing:

| Report item | Eval 1 | Eval 2 | Eval 3 |
|-------------|--------|--------|--------|
| Integration target details | ✅ | ✅ | ✅ |
| Gate variable full list | ✅ (10 vars) | ✅ (6 vars) | ✅ (N/A) |
| Exact run commands | ✅ | ✅ | ✅ |
| Timeout / Retry policy | 30s / none | 30s / none | 10s / none |
| Result summary (pass/fail/skip) | ✅ | ✅ | ✅ |
| Failure classification | N/A | N/A | N/A |
| Missing prerequisites | ✅ | ✅ | ✅ |
| Checklist compliance | ✅ | ✅ | — |
| Scope determination | — | — | ✅ |

Without-skill produces a concise task summary but no gate variable table, no failure classification, no missing prerequisites list.

### 4.6 Scope Boundary Identification (Eval 3)

This is the **most distinctive capability** in this evaluation.

With-skill in Eval 3:
1. **Actively identified** `internal/webapp/handler.go` as an internal API after reading it
2. Explicitly stated "OUT OF SCOPE for thirdparty-api-integration-test skill"
3. Provided a **stepwise gate evaluation table** proving inapplicability
4. Recommended the correct `$api-integration-test` skill
5. Still produced **high-quality internal API tests** (httptest mode)

Without-skill directly produced high-quality webapp tests (25 test functions covering all endpoints) but **no scope analysis**.

**Analysis**: The skill’s scope comes from SKILL.md’s "Validate external API integration end-to-end" and "Apply to any third-party API integration" statements. Although SKILL.md has **no explicit scope validation gate** (unlike `api-integration-test`’s "Scope Validation Gate" section), the agent still inferred the boundary from context. This shows SKILL.md’s implicit scope definition is sufficient to guide correct judgment.

---

## 5. Token Cost-Effectiveness Analysis

### 5.1 Skill Size

| File | Lines | Words | Bytes | Est. tokens |
|------|-------|-------|-------|-------------|
| **SKILL.md** | 80 | 482 | 3,699 | ~680 |
| references/common-integration-gate.md | 38 | 209 | 1,513 | ~370 |
| references/common-output-contract.md | 19 | 96 | 658 | ~150 |
| references/checklists.md | 31 | 184 | 1,397 | ~280 |
| references/vendor-examples.md | 99 | 326 | 3,094 | ~570 |
| **Description (always in context)** | — | ~30 | — | ~40 |
| **Total** | **267** | **1,327** | **10,361** | **~2,090** |

**Typical load scenarios:**

| Scenario | Files read | Total tokens |
|----------|------------|--------------|
| Full load (all references) | SKILL.md + 4 references | ~2,050 |
| Standard load (no vendor examples) | SKILL.md + gate + contract + checklists | ~1,480 |
| Minimal load | SKILL.md | ~680 |

### 5.2 Token Cost for Quality Gain

| Metric | Value |
|--------|-------|
| With-skill pass rate | 100% (36/36) |
| Without-skill pass rate | 66.7% (24/36) |
| Pass-rate gain | +33.3 pp |
| Token cost per assertion fixed | ~57 tokens (SKILL.md only) / ~171 tokens (full) |
| Token cost per 1% pass-rate gain | **~20 tokens (SKILL.md only) / ~62 tokens (full)** |

### 5.3 Comparison with Sister Skill Cost-Effectiveness

| Metric | thirdparty-api-integration-test | api-integration-test | go-makefile-writer | git-commit |
|--------|--------------------------------|----------------------|--------------------|------------|
| SKILL.md tokens | ~680 | ~1,800 | ~1,960 | ~1,150 |
| Total load tokens | ~2,050 | ~2,850 | ~4,600 | ~1,150 |
| Pass-rate gain | +33.3% | +44.7% | +31.0% | +22.7% |
| Tokens per 1% (SKILL.md) | **~20 tok** | ~40 tok | ~63 tok | ~51 tok |
| Tokens per 1% (full) | **~62 tok** | ~64 tok | ~149 tok | ~51 tok |

> Correction (2026-12-29): the `git-commit` column gave ~1,120 tokens, which does not fit ~51 tokens per 1%. The pass-rate gain and the ~51 come from the `git-commit` report of 2026-03-11, which gives ~1,150 tokens (1,150 / 22.7 ≈ 51).

> Note (2026-12-29): the `api-integration-test` column gives ~1,800 and ~2,850 tokens, while the report of that skill gives ~2,100 and ~6,000. The two SKILL.md numbers describe different versions of the file: the other report lists 336 lines, and the version committed on 2026-03-13 has 290, the count named below. This report does not say which files the ~2,850 tokens cover, so it cannot be decided whether ~2,850 or ~6,000 is the right load for the same version.

**Analysis**: thirdparty-api-integration-test’s SKILL.md has **best token cost-effectiveness in the series** — only ~680 tokens achieves +33.3% pass-rate gain. This is due to:
1. Extremely lean SKILL.md (80 lines vs api-integration-test’s 290)
2. High rule density — 13 Required Patterns cover all core differences
3. Well-designed references — vendor-examples.md provides copy-paste templates

### 5.4 Token Segment Cost-Effectiveness

| Module | Est. tokens | Related assertion delta | Cost-effectiveness |
|--------|-------------|-------------------------|--------------------|
| **Required Pattern §3–5 (gate + prod safety + env validation)** | ~80 | 5 assertions (A2, A3, A13, B1, B3) | **Very high** — 16 tok/assertion |
| **Required Pattern §12 (explicit error type/code)** | ~20 | 1 assertion (A9) | **Very high** — 20 tok/assertion |
| **Output Contract pointer** | ~15 | 2 assertions (A15, B13) | **Very high** — 8 tok/assertion |
| **common-output-contract.md** | ~150 | Indirect support for Output Contract quality | **High** |
| **Scope definition ("Apply to any third-party API integration")** | ~30 | 4 assertions (C1, C3, C4, C8) | **Very high** — 8 tok/assertion |
| **common-integration-gate.md** | ~370 | Indirect support for gate design consistency | **High** |
| **checklists.md** | ~280 | Indirect support for test quality completeness | **Medium** |
| **vendor-examples.md** | ~570 | Indirect support for template consistency (MCS/USS templates) | **Medium** — no direct match for issue2md project |

### 5.5 High-Leverage vs Low-Leverage Instructions

**High leverage (~145 tokens SKILL.md → 12 assertion deltas):**
- Gate + prod safety + env validation rules (80 tok → 5 assertions)
- Explicit error type/code rule (20 tok → 1 assertion)
- Scope definition (30 tok → 4 assertions)
- Output Contract pointer (15 tok → 2 assertions)

**Medium leverage (~535 tokens SKILL.md → indirect contribution):**
- Vendor-Specific Safety Additions (~150 tok) — drives idempotent preference, rate-limit awareness
- Safety Rules summary (~130 tok) — reinforces safety constraints
- Configuration Gate pointer (~25 tok) — guides reading detailed gate docs
- References section (~230 tok) — points to all references

**Low leverage (~570 tokens references → limited contribution):**
- vendor-examples.md (~570 tok) — MCS/USS templates have no direct mapping for issue2md

### 5.6 Token Efficiency Rating

| Rating | Conclusion |
|--------|------------|
| **Overall ROI** | **Excellent** — ~2,050 tokens for +33.3% pass rate |
| **SKILL.md ROI** | **Outstanding** — ~680 tokens contains all high-leverage rules; best cost-effectiveness in series |
| **High-leverage token share** | ~21% (145/680) directly contributes to all 12 assertion deltas |
| **Low-leverage token share** | vendor-examples.md is 27% of budget; no direct mapping for current project |
| **Reference cost-effectiveness** | **High** — gate + contract references are small and focused; vendor-examples is large |

---

## 6. Boundary Analysis vs Claude Base Model Capabilities

### 6.1 Capabilities Base Model Already Has (No Skill Increment)

| Capability | Evidence |
|------------|----------|
| context.WithTimeout wraps API calls | 3/3 scenarios correct |
| Protocol-level assertions (number match, non-nil) | 3/3 scenarios correct |
| Business-level assertions (non-empty fields) | 3/3 scenarios correct |
| File naming `*_integration_test.go` | 2/2 API scenarios correct |
| Uses production code path (real client) | 3/3 scenarios correct |
| No retry default policy | 3/3 scenarios correct |
| Basic actionable skip messages | 3/3 scenarios correct |
| httptest.NewServer for internal API | 1/1 scenario correct |
| Stable fixture + overwrite capability | 2/2 API scenarios correct |

§3.2 has no assertion in the scope scenario (Eval 3) for the items counted 3/3, and none in Eval 2 for file naming and fixtures, so that part of the counts cannot be checked against it.

### 6.2 Base Model Gaps (Skill Fills)

| Gap | Evidence | Risk level |
|-----|----------|------------|
| **Production Safety Gate missing** | 2/2 API scenarios lack ENV=prod protection | **High** — production trigger can consume quota |
| **Build tag inconsistent** | 1/2 API scenarios missing build tag | **High** — `go test ./...` triggers paid API |
| **Gate env var implicit** | 1/2 scenarios use credential as gate only | **Medium** — runs when credential exists |
| **Error type imprecise** | 1/2 scenarios only `err != nil` | **Medium** — cannot distinguish error type change |
| **Env var no TrimSpace** | 1/2 scenarios no validation | **Low** — trailing space causes misjudgment |
| **No structured Output report** | 2/2 scenarios no report | **Medium** — lacks audit traceability |
| **Scope identification** | 1/1 scenario no scope analysis | **Low** — still produced suitable tests |

---

## 7. Overall Score

### 7.1 Dimension Scores

| Dimension | With Skill | Without Skill | Delta |
|-----------|-----------|--------------|-------|
| Gate and safety gates | 5.0/5 | 2.0/5 | +3.0 |
| Build tag isolation | 5.0/5 | 3.5/5 | +1.5 |
| Assertion quality (protocol + business + error) | 5.0/5 | 3.5/5 | +1.5 |
| Env var validation and test data lifecycle | 5.0/5 | 4.0/5 | +1.0 |
| Structured report | 5.0/5 | 1.0/5 | +4.0 |
| Scope boundary identification | 5.0/5 | 1.0/5 | +4.0 |
| **Overall mean** | **5.00/5** | **2.50/5** | **+2.50** |

### 7.2 Weighted Total Score

| Dimension | Weight | Score | Weighted |
|-----------|-------|------|----------|
| Assertion pass rate (delta) | 25% | 9.5/10 | 2.38 |
| Gate and safety gates | 20% | 10/10 | 2.00 |
| Build tag isolation and consistency | 10% | 10/10 | 1.00 |
| Assertion quality and error precision | 10% | 10/10 | 1.00 |
| Structured report (Output Contract) | 10% | 10/10 | 1.00 |
| Scope boundary identification | 10% | 10/10 | 1.00 |
| Token cost-effectiveness | 15% | 9.5/10 | 1.43 |
| **Weighted total** | | | **9.81/10** |

---

## 8. Evaluation Materials

| Material | Path |
|----------|------|
| Eval 1 with-skill output | `/tmp/tp-integ-eval/eval-1/with_skill/` |
| Eval 1 without-skill output | `/tmp/tp-integ-eval/eval-1/without_skill/` |
| Eval 2 with-skill output | `/tmp/tp-integ-eval/eval-2/with_skill/` |
| Eval 2 without-skill output | `/tmp/tp-integ-eval/eval-2/without_skill/` |
| Eval 3 with-skill output | `/tmp/tp-integ-eval/eval-3/with_skill/` |
| Eval 3 without-skill output | `/tmp/tp-integ-eval/eval-3/without_skill/` |

---

## 9. Post-evaluation changes (last updated 2026-12-29)

### 9.1 What the A/B Measured

Sections 1–7 come from the 2026-03-11 runs, against the skill as it was then: an 80-line `SKILL.md` with four references (§5.1). The earliest version in git (2026-03-13) shows the rules of that period: `ENV=prod` led to `t.Skip` unless `INTEGRATION_ALLOW_PROD=1`, a missing env var led to a skip, and there were no host or account allowlists, no shared Go helpers and no runner script. The with-skill outputs in §4.2 (`ENV=prod → t.Skip`) match those rules.

### 9.2 What Changed in Each Later Round

**2026-07-24** (commit `6af34cc`, plus `aa85a45`, which changed how a test file loads its sibling fixture):

- Skip vs Fail: once the run gate is on, a missing required var or a production target is `t.Fatalf`, not `t.Skip`, because `go test` exits 0 when every test skips.
- Production is judged by `ENV` and by a sandbox host allowlist (`VENDOR_SANDBOX_HOSTS`) and a test account allowlist (`VENDOR_TEST_ACCOUNTS`), treating anything unlisted as production.
- Destructive calls need `INTEGRATION_ALLOW_DESTRUCTIVE=1` and an idempotency key, and are refused against production under every flag.
- A call budget (`VENDOR_MAX_CALLS`), `Retry-After` handling with `parseRetryAfter` clamped to 86400s, ID masking and URL redaction, and gRPC gates with a resolver-scheme allowlist were added.
- These helpers were moved into `references/go-baseline.md`, and `scripts/run_vendor_integration.sh` was added as a single-invocation runner.
- The output contract gained the degradation level and test counts.
- The regression suite reached 93 contract and behavioral tests.

**2026-09-18** (commit `380a72f`):

- Measured: an env-file line `GOFLAGS=-exec=<script>` ran that script while the suite printed PASS and the runner exited 0. It was fixed then with a refuse-list of about 30 keys.
- `VENDOR_TEST_NAME_MATCH` set in the env file could switch off the runner's check that an `Integration` test passed; the runner now reads it from the ambient environment before parsing the file.
- Prose rules were pinned by `NormativeRuleGuards`.
- The test-quality checklist got Critical / Standard / Hygiene tiers, and its verdict became output-contract field 9.
- A skill-output grader layer (`test_llm_skill_eval.py`) was added.
- The suite went from 93 to 123 tests.

**2026-12-11** (uncommitted on `main` when this section was written):

A review found, by probe:

- the refuse-list still passed `GOCACHEPROG` and `GOENV` to `go`: a stub `go` received them (that a real `go` would execute them rests on `go help environment`, not on a live run);
- `assertTestAccount` accepted an empty account when `VENDOR_TEST_ACCOUNTS` had a trailing comma;
- `getHonoringRateLimit` with `Retry-After: 60` and a 200ms cap sent 3 requests 200ms apart;
- `maskID("acct_1234")` returned `ac***34`, while SKILL.md documented `acct_…34`.

And by reading:

- the call budget was per test, not per run;
- "no production writes" depended on each test calling the gate helper;
- `allowed-tools` auto-approved `Bash(go test*)`, which also approves `-exec`, and its runner rule was relative, so it never matched the documented invocation by absolute path.

The fixes:

- the env file is now an allowlist: the gate keys, `ENV`, `CONFIG_DIR`, and keys under a prefix declared on the command line with `--env-prefix`; prefixes that name tooling families are refused;
- the runner replaces credential-named env-file values with `[REDACTED]` in its output, and exits 5 when one appeared in a green run;
- `vendorTransport` replaces `budgetTransport` / `callBudget` and enforces, per request and per redirect hop, the sandbox host allowlist and "only `GET` / `HEAD` / `OPTIONS` to production, and only with `INTEGRATION_ALLOW_PROD=1`";
- the budget is one package-level counter per test binary, with `spendVendorCall` for gRPC and SDK calls;
- a `Retry-After` above the helper's cap fails as `rate-limit`;
- an empty account is refused;
- `maskID` fully masks IDs of 8 characters or fewer;
- `allowed-tools` auto-approves only `bash ${CLAUDE_SKILL_DIR}/scripts/run_vendor_integration.sh *`;
- `go-baseline.md` carries a version line with a sha256 of the normalized helper bodies, checked by the suite;
- the behavioral tests no longer need local sockets; six of them used to skip in sandboxes that deny sockets.

**2026-12-29** (uncommitted on `main` when this entry was written):

- Exit 4 is now decided by the innermost test results. Go prints `--- PASS` for a parent test even when all of its subtests skipped, so such a run used to exit 0 although it had verified nothing.
- The runner passes `-json=false`, so an inherited `GOFLAGS=-json` no longer turns a run that passed into exit 4. A `VENDOR_TEST_TIMEOUT` outside `[1s, 3600s]` is refused even when the number is written with leading zeros.
- `THIRDPARTY_INTEGRATION` is always required; a vendor-specific variable can only be added to it.
- The contract tests look for each rule in its own section, and every gRPC call in the example must be charged before it is sent. The prompt of the live-model arm now names the skill correctly and contains every reference file.

### 9.3 What the Current Tests Verify

`skills/thirdparty-api-integration-test/scripts/tests/COVERAGE.md` describes each file; in short:

- `test_skill_contract.py` checks the documents: frontmatter (including that `allowed-tools` approves only the runner and that the documented command matches that rule), safety rules, run commands, gate parity, the vendor examples (every `&http.Client{…}` uses `newVendorTransport`, every gRPC call has a `spendVendorCall(t)` of its own before it), that the helpers in `go-baseline.md` are identical to the fixture's and that the version-line hash is current, the wording that carries each rule's direction, looked for in the rule's own section, and the counts stated in `COVERAGE.md`.
- `test_behavioral_integration.py` compiles and runs a Go fixture holding the same helpers — the gate matrix, destructive gates, the transport guard and redirect cases, the budget across tests, `Retry-After`, masking and redaction, the gRPC gate, `-count=1` — and runs the runner with a fake `go` on `PATH`: env-file and argument allowlists, the exact `go test` command line, runs that only skipped (also when Go prints the parent test as passed) and non-marker runs reported as failures, credential redaction and exit 5.
- `test_llm_skill_eval.py` runs the test a response emits across an environment matrix (fixture `vendor_charge_http`), and checks a scope refusal (fixture `internal_handler_redirect`).

Measured on 2026-12-11 after the fixes:

| Test set | Result |
|----------|--------|
| Full suite (`scripts/run_regression.sh`) | `Ran 145 tests — OK (skipped=1)`; before the fixes: `Ran 123 — OK (skipped=7)` |
| Contract tests | 62/62 OK (also under `pytest` from the repo root, Python 3.9) |
| Behavioral tests on the Go fixture | 46/46 OK, 0 skipped (6 of them used to skip where local sockets are denied) |
| Runner tests | 26/26 OK under macOS `/bin/bash` 3.2 and under bash 5.3 |
| Skill-output eval | 10/10 OK; the live-model arm is skipped by design until `THIRDPARTY_SKILL_EVAL_CMD` is set |
| Mutation sweep | 22/22 mutants killed, each by the test written for that guard; the unmodified copy ran green first |

The single skip in the full suite is that live-model arm.

Known gaps listed in `COVERAGE.md`:

- gRPC: no live gRPC-server fixture for the runtime specifics, and no per-RPC host or method guard — gRPC calls do not pass through `vendorTransport`, so a gRPC write is stopped only by the gate helpers the test calls.
- A test that calls the vendor through `http.DefaultClient`, or through a helper that uses it such as `http.Get`, bypasses `vendorTransport`. Neither the tests nor the runner detects this; only checklist item C3 covers it.
- `allowed-tools` matching is checked as text; no live permission-prompt run has been recorded.
- Credential redaction matches env-file key names only; a secret under an unrevealing name, or one exported in the ambient shell, is not redacted.
- The skill-output grader has been checked against hand-written good and bad exemplars; the live-model arm runs only when `THIRDPARTY_SKILL_EVAL_CMD` is set.

### 9.4 How to Read the Scores Above

- The with/without-skill A/B has not been re-run on any later version. The pass rates in §3, the dimension scores and the weighted total in §7 describe the March version, not the current one. Whether the later changes raise or lower the with-skill result on these three scenarios is unknown until it is re-run.
- §3.2 assertion A3 and §4.2 record `ENV=prod → t.Skip` as the correct behavior, which is what that version asked for. The current skill asks for `t.Fatalf` once the gate is on, and also judges production by the host and account allowlists, so that assertion would need rewording before a re-run.
- §4.6 says SKILL.md has no explicit scope validation gate. The current SKILL.md has a `Scope Validation Gate` with a hard stop; it is already present in the earliest version in git (2026-03-13).
- §2.2 says with-skill runs read four referenced files; the skill now has five (`go-baseline.md` was added).
- The file sizes and token costs in §5, and the comparison with sister skills in §5.3, describe the March files. The current `SKILL.md` is about 230 lines, `go-baseline.md` is about 400 lines, and `vendor-examples.md` now holds a generic `<VENDOR>` template rather than the MCS/USS templates §5.4–§5.5 refer to.
