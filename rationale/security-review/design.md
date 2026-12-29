---
title: security-review skill design rationale
owner: awesome-skills maintainers
status: active
last_updated: 2026-12-29
applicable_versions: current repository version
---

# security-review Skill Design Rationale

`security-review` is an exploitability-first security review framework. Its core idea is: **the goal of security review is to first determine how deep the review should go, which security domains are actually applicable, which risks have a real exploit path, which suspicious points should be suppressed, and which areas remain uncovered, and only then deliver findings with confidence labels, standards mapping, baseline status, and explicit coverage gaps.** That is why the skill turns Review Depth, Evidence Confidence, False-Positive Suppression, Applicability-First Execution, Gates A-F, Scenario Checklists, the Active Verification Authorization Gate, Automation Evidence, and Output Contract into one fixed process. The process is the same for Go, Node.js/TypeScript, Java, and Python code. It is static by default: sending a request to a system the reviewer did not start, or executing the reviewed code, needs the user's permission first. The one exception is a scanner that queries its own vulnerability database (see 4.14).

## 1. Definition

`security-review` is used for:

- running exploitability-first security review on code changes or services written in Go, Node.js/TypeScript, Java, or Python,
- covering auth, input, secrets, API, data flow, dependencies, third-party integrations, resource lifecycle, concurrency, and container risk,
- classifying Lite / Standard / Deep review depth from change scope and trigger signals,
- expressing findings with confidence, CWE/OWASP mapping, baseline status, and origin,
- suppressing false positives while explicitly recording uncovered risks,
- and enforcing mandatory gates, such as resource pairing in Gate A and the ten security domains in Gate D, in every supported stack.

Its output is not only findings. Depending on review depth, it may also include:

- review depth and rationale,
- Security Domain Coverage, with the same ten domains for every stack,
- automation evidence,
- open questions / assumptions,
- risk acceptance register,
- remediation plan,
- machine-readable JSON,
- hardening suggestions,
- uncovered risk list.

From a design perspective, it is closer to a security-review governance framework than to a generic prompt for commenting on code safety.

It covers security only. General Go code review belongs to `go-review-lead`, which hands the security part of its work to `go-security-review`.

## 2. Background and Problems

The main problem this skill addresses is not that models cannot spot security issues. It is that security review tends to distort in a few dangerous ways:

- it finds issues but does not separate exploitable vulnerabilities from theoretical concerns,
- it reports security problems without confidence labels or standards mapping,
- it produces reports that look complete without declaring what was never covered.

Without an explicit process, the most common failures cluster into ten categories:

| Problem | Typical consequence |
|---------|---------------------|
| Review depth is not selected first | simple changes get over-reviewed, while complex changes may still be under-reviewed |
| Applicability is not triaged first | every domain gets reviewed mechanically, at high cost and with many empty N/A outputs |
| `confirmed` / `likely` / `suspected` are not separated | severity and evidence strength get mixed together |
| No false-positive suppression exists | path traversal, CSRF, randomness, and similar areas get over-reported |
| Severity follows the presence of a pattern | every missing limit or unexplained `nolint` becomes a finding, and readers learn to ignore the report |
| Resource lifecycle is not checked | response bodies, transactions, connections, and goroutines leak without being reviewed as security risk |
| Uncovered risk is never declared | the report implies false completeness |
| No standards mapping exists | findings do not integrate cleanly into audit and governance workflows |
| No baseline comparison exists | new issues, regressions, and legacy issues get blended together |
| Static review and live actions are not separated | the review may contact a host nobody authorized, or run the pull request's own code on the reviewer's machine |

The design logic of `security-review` is to make "how deep should this review go, which domains are relevant, and which paths are actually exploitable?" explicit before deciding how findings should be written and what the report is allowed to claim.

## 3. Comparison with Common Alternatives

It helps to compare the skill with a few common alternatives:

| Dimension | `security-review` skill | Asking a model to "do a security review" | Manual experience-driven review |
|-----------|-------------------------|------------------------------------------|---------------------------------|
| Review-depth routing | Strong | Weak | Medium |
| False-positive suppression discipline | Strong | Medium | Medium |
| Applicability-first execution | Strong | Weak | Weak |
| Confidence and standards mapping | Strong | Weak | Medium |
| Resource lifecycle review | Strong | Medium | Medium |
| Uncovered-risk declaration | Strong | Weak | Weak |
| Machine-consumable output | Strong | Weak | Weak |
| Baseline comparison support | Strong | Weak | Medium |

Its value is not only that the report looks more audit-ready. Its value is that it turns security review from one-off issue spotting into an engineering review process with boundaries, gates, and evidence levels. This does not mean that it finds more vulnerabilities: in comparisons run in September and December 2026, the same model also found every tested vulnerability without the skill (see 6.6).

## 4. Core Design Rationale

### 4.1 Review Depth Selection Comes First

The first step in `security-review` is not vulnerability hunting. It is selecting:

- Lite,
- Standard,
- or Deep,

based on file count and trigger signals.

This is the structural axis of the skill because one of the most common review failures is not total neglect, but applying the same depth to every change. `security-review` explicitly says:

- small changes with no security-sensitive paths can use Lite,
- auth, crypto, payment, new endpoints, dependency changes, and infra changes force Standard or Deep,
- large changes, new services, new external integrations, or auth redesign push the review into Deep.

The March 2026 evaluation showed this as one of the clearest skill-only outputs: without-skill could still find important issues, but it never explained why a given review should be Lite or Standard, and therefore never made review cost or coverage boundaries explicit.

### 4.2 Lite / Standard / Deep Are Cost-Control Mechanisms, Not Just Labels

The skill does not treat review depth as a cosmetic label. Each depth changes the process:

- Lite follows only a subset of the gates,
- Standard runs the full 15-step process,
- Deep runs the full 15-step process plus extended call-graph tracing.

This matters because the cost of security review is not uniform. Lite does not mean "no review"; it means a smaller required subset of the process for genuinely low-risk changes, with Gate B/C/E skipped by scope policy and Fast Pass available when all conditions are met. Deep requires longer-path tracing beyond the immediate diff. In other words, the skill turns review intensity from an implicit judgment into an explicit control surface.

Some steps run at every depth: Gate A, the Gate D triage, the suppression filter, and Gate F. The report scales in the same way. Each of its nine sections is marked MUST, SHOULD, or MAY per depth. At Lite depth, Fast Pass replaces the full report with a condensed one when every domain and every scenario is `N/A`, the secret-pattern sweep (see 4.11) is clean, and Gate A found no call that acquires a resource. Even then, the report states the depth with its reason and includes the JSON summary and the uncovered risk list, so a harmless change still leaves an audit trail.

### 4.3 Applicability-First Execution Is Necessary

The skill forces a two-phase execution model:

- Phase 1: classify each of the 10 security domains as `Applicable` or `N/A`,
- Phase 2: run deep review and domain-specific tooling only for `Applicable` domains.

This is a critical design choice because security review is easy to drown in exhaustive checklist behavior. Applicability-first execution lets the skill decide which domains are genuinely relevant before paying the cost of deeper review and domain-specific tooling. What needs a justification is skipping a domain: each `N/A` must carry a one-line reason tied to code evidence, and a domain with a trigger signal may not be marked `N/A` at all. For example, an import of `database/sql` makes the data-access domain `Applicable`. The 11 scenario checklists are triaged in the same way.

### 4.4 False-Positive Suppression Must Be a First-Class Rule

Before publishing a finding, `security-review` requires four suppression checks:

1. an upstream guard already blocks the path,
2. the input is not attacker-controlled,
3. the sink is safely handled by framework guarantees,
4. the issue is only theoretical environmental risk without reachable path.

This is extremely important because the fastest way to erode team trust in security review is not to miss a low-priority hardening issue; it is to over-report non-findings as serious vulnerabilities. In the March 2026 evaluation, without-skill reported `/convert` as CSRF and `openAPISpecPath` as path traversal, while with-skill suppressed or reclassified them to the correct root cause.

Later comparisons did not repeat that gap. In September and December 2026, one model reviewed the same short single-file examples with and without the skill. Without it, the model reported none of the four harmless patterns under test. With it, three were also left unreported, but in the fourth the review suppressed the SSRF candidate and then reported a redirect path under the same CWE, which counts as a false positive under the scoring rules.

What the skill adds is the record. A suppressed candidate stays in the report with the number of the rule that applied, the control that blocks the path, and the residual risk. Without that entry, a reader cannot tell "examined and ruled out" from "never looked at."

### 4.5 Evidence Confidence Is Mandatory

Every finding must carry one confidence label:

- `confirmed`,
- `likely`,
- `suspected`.

This is not just formatting. It is evidence discipline. Many security reviews are not completely wrong, but they still blur "this looks bad" and "this is proven exploitable." `security-review` requires:

- stronger evidence for high-severity claims,
- `confirmed` to be supported by code and/or reproducible path evidence,
- `likely` to name the one missing runtime assumption,
- `suspected` to say clearly that the evidence is still weak.

The label describes the vulnerable path, not the worst case. The maximum impact often depends on something the review did not check. For example, whether unsafe Java deserialization leads to code execution depends on which libraries are on the classpath. In that case the finding keeps its severity and its `confirmed` label, and the impact is marked `assessed` instead of `demonstrated`, together with the unverified condition and the check that would settle it. Severity, path, and impact are kept apart on purpose. If they were merged, a review would either state an unproven "achieves RCE" as fact or downgrade a real `P0` because one detail is missing. The levels `P0` to `P3` are explained in 4.15.

In the March 2026 evaluation, without-skill had no confidence labels in any scenario, while with-skill had them in all three. That makes confidence labeling one of the skill's clearest process-level increments. There is no such result for the impact label. In the September and December 2026 comparisons, only one example required it (three more do since then), and it was missing both times. Its two JSON fields, `impact_basis` and `impact_condition`, were described only in the JSON schema, which the reviewer had not been given. That is why `SKILL.md` itself says when they are required and what they contain. No comparison has been run since that was added, so its effect has not been measured.

### 4.6 Gate A Separately Audits Constructor-Release Pairing

Gate A requires pairing analysis for every acquisition or constructor in changed code and immediately related call paths, such as:

- `New*`,
- `Open*`,
- `Acquire*`,
- `Begin*`,
- `Dial*`,
- `Listen*`,
- `Create*`,
- `WithCancel/WithTimeout/WithDeadline`,

and verifying matching cleanup such as:

- `Close`,
- `Release`,
- `Rollback/Commit`,
- `Stop`,
- `Cancel`,
- or explicit ownership transfer documented in code.

The names above are Go's. In other stacks the same question applies to their own acquisition calls, such as a pool's `connect()` or `getConnection()`.

This is a strong design choice because many security-relevant failures are not classic "user-input vulnerabilities." They are lifecycle defects that create availability or consistency risk. By making resource pairing a mandatory gate rather than an optional quality concern, the skill makes sure that every review, including a Lite one, checks whether acquired resources are released and whether transactions are committed or rolled back. The lifetime of goroutines is checked by Gate B, from Standard depth up (see below). Whether such a defect becomes a security finding depends on who can trigger it: a leak that an attacker can drive repeatedly is `P2`, one behind an authenticated or rate-limited path is `P3`, and one on a bounded one-shot path is a reliability issue.

At Standard and Deep depth, two more gates extend this check:

- Gate B asks the same question about the full resource inventory, in any stack. It adds what a list of call sites cannot show: release on both success and error paths, no deferred release inside a loop, a bounded lifetime for background tasks, and a cancel for every timeout. A and B are one question at two scopes, so resources are scanned once and reported once.
- Gate C covers third-party objects whose lifecycle rules are not obvious. The rule must be taken from the library's source or official documentation and cited. If it cannot be verified, confidence is at most `suspected` and the gap is listed as uncovered.

Session fixation shows why Gate C goes to the source. A common fix calls `store.New` after login, but with gorilla/sessions' `FilesystemStore` that call reuses the ID from the request's cookie, so the session ID planted by an attacker stays valid.

### 4.7 Gate D's 10-Domain Coverage Is the Structural Core

In every stack, the skill always routes through the same 10 domains:

1. Randomness Safety,
2. Injection & Data-Access Safety,
3. Sensitive Data Handling,
4. Secret / Config Management,
5. Transport Security,
6. Crypto Primitive Correctness,
7. Concurrency & Shared-State Safety,
8. Language-Specific Injection Sinks,
9. Static Scanner Posture,
10. Dependency Vulnerability Posture.

The numbers and names are fixed, so "Domain 7" means the same thing in a Go, Node.js, Java, or Python report, and a program that reads the result does not need a branch per language. Three rules keep it that way:

- every review reports all ten, and a domain without a stack-specific idiom is still judged against its general question,
- a concern that only one stack has, such as prototype pollution or Java deserialization, is filed under Domain 8 instead of becoming Domain 11,
- authentication, authorization, and input validation are not domains; they belong to the scenario checklists.

This is the point where the skill most clearly becomes a framework rather than a prompt. It does not assume a reviewer will naturally remember these domains on every change. Instead, it hard-codes them into the structure and then uses `Applicable/N/A` to control cost. The March 2026 evaluation tested only Go, but it also makes this explicit: without-skill was not weak at finding core vulnerabilities, but it had no systematic domain-coverage structure at all, and Gate D coverage itself was 0/3 without the skill.

### 4.8 Gate E's Second-Pass Falsification Matters

After the first-pass findings, the skill forces a second pass that asks:

- what might have been missed because the first pass focused too heavily on one exploit class,
- whether availability, consistency, lifecycle, or partial-failure paths were under-reviewed,
- whether transaction, rollback, cleanup, or idempotency-race issues were missed.

This is mature design because review bias often comes from over-fixating on the first class of issue that appears. Gate E forces the reviewer to actively challenge the first-pass conclusion rather than simply polishing it.

### 4.9 `Uncovered Risk List` as Gate F's Required Output

`security-review` explicitly requires an uncovered-risk list whether or not findings exist.

Each item must explain:

- what area was not covered,
- why it was not covered,
- what the impact would be if a defect were hiding there,
- and what follow-up action and owner suggestion make sense.

A gate that could not be executed is recorded here too, instead of being reported as passed.

This is one of the most governance-relevant parts of the skill. Many security reviews become dangerous not because they contain too few findings, but because they imply "everything important was checked." Gate F directly resists false completeness. In the March 2026 evaluation, without-skill omitted Gate F in all three scenarios, while with-skill included it every time.

The list is also kept separate from the findings. A volume cap limits how many `P2` and `P3` findings are written out in full; any others are listed in one line each under `Condensed Findings` in the findings section, never here. This list means "scope that was not inspected," and readers use it to judge coverage. A confirmed defect filed here would present a known problem as an unexamined area. `P0` and `P1` findings are always reported in full.

### 4.10 Findings Must Be Standards-Mapped Output Artifacts

Each finding must carry a standards mapping:

- one `CWE-xxx`, always; a broader class is used when nothing narrower fits,
- an OWASP ASVS requirement with its version, such as `ASVS 4.0.3 V4.2.1`, or `Mapping: TBD` with a reason.

The value here is that security-review output becomes useful not only to the immediate engineer, but also to audit, governance, and cross-team tracking. Without standards mapping, a review reads more like an opinionated memo. With mapping, it can enter compliance logs, remediation trackers, and risk registers. This was also one of the clearest skill-only differences in the March 2026 evaluation.

The version is required because ASVS 5.0.0 renumbered the chapters that 4.x used, so a bare `V4.2.1` does not say which standard it belongs to. A report uses one version throughout. When the exact requirement is unclear, `Mapping: TBD` is better than a plausible but wrong ID, because nobody would question the wrong ID in an audit.

### 4.11 The Focused Automation Gate Uses "Run What Matters, State What Was Skipped"

The skill's stance on automation is not "run every tool all the time." It is:

- always run the baseline secret-pattern sweep,
- run the stack's static and dependency scanners according to applicable domains, for example `gosec` and `govulncheck` for Go,
- run commands that execute the reviewed code, such as `go test -race`, only after the user agrees (see 4.14),
- if a tool is skipped, say exactly why.

This is practical because security automation is valuable, but tool availability, build health, and testability are not always present. The skill therefore refuses both extremes:

- pretending tools were run when they were not,
- and requiring every tool on every repository regardless of applicability.

It turns automation into evidence discipline instead of process theater.

A tool's output is also weighed before it is reported. A call trace from `govulncheck` is strong evidence. `npm audit` and `pip-audit` only show that a package is present, so their results are at most `likely` until the vulnerable function is shown to be reachable.

### 4.12 Language Extension Hooks Matter

Although `security-review` is deepest on Go, it does not bind its core method to Go alone. The skill explicitly includes extension hooks for:

- Node.js / TypeScript,
- Java / Spring,
- Python / FastAPI / Django.

The skill detects the stack from manifest files such as `go.mod`, `package.json`, `pom.xml`, and `pyproject.toml`, and loads the matching reference. The references supply evidence for the ten domains; they do not replace or renumber them. They are split by stack because the same pattern can be a vulnerability in one stack and a false positive in another. XML external entities, for example, do not work against Go's standard parser, work against Java's by default, and in Python depend on the library and its version.

This shows that the stable core of the skill is not Go syntax knowledge itself, but:

- exploitability-first review,
- depth routing,
- suppression discipline,
- uncovered-risk declaration,
- and structured output.

Go is simply the most fully developed reference path today. That separation between review-governance logic and language-specific checklists is what gives the skill long-term extensibility.

A repository with several stacks gets one coverage section per stack, and a domain that fails in any stack fails for the whole repository. A change without a language stack, such as infrastructure code or shell scripts only, is reported with `stack: none`. Domain 8 is then judged without a language reference, and that gap goes into the uncovered risk list.

### 4.13 Baseline Diff Mode Is Preserved

When previous review artifacts exist, the skill classifies findings as:

- `new`,
- `regressed`,
- `unchanged`,
- `resolved`.

When there is no earlier review, the report says `Baseline not found`.

The March 2026 evaluation did not test this mode, but it is still important because security review is rarely a one-time event. Without baseline diffing, teams cannot distinguish:

- what is new since the last review,
- what older issues got worse,
- what has actually been fixed.

So Baseline Diff Mode gives the skill continuity across repeated reviews instead of treating every security report as an isolated artifact.

### 4.14 Sending a Request or Running the Reviewed Code Needs Permission First

The review is static by default, and having a tool available does not count as authorization. Two kinds of action wait for the user:

- **Contacting a running system.** Before any request, the reviewer records whether active verification is permitted, what the target is, and who authorized it. If the user did not say so, the answer is no; a hostname in the code, a README, or a CI config is not permission. Reading and statically scanning local source is always allowed, and so are requests to `localhost` or to a container the reviewer started. A scanner may also contact its own package registry or vulnerability database without asking, as `npm audit` and `govulncheck` do, but the report must say that the tool ran online. A review that has to stay completely offline gives the tool local data instead of skipping it.
- **Executing the code under review.** A pull request is untrusted input, and commands such as `go test`, `npm install`, or a Maven build run its author's code with the reviewer's privileges. The skill asks before the first such command, prefers a throwaway container, and treats an external or fork PR as static-only until the user says otherwise.

No command is pre-approved: `allowed-tools` lists only `Read`, `Grep`, and `Glob`. An earlier version pre-approved command prefixes such as `go test -race*` and `curl*`. A check then showed that the `init()` function of a `_test.go` file ran without any prompt, and that `curl -o` could write a file. A prefix rule cannot exclude flags, so the decision now belongs to the user at the permission prompt.

A firm conclusion does not require running anything. Reading the vulnerable path from end to end in the code is enough to mark a `P0` or `P1` as `confirmed`, and the reproducer is then given as instructions marked `NOT executed`. A check that did not run is listed as uncovered risk and never reported as passed.

### 4.15 Severity Follows Reachability, Not the Presence of a Pattern

Findings are graded from `P0` to `P3`. `P0` means immediate compromise, such as remote code execution or an authentication bypass. `P1` is a strong exploit path, such as injection or IDOR. `P2` is a meaningful defense gap that is likely to become exploitable, and `P3` is a hardening improvement. Each level has a default deadline for the fix, in this order: 24 hours, 3 business days, 14 calendar days, and a planned milestone. A stricter team policy replaces these defaults.

The skill gives some patterns a default severity, but four questions outrank the default:

1. Can an attacker trigger it?
2. Does it protect a security asset, such as credentials, funds, or tenant isolation?
3. Is it already bounded upstream?
4. Is it a security defect or a reliability defect?

Without a yes to the first two, a finding may not be published as `P1` or `P2`, and a reliability defect goes to the hardening suggestions instead of the findings. The default is not a ceiling either: a pattern that is usually `P2` becomes `P1` or `P0` on an unauthenticated payment path.

Tool results and suppression comments follow the same reasoning. A data race is always a defect to fix, but it is `P1` when it affects permissions or balances, and `P3` or reliability-only when it affects a metrics counter. A `//nolint:gosec` comment without an explanation is judged by the rule it hides, not by the missing explanation.

The purpose is to prevent over-reporting. If every missing `http.MaxBytesReader` becomes a finding, readers learn to ignore the report. When severity depends on infrastructure the reviewer cannot see, such as a body limit at the gateway, the skill looks for that control in the repository. If it cannot find one, it reports the lower severity and states the assumption.

### 4.16 Change Origin Decides Whether a Finding Should Block the Merge

Every finding states its origin:

- `introduced`: the defect is in code this change added or modified, and it must be fixed before merge,
- `pre-existing`: the defect is in unchanged code that the review reached through call paths, and by default it becomes a follow-up issue,
- `uncertain`: the diff does not show where the defect came from; the reviewer checks `git blame`, and the finding counts as `introduced` if that does not settle it.

This is a different question from baseline status. Baseline status compares with the previous review; origin compares with the current diff.

By default a `pre-existing` finding does not block the merge, because a change should not be held up by unrelated debt. That is a recommendation to the owning team, not a statement that the risk is acceptable. The default no longer applies when the finding is a `P0` or an actively exploited `P1`, when the change widens the exposure, when this merge is what ships the defect, or when the defect is in the same file or function that is being modified.

### 4.17 The JSON Summary Is Computed by Rule and Checked

Every report includes a JSON block for CI, and `references/report-schema.json` defines its shape. Three rules let a CI job rely on it:

- **`summary.pass` is computed, not judged.** It is `false` whenever a `P0` or `P1` is open or a domain fails. A signed risk acceptance does not turn it back to `true`, so nobody can silence the CI gate by adding an entry to the register.
- **Undefined fields are rejected.** An earlier example carried `"score": "10/14"`, but nothing defined the denominator, so no consumer could use the value.
- **The numbers must add up.** The counts must match the listed findings, and a `P0` or `P1` may never be hidden in the overflow count. JSON Schema cannot express these rules, so `scripts/report_validator.py` checks them. The tests and the script that scores finished reviews (see 4.19) call the same function, because two copies of the rules could drift apart.

### 4.18 References Load by Depth and Stack, and Second Copies of Rules Are Avoided

`SKILL.md` holds the process and the rules that drive it, and the details live in reference files. The output contract, for example, has its own file so that it can grow without crowding out the review process. The loading guide in `references/reference-index.md` decides which files a review reads:

- every review reads `authorization-and-policy.md` and `scenario-checklists.md`,
- a Go review at Standard or Deep depth also reads `go-secure-coding.md`; Lite does not, because the gates that need it are skipped,
- a Node.js, Java, or Python review reads its own `lang-*.md` file,
- the collection of Go examples in `go-patterns.md` is read only for scenarios marked `Applicable`.

The skill also avoids second copies of its rules. `references/security-review.md` used to repeat the severity, suppression, and SLA rules, and the two copies stopped matching: `SKILL.md` had four suppression rules and the copy listed three. That file now holds only supplementary aids and says that it is not normative. The secret sweep was merged for the same reason. The per-stack copies disagreed with each other, so one tested command now serves every stack. A little repetition is deliberate: `SKILL.md` restates two rules of the output contract: the cap on the findings section and the computation of `summary.pass`. Getting either of them wrong invalidates the report.

### 4.19 Code Examples Are Executed, and Finished Reviews Can Be Scored

In a security skill, an example labelled GOOD that is unsafe or does not compile is the worst kind of defect, because readers copy it. The skill once told reviewers to set `xml.Decoder.MaxDepth`, a field that has never existed in any Go version. The tests of the time did not notice, because they only looked for expected text in the documents. Most code blocks in the references are therefore exact copies of tested source files. The tests fail if the two differ, and they run the source to prove what the label says, for example that the SSRF guard refuses the cloud metadata address. Every copied block carries a `bind` marker; a block without one is only an illustration and should not be copied as a verified fix.

These tests show that the skill is written correctly, not that a review driven by it is good. A separate test layer, the forward eval, covers the second question. It scores a finished review of code whose answer is known, in all four stacks. Each stack has both a real vulnerability and a harmless pattern that looks like one, because a reviewer that flags everything would pass a test that measures only detection. By default the suite tests only the scoring script, using prepared good and bad reviews. Scoring a live model has to be switched on, and the suite reports it as skipped when it did not run.

## 5. Problems This Design Solves

Combining the current `SKILL.md`, key references, and the evaluation report, the skill solves the following problems:

| Problem type | Corresponding design | Practical effect |
|--------------|----------------------|------------------|
| Review depth is uncontrolled | Review Depth Selection | Small changes are not over-reviewed; risky ones are not under-reviewed |
| N/A coverage is noisy and expensive | Applicability-First Execution | Triage happens before deep review |
| False positives are common | False-Positive Suppression Rules | Candidates are ruled out by a stated rule, and the reason stays in the report |
| Harmless patterns are rated too high | Four calibration questions | Severity reflects whether an attacker can reach the defect |
| Evidence strength is unclear | Evidence Confidence + impact label | Separates confirmed from likely or suspected, and demonstrated impact from assessed impact |
| Resource lifecycle issues get missed | Gates A, B, and C | Improves coverage of response-body, transaction, connection, and goroutine risks |
| Security-domain coverage is unsystematic | Gate D 10-Domain | The same ten domains are reported in every stack |
| Reports imply false completeness | Gate F Uncovered Risk List | Makes blind spots explicit |
| A review could act without permission | Active Verification Authorization Gate | Requests and code execution wait for the user |
| Old defects block unrelated changes | Change Origin Classification | Pre-existing findings become follow-up issues by default |
| Security reports are hard to govern | CWE/OWASP mapping + JSON summary | Better for audit, CI, and tracking |

## 6. Key Highlights

### 6.1 It Turns Security Review into an Exploitability-First Process

This is not just "more checklist coverage." It begins by asking whether the path can actually be exploited.

### 6.2 Review-Depth Routing Is One of Its Most Visible Structural Strengths

Lite, Standard, and Deep bind review cost to change risk. That is one of the biggest things missing from default model behavior.

### 6.3 Its False-Positive Suppression Is Critically Important

A report that also flags harmless code teaches its readers to ignore it. `security-review` therefore checks every candidate against four suppression rules before publishing, and keeps the ones it rules out in the report together with the reason.

### 6.4 Gates A, D, and F Form a Clear Governance Loop

Gate A handles lifecycle pairing, Gate D handles domain coverage, and Gate F handles uncovered-risk declaration. Together they reduce the chance of "formal-looking but actually incomplete" review. All three also run at every depth, although Lite performs only the triage part of Gate D.

### 6.5 Its Output Contract Is Built for Downstream Governance

Confidence, CWE/OWASP mapping, baseline status, and JSON summary make the result useful beyond the immediate conversation.

### 6.6 Its Real Increment Is Process Discipline More Than Vulnerability Discovery

The base model is not weak at finding core issues, so the skill's value lies mainly in the review process. Two evaluations show this:

- March 2026, three Go scenarios: 40 of 40 assertions passed with the skill and 20 of 40 without it. Of the 20 failures, 18 came from missing parts of the report: review depth, confidence labels, CWE/OWASP mapping, domain coverage, JSON output, and the uncovered risk list. On the quality of the analysis itself the two were close, with 13 of 13 and 12 of 13.
- December 2026, twelve short single-file examples in four stacks, one run each: the expected result was reached in 11 of 12 with the skill and in all 12 without it. A review with the skill took 4 to 12 times as long, and 7 of its 12 reports passed every check in the scoring script, which also covers severity, false-positive suppression, and report format.

What the skill measurably adds is a report that can be audited: suppression records, domain coverage, reproducers marked as not executed, and version-pinned mappings. It found no additional vulnerabilities in the short examples, and those were too short to show whether it helps with call paths across files or with repository context. In other words, the skill's real value is review governance.

## 7. When to Use It — and When Not To

| Scenario | Suitable | Reason |
|----------|----------|--------|
| Sensitive changes in auth, input handling, secrets, payments, or APIs | Very suitable | Trigger signals and multi-domain coverage are strong |
| Go, Node.js/TypeScript, Java, or Python services, or infra-related changes | Very suitable | Every stack uses the same ten domains and has its own reference; containers and CI have their own checklist |
| Reviews that need audit traceability | Very suitable | Confidence, mapping, JSON, and Gate F are highly useful |
| Benign or low-risk changes | Suitable | Lite + Fast Pass can control review cost |
| Quick informal checking for obvious issues only | Not always | Full structured output may be heavier than needed, though Lite usually still has value |
| Contexts that do not need structured outputs at all | Not always optimal | A plain review may sometimes be enough |
| General Go code review | No | Use `go-review-lead`; this skill covers security only |
| Testing a staging or production system | Only with explicit authorization | The default is static review, and production also needs an agreed change window |

## 8. Conclusion

The real strength of `security-review` is not that it can produce more lines that sound like security findings. It is that it systematizes the engineering judgments that security review most often distorts: choose depth based on risk and scope, decide which domains are actually applicable, use suppression discipline to control false positives, use confidence and standards mapping to control claim strength, wait for permission before contacting a running system or executing the reviewed code, and then use Gate F to say explicitly what the report did not cover.

From a design perspective, the skill embodies a clear principle: **the key to a high-quality security review is not making the report longer, but making every finding carry an exploit path, making every uncovered area visible, and making the review know what it looked at, what it skipped, and why.** That is why it is especially well suited to engineering security review, audit traceability, and structured remediation workflows.

## 9. Document Maintenance

This document should be updated when:

- the Review Depth logic, Evidence Confidence rules, Suppression Rules, Gate A-F definitions, Change Origin Classification, Scenario Checklists, Active Verification Authorization Gate, Focused Automation Gate, Standards Mapping, or Output Contract in `skills/security-review/SKILL.md` change,
- key rules in `skills/security-review/references/authorization-and-policy.md`, `output-contract.md`, `report-schema.json`, `go-secure-coding.md`, `scenario-checklists.md`, `severity-calibration.md`, `anti-examples.md`, `security-review.md`, `reference-index.md`, or the language-specific references change,
- key supporting conclusions in `evaluate/security-review-skill-eval-report.md` or `evaluate/security-review-skill-eval-report.zh-CN.md` change,
- or a new live comparison is recorded in `skills/security-review/scripts/tests/forward_eval/LIVE_RESULTS.md`.

Review quarterly; review immediately if the depth-routing logic, suppression rules, authorization gate, Gate D / Gate F requirements, or standards-mapping rules of `security-review` change substantially.

## 10. Further Reading

- `skills/security-review/SKILL.md`
- `skills/security-review/references/authorization-and-policy.md`
- `skills/security-review/references/output-contract.md`
- `skills/security-review/references/report-schema.json`
- `skills/security-review/references/reference-index.md`
- `skills/security-review/references/go-secure-coding.md`
- `skills/security-review/references/go-patterns.md`
- `skills/security-review/references/lang-nodejs.md`
- `skills/security-review/references/lang-java.md`
- `skills/security-review/references/lang-python.md`
- `skills/security-review/references/scenario-checklists.md`
- `skills/security-review/references/severity-calibration.md`
- `skills/security-review/references/anti-examples.md`
- `skills/security-review/scripts/report_validator.py`
- `skills/security-review/scripts/tests/COVERAGE.md`
- `skills/security-review/scripts/tests/forward_eval/LIVE_RESULTS.md`
- `evaluate/security-review-skill-eval-report.md`
- `evaluate/security-review-skill-eval-report.zh-CN.md`
