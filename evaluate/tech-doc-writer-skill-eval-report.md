# tech-doc-writer Skill Evaluation Report

> Evaluation framework: [skill-creator](https://github.com/anthropics/skills/tree/main/skills/skill-creator)
> Evaluation date: 2026-03-17
> Evaluation subject: `tech-doc-writer`
---

Snapshot note: this report evaluates the `tech-doc-writer` skill as of **2026-03-17**. Gate
numbering has changed since: the evaluated snapshot had a five-gate layout in which the Quality
Scorecard was Gate 4, whereas the current skill has four gates (0 Execution Integrity, 1 Repo
Context Scan, 2 Classify Type and Audience, 3 Quality Scorecard). References to "Gate 4: Quality
Scorecard" below describe what is now **Gate 3**, and the old "Gate 1 / Gate 3" pairing described
what are now Gate 1 and Gate 2. Structural counts (SKILL.md line count, token estimates) and the
**9.01/10** weighted total refer to the evaluated snapshot, not to the current head.

> **First live A/B, 2026-07-30 — the 9.01 was not reproduced.** A with/without-skill forward
> evaluation was run against a live model (`claude -p --model sonnet`, 3 scenarios × 2 arms, one
> sample per cell). **Neither arm produced a document the grader accepts: 0/3 with the skill and
> 0/3 without**, and the raw failed-check total was 8 with versus 7 without. Two per-check
> differences favour the skill clearly — the base model never volunteers applicable-item
> denominators (3/3 failures vs 1/3), and an improvement changes about half as many lines (57 vs
> 112, against a 40-line budget) — while the reference-loading count is a grader asymmetry rather than
> a regression. Details, including the five harness defects the run exposed, are in
> `skills/tech-doc-writer/scripts/tests/COVERAGE.md`. Treat the 9.01/10 below as unreproduced
> pending a fresh multi-sample benchmark.

> **Post-evaluation update — 2026-07-30:** Two capabilities scored above have since been rebuilt,
> so the 9.01 total understates some dimensions and overstates one. Anti-staleness was metadata
> *presence* only at the time of scoring — `last_updated: 2000-01-01` produced zero findings —
> and now compares document age against a declared `review_cadence`. The mechanical layer gained
> required-column checking for parameter tables, CommonMark `~~~`/nested-fence handling, a
> metadata-vs-H1 consistency check, and detection of the two-space Pangu case. Gate 0 gained a
> three-level verification ladder (executed / sourced / unverified) because the previous single
> Critical item demanded executed commands for stacks the tool grant cannot run, making the top
> tier unreachable for most runbooks. Repository conventions are now enforced through
> `.techdocrc.json` rather than being conceded in Gate 1 and contradicted in Phase 4 (now Phase 5). Scorecard
> items that were absolutes ("zero synonym mixing", 80 % structured information for every type)
> are now type-scoped. A with/without-skill forward evaluation against a live model was run for
> the first time on 2026-07-30; see `scripts/tests/ab_eval.py` and
> `scripts/tests/COVERAGE.md`. None of this is reflected in the score below and should be
> measured in a fresh benchmark.

`tech-doc-writer` is a technical-writing skill for drafting, reviewing, and improving structured engineering documents such as runbooks, troubleshooting guides, API docs, and RFC/ADR-style design docs. Its three main strengths are: document-type classification and audience analysis up front, so structure and depth match the reader’s goal; quality gates for metadata, conclusion-first writing, rollback paths, and SPA titles, which make the output more maintainable and easier to use; and review/improve workflows with scorecards, anti-examples, and structured output, so documentation feedback is concrete rather than vague.

## 1. Evaluation Overview

This evaluation reviews the tech-doc-writer skill along two dimensions: **actual task performance** and **token cost-effectiveness**. It uses 3 scenarios covering different document types and execution modes (task-document writing, troubleshooting-document writing, and document review/improvement). Each scenario was run with both with-skill and without-skill configurations, for 3 scenarios x 2 configs = 6 independent subagent runs, scored against 38 assertions.

| Dimension | With Skill | Without Skill | Delta |
|------|-----------|--------------|------|
| **Assertion pass rate** | **31/31 (100%)** | 19/38 (50.0%) | **+50.0 percentage points** |
| **YAML structured metadata** | 2/2 correct | 0/3 | Largest single-category gap |
| **Conclusion first** | 2/2 | 1/2 | Core skill advantage |
| **Output Contract structured report** | 3/3 | 0/3 | Skill-only |
| **SPA title rules** | 1/1 | 0/2 | Skill-only |
| **Review severity grading** | 1/1 | 1/1 | No difference |
| **Skill token overhead (SKILL.md only)** | ~2,400 tokens | 0 | - |
| **Skill token overhead (with references)** | ~4,150-6,030 tokens | 0 | - |
| **Token cost per 1% pass-rate gain** | ~48 tokens (SKILL.md only) / ~121 tokens (full) | - | - |

> Note: In Eval 3, with-skill was blocked by file-write permissions and only produced review-findings, with no improved-runbook. As a result, 7 assertions could not be scored. Pass rate is calculated only from scorable assertions (with-skill 31/31, without-skill 19/38).

> Correction (2026-12-29): this overview did not match the assertion tables in section 3. It gave 31/33 (93.9%) against 21/38 (55.3%), a gain of 38.6 points, 3/3 against 1/3 for conclusion first and 2/2 for SPA titles. Seven Eval 3 assertions were not produced with the skill, not five, and Eval 1 without the skill passes 7 of 14, not 9. On the 31 assertions that both runs can be judged on, the result is 31 against 15 (48.4%); if the seven missing ones count as failed, the skill reaches 31/38 (81.6%). The 9.01 in section 7 is a judgement score and was not recalculated.

---

## 2. Test Method

### 2.1 Scenario Design

| Scenario | Document Type | Execution Mode | Core Evaluation Points | Assertions |
|------|---------|---------|-----------|-----------|
| Eval 1: task-runbook-deploy | Task doc (Runbook) | Write | Metadata, prerequisites, expected output, verification/rollback, SPA title | 14 |
| Eval 2: troubleshooting-mysql-deadlock | Troubleshooting doc | Write | Conclusion first, evidence chain, remediation steps, monitoring/prevention | 12 |
| Eval 3: review-improve-bad-runbook | Task doc (existing) | Review + Improve | Severity grading, before/after fixes, metadata completion | 12 |

### 2.2 Test Repository

`/tmp/tech-doc-eval/repos/go-order-service` (Go 1.24, Gin, GORM, MySQL 8.0, Redis 7, docker-compose) was used as the target repo for Eval 1 and Eval 2. Eval 3 used a manually written flawed MySQL upgrade runbook (45 lines, passing 0 scorecard items).

### 2.3 Execution Method

- With-skill runs first read SKILL.md and its referenced materials (`templates.md`, `writing-quality-guide.md`).
- Without-skill runs explored the repository and then produced documents using the model's default behavior.
- All runs were executed in parallel in independent subagents.
- Note: subagents were restricted by file-write permissions, so the actual document content was extracted from the agent transcripts.

### 2.4 Timing Data

| Scenario | Config | Total Tokens | Duration (s) | Tool Uses |
|------|------|-------------|-------------|-----------|
| Eval 1 | with_skill | 68,087 | 624 | 29 |
| Eval 1 | without_skill | 28,443 | 161 | 12 |
| Eval 2 | with_skill | 57,055 | 477 | 18 |
| Eval 2 | without_skill | 36,824 | 318 | 15 |
| Eval 3 | with_skill | 36,459 | 196 | 11 |
| Eval 3 | without_skill | 32,448 | 294 | 10 |
| **Average** | **with_skill** | **53,867** | **432** | **19** |
| **Average** | **without_skill** | **32,572** | **258** | **12** |

> Note: with-skill tokens and runtime were inflated in part because subagents repeatedly retried after being blocked by file-write permissions (Eval 1 with-skill used tools 29 times). In a normal production environment with working write access, the main extra overhead from with-skill would be reading SKILL.md and references (~4,000-6,000 tokens). Estimated total with-skill usage would then be about 36,000-42,000 tokens, roughly 20-30% above without-skill.

---

## 3. Assertion Pass Rate

### 3.1 Overview

| Scenario | Assertions | With Skill | Without Skill | Delta |
|------|-----------|-----------|--------------|------|
| Eval 1: task-runbook | 14 | **14/14 (100%)** | 7/14 (50.0%) | +50.0% |
| Eval 2: troubleshooting | 12 | **12/12 (100%)** | 6/12 (50.0%) | +50.0% |
| Eval 3: review-improve | 12 (with: 5 scorable) | **5/5 (100%)** | 6/12 (50.0%) | - |
| **Total (scorable)** | **31 / 38** | **31/31 (100%)** | **19/38 (50.0%)** | **+50.0%** |

> Correction (2026-12-29): the totals now follow the tables below. They were 9/14 for Eval 1 without the skill, 5/7 for Eval 3 with it, and 31/33 against 21/38 overall.

### 3.2 Eval 1, Assertion-by-Assertion Comparison

| # | Assertion | With Skill | Without Skill |
|---|-----------|-----------|--------------|
| a1 | YAML frontmatter (`title`, `owner`, `status`, `last_updated`) | ✅ | ❌ Used blockquote, no structured YAML |
| a2 | Correctly classified as a task doc | ✅ Explicitly stated | ❌ Unclassified |
| a3 | Complete prerequisites (Docker, docker-compose, network) | ✅ Includes command-verification table | ✅ Includes versions and install links |
| a4 | Commands are copy-paste runnable | ✅ | ✅ |
| a5 | Each step has expected output | ✅ Every step does | ❌ `docker compose up` has no expected output |
| a6 | Verification section includes health checks | ✅ Verification checklist table | ✅ curl + MySQL + Redis checks |
| a7 | Rollback section includes concrete steps | ✅ Includes trigger conditions + commands | ❌ No standalone rollback section |
| a8 | Terminology is consistent (no mixed-language labels for the same concept) | ✅ | ✅ |
| a9 | SPA title (<=20 characters, specific, non-generic) | ✅ "Deploy Order Service" | ❌ "go-order-service deployment guide" (>20 chars, too generic) |
| a10 | Conclusion/core message comes first | ✅ Opening paragraph states goal and expected time | ✅ Overview paragraph |
| a11 | Environment variables (`DB_DSN`, `REDIS_ADDR`, `PORT`) are documented | ✅ | ✅ |
| a12 | Output Contract exists | ✅ | ❌ No skill, no contract |
| a13 | Troubleshooting/FAQ exists | ✅ 5 sub-questions | ✅ 5 troubleshooting scenarios |
| a14 | `applicable_versions` field | ✅ Go 1.24+, MySQL 8.0, Redis 7, Docker Compose v2 | ❌ Missing |

### 3.3 Eval 2, Assertion-by-Assertion Comparison

| # | Assertion | With Skill | Without Skill |
|---|-----------|-----------|--------------|
| b1 | YAML frontmatter includes metadata | ✅ `title` + `owner` + `status` + `applicable_versions` | ❌ No frontmatter |
| b2 | Correctly classified as troubleshooting doc | ✅ Incident-template structure | ❌ Tutorial-style structure (Steps 1-5) |
| b3 | Root-cause conclusion comes first | ✅ Bold conclusion in first paragraph | ❌ Starts with background knowledge, then cause analysis |
| b4 | Evidence provided (`INNODB STATUS`, SQL) | ✅ Full output examples | ✅ Full output examples |
| b5 | Remediation steps include runnable commands | ✅ Self-contained Go code + SQL | ✅ Self-contained Go code + SQL |
| b6 | Verification commands confirm the fix | ✅ 3 verification methods | ✅ Monitoring + load test |
| b7 | Prevention section includes monitoring/alerting guidance | ✅ Threshold table + code guidelines | ❌ No alert thresholds, no prevention section |
| b8 | No vague diagnosis | ✅ | ✅ |
| b9 | Terminology is consistent | ✅ Unified glossary definitions | ✅ Mostly consistent |
| b10 | Output Contract | ✅ | ❌ |
| b11 | Code examples are self-contained with imports | ✅ | ✅ |
| b12 | Impact section describes user impact | ✅ "Some users fail to create or cancel orders" | ❌ Only describes error logs, not user impact |

### 3.4 Eval 3, Assertion-by-Assertion Comparison

| # | Assertion | With Skill | Without Skill |
|---|-----------|-----------|--------------|
| c1 | Review uses severity grading | ✅ Critical/Major/Minor | ✅ Critical/Structural/Minor |
| c2 | Specific before/after fixes | ✅ Each item includes code comparison | ❌ Only describes the problem and impact |
| c3 | Improved document has YAML frontmatter | ⬜ Not produced | ❌ Uses Markdown table |
| c4 | Improved document has complete prerequisites | ⬜ Not produced | ✅ Detailed checklist |
| c5 | Commands include expected output | ⬜ Not produced | ✅ Mostly yes |
| c6 | Improved document includes verification and rollback | ⬜ Not produced | ✅ Full 6-step rollback |
| c7 | Correctly identifies key issues in the original doc | ✅ Full coverage | ✅ Full coverage |
| c8 | Improved document has SPA title | ⬜ Not produced | ❌ Title >20 characters |
| c9 | `applicable_versions` field | ⬜ Not produced | ❌ Missing |
| c10 | Output Contract | ✅ | ❌ |
| c11 | Minimal-diff preservation of useful content | ⬜ Not produced | ✅ Preserves the basic step order |
| c12 | Review acknowledges what already works | ✅ "What Works" section | ❌ Purely negative review |

### 3.5 Breakdown of 19 Failed Assertions in Without-Skill

| Failure Type | Count | Evals | Explanation |
|---------|------|----------|------|
| **Missing YAML frontmatter** | 3 | Eval 1/2/3 | No structured metadata (`owner`, `status`, `applicable_versions`) |
| **Missing Output Contract** | 3 | Eval 1/2/3 | Structured reporting exists only in the skill |
| **Conclusion not placed first** | 1 | Eval 2 | Root cause comes after background knowledge, violating conclusion-first |
| **SPA title not compliant** | 2 | Eval 1/3 | Title too long or too generic |
| **Document type not explicitly classified** | 2 | Eval 1/2 | No declared doc type, causing structure/template mismatch |
| **Missing prevention/monitoring section** | 1 | Eval 2 | No alert thresholds or preventive measures |
| **Review lacks before/after** | 1 | Eval 3 | Describes issues only, with no concrete repair code |
| **Review lacks positive acknowledgement** | 1 | Eval 3 | Purely negative, does not acknowledge strengths of the original doc |
| **Missing rollback section** | 1 | Eval 1 | No standalone rollback section (only mentions `docker compose down -v` in ops steps) |
| **Some steps missing expected output** | 1 | Eval 1 | Key command `docker compose up` has no expected output |
| **Impact does not describe user impact** | 1 | Eval 2 | Only error logs are described; user impact is not stated |
| **Missing `applicable_versions` field** | 2 | Eval 1/3 | The versions a document applies to are not stated |

> Correction (2026-12-29): the list said 17 and left out a14 and c9.

---

## 4. Dimension-by-Dimension Analysis

### 4.1 Structured Metadata (`YAML Frontmatter` + `applicable_versions`)

This is the **most stable differentiator**. With-skill passed it in both evals that produced a document; without-skill failed it in all three.

**With Skill (Eval 2 example):**
```yaml
---
title: "MySQL: Deadlocks on the orders Table Under High Concurrency"
owner: order-service-team
status: active
last_updated: 2026-03-17
applicable_versions: Go 1.24+, MySQL 8.0, GORM 1.25+
---
```

**Without Skill (Eval 2):** No metadata at all.

**Practical value**: Metadata allows documents to be indexed by automation, checked for staleness, and traced to ownership. `applicable_versions` prevents readers from applying instructions to the wrong version.

### 4.2 Conclusion First

The gap is most visible in Eval 2 (the troubleshooting doc).

**With Skill opening paragraph:**
> **Root cause conclusion: multiple transactions lock the same row or adjacent index ranges in the orders table in different orders, creating a circular wait deadlock.** A typical case is concurrent execution of CreateOrder (INSERT) and CancelOrder (UPDATE), where InnoDB gap locks and record locks conflict.

**Without Skill opening paragraph:**
> Under high concurrency, the service frequently prints the following errors... What is a deadlock... A deadlock happens when two or more transactions each hold locks the others need...

The without-skill version explains background knowledge first and only later analyzes the cause. Readers need to get through about 40% of the document before they reach the root cause. Gate 4 in the skill scorecard explicitly requires "Conclusion/core message appears in the first paragraph."

### 4.3 Document Type Classification and Template Alignment

Gate 2 in the skill (Document Type Classification) drives the with-skill runs to choose the right document template:

| Scenario | With Skill | Without Skill |
|------|-----------|--------------|
| Eval 1 | Task doc -> goal/scope, prerequisites, steps (with expected output), verification/rollback, FAQ | Free-form structure: intro, prerequisites, steps, verification, operations, troubleshooting |
| Eval 2 | Troubleshooting -> incident statement, investigation steps, root cause, remediation, verification, prevention | Tutorial-style structure: step-by-step progressive analysis |
| Eval 3 | Review mode -> scorecard + severity grading + before/after | Free-form analysis: overall comments + issue list |

**Analysis**: The without-skill structure is not bad, but it is **inconsistent**. Different runs may produce different structures. The skill uses templates to make structure predictable.

### 4.4 Differences in Review Mode

In Eval 3, the review quality comparison looks like this:

| Dimension | With Skill | Without Skill |
|------|-----------|--------------|
| Number of findings | 5 Critical + 4 Major + 3 Minor = 12 | 5 Critical + 5 Structural + 3 Minor = 13 |
| Quantified scorecard | Critical 0/4, Standard 0/5, Hygiene 0/5 | No quantified scoring |
| Before/after code comparison | Every item has one | None, only issue descriptions |
| Positive acknowledgement | "What Works" section | None |
| `mysql_upgrade` deprecation detected | ✅ "Deprecated since MySQL 8.0.16+" | ✅ Also detected |
| Terminology confusion detected | ✅ "Migration vs upgrade are different concepts" | ✅ "too generic" |

**Analysis**: Their **issue-finding ability is similar**. Both covered the key defects thoroughly. The with-skill version is better in **presentation structure** (quantified scorecard, before/after fixes). The without-skill review reads more like a code review, with problem descriptions and impact notes, but fewer directly actionable fixes.

### 4.5 Preventive Measures and Monitoring Alerts

Eval 2 shows a clear difference here:

**With Skill:**
| Metric | Collection Method | Alert Threshold |
|------|---------|---------|
| `Innodb_deadlocks` | Prometheus `mysqld_exporter` | Increase > 3 within 5 minutes |
| Application-layer retry count | Code instrumentation | > 10 within 1 minute |
| Slow query | `slow_query_log` | Single query > 1s |

**Without Skill:** Recommends enabling deadlock logs and running load tests, but gives no concrete alert thresholds.

The troubleshooting template in the skill requires "Prevention must include at least one monitoring item", so with-skill directly provides deployable monitoring configuration.

### 4.6 Code Example Quality

There is **little difference** in the quality of the Go code examples. Both produced a self-contained `RunInTxWithRetry` implementation with imports, error handling, and exponential backoff.

| Dimension | With Skill | Without Skill |
|------|-----------|--------------|
| Self-contained (with imports) | ✅ | ✅ |
| Error handling | ✅ Distinguishes deadlock from non-deadlock | ✅ |
| Backoff strategy | 10ms exponential backoff | 50ms exponential backoff |
| `UNVERIFIED` marker | ✅ Marks the `isDeadlockError` assumption | ❌ None |
| Usage example | ✅ | ✅ |

**Analysis**: Code quality is something the **base model already does well**. The skill's incremental value is the `<!-- UNVERIFIED: ... -->` marker (from Gate 0: Execution Integrity). It is a small but useful improvement because it prevents readers from over-trusting unverified code.

---

## 5. Token Cost-Effectiveness Analysis

### 5.1 Skill Size

tech-doc-writer is a **multi-file skill** consisting of SKILL.md, 3 reference files, and regression-test scripts.

| File | Lines | Words | Bytes | Estimated Tokens |
|------|------|------|------|-----------|
| **SKILL.md** | 281 | 1,917 | 13,314 | ~2,400 |
| `references/templates.md` | 271 | 850 | 6,026 | ~1,100 |
| `references/writing-quality-guide.md` | 259 | 1,279 | 9,639 | ~1,750 |
| `references/docs-as-code.md` | 118 | 671 | 4,326 | ~780 |
| **Description (always in context)** | - | ~50 | - | ~70 |
| **Total** | **929** | **4,717** | **33,305** | **~6,100** |

### 5.2 Typical Loading Scenarios

The skill uses progressive loading (`Load References Selectively`), so actual token use depends on document type:

| Scenario | Files Read | Total Tokens |
|------|---------|---------|
| Task doc (Eval 1) | SKILL.md + `templates.md` (task section) | ~2,900 |
| Troubleshooting doc (Eval 2) | SKILL.md + `templates.md` (troubleshooting section) + `writing-quality-guide.md` (Code Examples) | ~4,550 |
| Review mode (Eval 3) | SKILL.md + `templates.md` + `writing-quality-guide.md` (BAD/GOOD + Review Patterns) | ~5,250 |
| Full load (worst case) | All files | ~6,100 |
| SKILL.md only | SKILL.md | ~2,400 |

### 5.3 Quality Gain per Token

| Metric | Value |
|------|------|
| With-skill pass rate | 100% (31/31) |
| Without-skill pass rate | 50.0% (19/38) |
| Pass-rate improvement | +50.0 percentage points |
| Token cost per fixed assertion | ~150 tokens (SKILL.md only) / ~380 tokens (full) |
| Token cost per 1% pass-rate gain | ~48 tokens (SKILL.md only) / ~121 tokens (full) |

> Correction (2026-12-29): recalculated from the tables in section 3; the values were 93.9%, 55.3%, +38.6, ~240 / ~610 and ~62 / ~156. A fixed assertion is one that passed with the skill and failed without it; there are 16.

### 5.4 Cost-Effectiveness by Module

| Module | Estimated Tokens | Related Assertion Delta | Cost-Effectiveness |
|------|-----------|-------------------|--------|
| **Gate 2: Document Type Classification** | ~150 | 2 assertions (Eval 1/2 type classification) | **Very high** - 75 tok/assertion |
| **Gate 3: Audience Analysis** | ~100 | Indirect contribution (depth and language) | **High** - no direct assertion |
| **Gate 4: Quality Scorecard** | ~250 | 3 assertions (Eval 1 expected output, rollback, SPA) | **Very high** - 83 tok/assertion |
| **Output Contract definition** | ~200 | 3 assertions (contracts in all 3 evals) | **Very high** - 67 tok/assertion |
| **Phase 5: Metadata** | ~80 | 2 assertions (YAML frontmatter in Eval 1/2) | **Very high** - 40 tok/assertion |
| **Conclusion First rule** | ~60 | 1 assertion (Eval 2 conclusion first) | **Very high** - 60 tok/assertion |
| **SPA title rule** | ~100 | 1 assertion (Eval 1 title, also counted under Gate 4) | **Very high** - 100 tok/assertion |
| **Anti-Examples section** | ~350 | Indirect contribution (Review before/after pattern) | **Medium** |
| **Degradation Strategy** | ~200 | 0 assertions (no degradation scenario tested) | **Low** - not exercised in this evaluation |
| **Language rules** | ~80 | 0 assertions (no bilingual-mixing scenario tested) | **Low** - not exercised in this evaluation |
| **Document Maintenance section** | ~200 | Indirect contribution (maintenance triggers) | **Medium** |
| `templates.md` (reference) | ~1,100 | Indirect contribution (template-driven structural consistency) | **Medium** |
| `writing-quality-guide.md` | ~1,750 | Indirect contribution (review-mode BAD/GOOD examples) | **Medium** |
| `docs-as-code.md` | ~780 | 0 assertions (CI scenario not tested) | **Low** - not exercised in this evaluation |

> Correction (2026-12-29): the metadata row said 3 and the SPA row 2, but the with-skill run did not produce c3 and c8. a9 appears under both Gate 4 and the SPA rule, so the high-leverage rules account for 11 different assertions, not 14.

### 5.5 High-Leverage vs Low-Leverage Instructions

**High leverage (~940 tokens in SKILL.md -> 11 assertions of delta):**
- Gate 2 document type classification (150 tok -> 2 assertions)
- Gate 4 Quality Scorecard (250 tok -> 3 assertions)
- Output Contract (200 tok -> 3 assertions)
- Phase 5 Metadata (80 tok -> 2 assertions)
- Conclusion First (60 tok -> 1 assertion)
- SPA title rules (100 tok -> 1 assertion, also counted under Gate 4)
- Gate 0 `UNVERIFIED` marker (100 tok -> indirect contribution)

**Medium leverage (~550 tokens -> indirect contribution):**
- Anti-Examples (350 tok) -> drove the before/after repair pattern in Eval 3
- Document Maintenance (200 tok) -> produced maintenance-trigger conditions

**Low leverage (~280 tokens -> 0 assertions of delta):**
- Degradation Strategy (200 tok) -> not tested
- Language rules (80 tok) -> not tested

**Reference files (~3,630 tokens -> indirect contribution):**
- `templates.md` drove structural consistency
- `writing-quality-guide.md` provided BAD/GOOD examples for review mode
- `docs-as-code.md` was not used in this evaluation

### 5.6 Token Efficiency Rating

| Rating | Conclusion |
|------|------|
| **Overall ROI** | **Good** - ~2,400-5,250 tokens buys a +50.0% pass-rate gain |
| **SKILL.md-only ROI** | **Excellent** - ~2,400 tokens contains all high-leverage rules, producing 11 assertion deltas |
| **High-leverage token ratio** | ~39% (940/2,400) directly contributes to 11 assertion deltas |
| **Low-leverage token ratio** | ~12% (280/2,400) adds no measurable gain in this evaluation |
| **Reference-file ROI** | **Medium** - ~3,630 tokens provide indirect quality gains but no direct assertion delta |

### 5.7 Cost-Effectiveness Compared with `go-makefile-writer`

| Metric | tech-doc-writer | go-makefile-writer |
|------|----------------|-------------------|
| SKILL.md tokens | ~2,400 | ~1,960 |
| Total loaded tokens | ~2,900-6,100 | ~4,100-4,600 |
| Pass-rate improvement | +50.0% | +31.0% |
| Tokens per 1% (SKILL.md) | ~48 tok | ~63 tok |
| Tokens per 1% (full) | ~58-122 tok | ~149 tok |
| Total assertions | 38 | 42 |
| Scenario coverage | 3 document types + review mode | 3 Makefile scenarios |

**Analysis**: Counting SKILL.md alone, tech-doc-writer costs less per 1% (~48 tok against ~63), but it loads a wider range of references because it covers more document types and modes. Its progressive-loading design makes the total cost for simple scenarios (task docs, ~2,900 tokens) lower than go-makefile-writer, while complex scenarios (review mode + fuller references) are higher (~5,250 tokens).

---

## 6. Boundary Analysis vs Claude Base Model

### 6.1 Capabilities the Base Model Already Has (No Skill Gain)

| Capability | Evidence |
|------|------|
| Generate structured technical documents | All 3 scenarios produced solid document structure |
| Provide runnable code examples | In Eval 2, both produced similarly strong Go code |
| Explore repositories and extract context | In Eval 1/2, both correctly identified the project stack |
| Identify document defects | In Eval 3, both found a similar number and range of issues (12 vs 13) |
| Provide MySQL troubleshooting expertise | In Eval 2, both had similarly deep deadlock analysis |
| Write bilingual technical documents | In all 3 scenarios, both handled this correctly |

### 6.2 Gaps in the Base Model (Filled by the Skill)

| Gap | Evidence | Risk Level |
|------|------|---------|
| **Missing structured metadata** | No YAML frontmatter in 3/3 scenarios | Medium - documents cannot be managed automatically |
| **Conclusion not upfront** | Eval 2 puts background before root cause | Medium - readers must scan the document |
| **No structured output report** | No Output Contract in 3/3 scenarios | Low - weaker auditability |
| **SPA title non-compliance** | Title too long or too generic in 2/3 scenarios | Low - hurts retrieval efficiency |
| **Review lacks before/after** | Eval 3 only describes issues | Medium - readers cannot act directly |
| **Review lacks positive acknowledgement** | Eval 3 is purely negative | Low - harms collaboration experience |
| **Preventive guidance lacks measurable thresholds** | Eval 2 has no alert thresholds | Medium - hard to operationalize monitoring |
| **Expected output is incomplete** | Eval 1 leaves key commands without expected output | Medium - readers cannot verify correctness |
| **Missing rollback trigger conditions** | Eval 1 has no rollback section | Medium - no guidance during failure |
| **Version applicability not labeled** | No `applicable_versions` in 3/3 scenarios | Medium - risk of version mismatch |

### 6.3 Precision of the Skill Design

The 5 mandatory gates in the skill map cleanly to the 6 main gaps in the base model:

| Gate | Gap Addressed | Assertion Delta |
|------|-----------|---------------|
| Gate 0: Execution Integrity | Marking unverified content | Indirect (`UNVERIFIED` markers) |
| Gate 1: Repo Context Scan | None (the base model already does this well) | 0 |
| Gate 2: Type Classification | Unclassified document type -> inconsistent structure | 2 |
| Gate 3: Audience Analysis | None (the base model already does this well) | 0 |
| Gate 4: Quality Scorecard | Metadata, expected output, rollback, SPA, conclusion-first | 7 |

> Correction (2026-12-29): the Gate 4 row said 10, which included c3, c8 and c9; the with-skill run did not produce them.

**Key finding**: Gate 1 and Gate 3 add **no measurable gain** in this evaluation. The base model already performs well at repo scanning and audience analysis. The largest value comes from Gate 4 (Quality Scorecard), which encodes quality checks the model does not apply on its own.

---

## 7. Overall Score

### 7.1 Scores by Dimension

| Dimension | With Skill | Without Skill | Delta |
|------|-----------|--------------|------|
| Document structure completeness | 5.0/5 | 3.5/5 | +1.5 |
| Metadata and traceability | 5.0/5 | 1.0/5 | +4.0 |
| Reader experience (conclusion-first, SPA title) | 5.0/5 | 2.5/5 | +2.5 |
| Actionability (expected output, verification, rollback) | 5.0/5 | 3.0/5 | +2.0 |
| Review quality (structured feedback) | 4.5/5 | 3.0/5 | +1.5 |
| Code example quality | 4.5/5 | 4.0/5 | +0.5 |
| **Overall mean** | **4.83/5** | **2.83/5** | **+2.0** |

### 7.2 Weighted Total Score

| Dimension | Weight | Score | Weighted |
|------|------|------|------|
| Assertion pass rate (delta) | 25% | 9.5/10 | 2.38 |
| Document structure & template consistency | 20% | 9.0/10 | 1.80 |
| Metadata & traceability | 15% | 10/10 | 1.50 |
| Token cost-effectiveness | 15% | 7.0/10 | 1.05 |
| Reader experience (conclusion-first, SPA) | 15% | 9.5/10 | 1.43 |
| Review-mode quality | 10% | 8.5/10 | 0.85 |
| **Weighted total** | | | **9.01/10** |

---

## 8. Strengths of the Skill Design

### 8.1 Progressive Loading

The `Load References Selectively` section clearly defines when each reference file should be loaded, avoiding unnecessary token cost. In task-doc scenarios, total usage is only ~2,900 tokens (SKILL.md + the relevant `templates.md` section), which is in the same range as the minimal load for `go-makefile-writer` (~2,490 tokens).

### 8.2 Serial Gate Design

The 5 gates run in sequence, and each has a clear STOP condition (ask the user when uncertain). This prevents work from accumulating on top of bad assumptions.

### 8.3 Degradation Strategy

The Level 1/2/3 degradation mechanism handles incomplete-information scenarios elegantly, even though those paths were not triggered in this evaluation.

### 8.4 Teaching Value of Anti-Examples

The 12 Anti-Examples cover common technical-writing mistakes and complement the Quality Scorecard. The scorecard tells the model what to check; the Anti-Examples tell it what to avoid.

### 8.5 Output Contract

The structured output report makes the writing process auditable. Readers can quickly see document type, audience, quality score, and assumptions.

---

## 9. Evaluation Materials

| Material | Path |
|------|------|
| Eval definitions | `/tmp/tech-doc-eval/workspace/iteration-1/eval-*/eval_metadata.json` |
| Eval 1 with-skill output | `/tmp/tech-doc-eval/workspace/iteration-1/eval-1-task-runbook/with_skill/outputs/` |
| Eval 1 without-skill output | `/tmp/tech-doc-eval/workspace/iteration-1/eval-1-task-runbook/without_skill/outputs/` |
| Eval 2 with-skill output | `/tmp/tech-doc-eval/workspace/iteration-1/eval-2-troubleshooting/with_skill/outputs/` |
| Eval 2 without-skill output | `/tmp/tech-doc-eval/workspace/iteration-1/eval-2-troubleshooting/without_skill/outputs/` |
| Eval 3 with-skill output | `/tmp/tech-doc-eval/workspace/iteration-1/eval-3-review-improve/with_skill/outputs/` |
| Eval 3 without-skill output | `/tmp/tech-doc-eval/workspace/iteration-1/eval-3-review-improve/without_skill/outputs/` |
| Test repository | `/tmp/tech-doc-eval/repos/go-order-service/` |
| Flawed source document | `/tmp/tech-doc-eval/repos/bad-runbook.md` |
