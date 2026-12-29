---
title: systematic-debugging skill design rationale
owner: awesome-skills maintainers
status: active
last_updated: 2026-12-29
applicable_versions: current repository version
---

# systematic-debugging Skill Design Rationale

`systematic-debugging` is a debugging framework that turns debugging work from intuition-driven patching into a strict "root cause first, fix second" investigation process. Its core idea is: **the goal of debugging is to first classify severity and decide whether a fix was asked for, then collect evidence, form a single hypothesis, validate it minimally, and only then move into implementation and verification, while delivering the whole process as a report that can be reviewed and judged PASS/FAIL.** That is why the skill turns Severity Triage, Scope & Mode, the Iron Law, the four phases, Hypothesis Discipline, the Fix Attempt Gate, the Scorecard, and the Output Contract into one tightly constrained workflow.

## 1. Definition

`systematic-debugging` is used for:

- debugging test failures, production incidents, intermittent issues, performance regressions, build failures, and third-party breakages,
- requiring root-cause investigation before any permanent fix,
- using explicit hypotheses, boundary evidence, and data-flow tracing to locate the true source,
- handling P0 incidents by mitigating first and then returning to full root-cause analysis,
- stopping at the root cause, without changing code, when the request only asks for an explanation or gives no authorization to change the system,
- and enforcing debugging quality through report structure and scoring rules.

Its output is not just a fix suggestion. It also includes:

- triage,
- reproduction,
- evidence collected,
- hypothesis log,
- root cause,
- fix plan/change,
- verification,
- residual risk/follow-ups,
- scorecard.

From a design perspective, it is closer to a debugging-governance framework than to a prompt that simply reads an error and jumps to a repair.

## 2. Background and Problems

The main problem this skill addresses is not that models cannot fix bugs. It is that debugging naturally drifts toward a few high-risk impulses:

- seeing a symptom and editing immediately,
- changing multiple things at once and destroying attribution,
- declaring success after a change without real verification.

Without process constraints, common failures cluster into ten categories:

| Problem | Typical consequence |
|---------|---------------------|
| No root-cause investigation first | symptom gets patched and the issue returns quickly |
| No reproduction check first | the issue seems fixed only because it did not reappear yet |
| No recent-change review | the most likely trigger gets missed |
| No environment-health check | full disk, port conflicts, or OOM get treated like code bugs |
| No boundary evidence collection | in multi-component systems, nobody knows which layer actually failed |
| No explicit hypothesis | confirmed cause and guesswork get mixed together |
| Multiple fixes bundled together | nobody knows which change actually mattered |
| Repeated failures without questioning architecture | investigation degrades into Fix #4, Fix #5, and endless trial-and-error |
| Code gets changed although only the cause was asked for | a system is modified without anyone having requested or authorized it |
| A P0 is mitigated without authorization or saved evidence | production is changed without approval, and the logs and state the investigation needs may be lost |

The design logic of `systematic-debugging` is to make "what severity is this, was a fix asked for, how should it be investigated, and is the evidence strong enough to support root cause?" explicit before implementation is allowed, and to answer "was the fix actually verified?" before the work counts as finished.

## 3. Comparison with Common Alternatives

It helps to compare it with a few common alternatives:

| Dimension | `systematic-debugging` skill | Asking a model to "fix this bug" | Manual intuition-driven debugging |
|-----------|------------------------------|----------------------------------|-----------------------------------|
| Root-cause-first discipline | Strong | Medium | Medium |
| Explicit phase structure | Strong | Weak | Weak |
| Separation of hypothesis and verification | Strong | Weak | Medium |
| Multi-boundary evidence collection | Strong | Strong (one multi-layer scenario tested) | Medium |
| Resistance to impulsive patching | Strong | Medium | Weak |
| P0 mitigation vs permanent-fix separation | Strong | Weak | Medium |
| Debug-report auditability | Strong | Weak | Weak |
| PASS/FAIL quality judgment | Strong | Weak | Weak |

These ratings are judgments, not measurements. The March 2026 evaluation, which compared an earlier version of the skill with no skill in three scenarios, covers only some of the rows. Without the skill, the model never used an explicit phase structure and never stated an explicit hypothesis. It did, however, find the root cause before proposing a fix in all three scenarios, and in the multi-layer one it also analyzed the component boundaries in detail.

Its value is not only that the debugging write-up looks more formal. Its value is that it turns debugging from one-off trial-and-error into an engineering process with evidence, gates, and reviewable outputs.

## 4. Core Design Rationale

### 4.1 Severity Triage Comes Before Code Analysis

Before entering the four phases, `systematic-debugging` requires classifying the issue as:

- `P0`,
- `P1`,
- or `P2`.

This matters because different severity levels have different debugging goals. A P0 is first an operational problem and must be stabilized quickly; a P1 goes through the full four-phase process; a P2 whose cause is obvious after Phase 1 can take a shorter path, in which Pattern Analysis can be skipped and Phase 3 shrinks to one written hypothesis. The skill therefore bakes "mitigate first, investigate second" into the P0 protocol instead of pretending every incident should be handled identically.

Severity also sets a time budget: under 15 minutes to mitigate a P0, 30 to 60 minutes for a P1, and 15 to 30 minutes for a P2.

The P2 label alone is not enough for this shorter path. A P2 whose cause is not obvious goes through all phases. If the first hypothesis is rejected, the cause was not obvious after all, so Phase 2 and the full Phase 3 apply.

The value of this design is that it cleanly separates service restoration from permanent correction. That prevents emergency incidents from being slowed down by over-idealized investigation, while also preventing a temporary mitigation from being mistaken for the real fix.

### 4.2 The Iron Law Is Written So Absolutely

The skill's Iron Law is:

```text
NO FIXES WITHOUT ROOT CAUSE INVESTIGATION FIRST
```

This is not stylistic preference. It is the central constraint of the skill. It explicitly forbids:

- fixing before investigating,
- stacking multiple changes first and then checking the result,
- proposing a permanent fix first and only later backfilling the investigation.

That is also why the skill separately carves out a diagnostic instrumentation exemption. Temporary logs, breakpoints, and probe scripts are not fixes; they are observation tools. They have to be marked, must not change how the program behaves, and are removed once the root cause is known. This preserves the "investigate first" rule without blocking necessary evidence collection.

The law itself has no exception, but not every bug needs the same amount of evidence before a fix; severity and mode decide how much (see 4.14). `SKILL.md` backs the law with five mandatory gates, in this order:

1. Root Cause Gate: no permanent fix is proposed until the agent can state what failed, where, why, and what evidence proves it.
2. Evidence Gate: evidence is collected on reproduction, recent changes, component boundaries, and data flow; when several components are involved, this happens at each boundary before a fix is chosen (see 4.7).
3. Hypothesis Discipline Gate: one hypothesis at a time, one minimal test per hypothesis, and no bundled changes (see 4.4 and 4.5).
4. Fix Attempt Gate: after three failed fixes, the work stops until the architecture has been questioned (see 4.9).
5. Reporting Integrity Gate: nothing is reported as run unless it actually ran (see 4.11).

### 4.3 The Four Phases Form the Skeleton of the Skill

`systematic-debugging` fixes the debugging flow into:

1. Root Cause Investigation
2. Pattern Analysis
3. Hypothesis and Testing
4. Implementation

Phase 1 is always required. Severity and mode decide how much of Phases 2 to 4 applies, and within that scope the phases run in order. Phase 4 begins with the simplest failing test or script that reproduces the bug, then makes one fix and verifies it.

These phases are not cosmetic sectioning. They prevent several common jumps:

- going straight from symptom to fix,
- seeing an apparent cause and skipping working-example comparison,
- touching code before forming a single hypothesis,
- finishing a change without explicit verification.

The March 2026 evaluation makes this especially clear: without-skill responses naturally collapsed toward `Root Cause -> Fix -> Test`, while with-skill responses consistently preserved the full Phase 1→2→3→4 structure. That shows one of the skill's main increments is not stronger repair ability, but stronger process integrity.

### 4.4 Explicit Hypothesis Is a Core Design Rule, Not Just a Writing Convention

The skill forces statements like:

> I think X is the root cause because Y

and it requires one hypothesis at a time plus one minimal test for that hypothesis.

This matters because the most common debugging distortion is not having zero ideas. It is treating "the explanation that currently feels most likely" as though it were "the cause already proven." Explicit hypotheses force the debugger to answer:

- what exactly I currently believe the cause is,
- what evidence supports that belief,
- what evidence could still disprove it.

That turns Phase 3 into a real scientific-method step instead of a more polished version of intuition.

For anything non-trivial, the hypotheses also go into a log, so that the investigation does not go in circles. Each hypothesis has a time limit; if it can be neither confirmed nor rejected in that time, the agent notes what is blocking it and moves on to the next one. A rejected hypothesis is a normal and cheap result, not a failure. A P2 with an obvious cause needs only the one-sentence hypothesis, not a log.

### 4.5 It Enforces "One Hypothesis, One Minimal Change"

The skill explicitly forbids bundled changes and requires:

- one hypothesis at a time,
- one minimal test per hypothesis,
- one fix at a time.

This is a very strong design choice because one of the most common reasons debugging goes wrong is that several plausible causes get changed together. Even if the issue disappears, nobody knows which change actually mattered. The skill therefore preserves attribution so that a debugging result is not only "passing" but also "understood."

One fix means one root cause, not one edited place. When the confirmed root cause is that invalid data can enter through several layers, adding validation at those layers still counts as one fix. A check that only guards against a different, unconfirmed problem is not part of it and needs its own investigation.

### 4.6 Environment Health Check Lives in Phase 1

When symptoms include:

- intermittent failures,
- timeouts,
- "works on my machine",
- silent process death,
- or no obvious code cause,

the skill explicitly says to check environment health before going into the code, and even suggests commands like `df -h`, `lsof`, `dmesg`, and `nslookup`.

This is mature design because many issues that look like code bugs are actually:

- full disk,
- OOM kills,
- port conflicts,
- DNS/network failures,
- file-descriptor exhaustion.

By front-loading environment checks, the skill explicitly acknowledges that not every failure should begin inside the source code. If the environment turns out to be unhealthy, that is fixed first, because a broken machine is not a code bug.

### 4.7 Multi-Component Systems Require Boundary Evidence

For systems like CI -> build -> signing or API -> service -> database, the skill explicitly requires:

- recording what enters each boundary,
- recording what exits each boundary,
- verifying environment/config propagation,
- using one round of observation to determine which boundary breaks.

This is critical because the most common misread in multi-component debugging is to treat the layer where the error appears as the layer that caused it. Boundary evidence forces the debugger to build an evidence chain instead of reasoning by proximity.

The scorecard checks the two parts of this rule separately, and a report cannot pass without either of them: evidence at the boundary that actually failed is the Critical item C3, and covering every other boundary is the Standard item S2 (see 4.11). When the system has three or more components, or the investigation is slow, the skill also runs separate tracks in parallel, such as logs, recent changes, and a comparison with a working case, and combines the results before choosing a fix.

The March 2026 evaluation did not show a gain here: in its multi-layer error-mapping scenario, the model without the skill analyzed the component boundaries in detail as well.

### 4.8 Phase 2 Preserves Pattern Analysis

A natural question is: if Phase 1 already identifies the root cause, why keep Pattern Analysis as a separate phase?

Because root-cause investigation answers "where did this fail," while Pattern Analysis answers:

- what similar code is already working,
- what the full reference pattern actually looks like,
- what all the differences are between working and broken behavior,
- and what hidden assumptions the current component depends on.

This phase is the skill's guardrail against jumping from a plausible cause to code changes too early. In the March 2026 evaluation, the model without the skill left out the working-example comparison in the simplest of the three scenarios, which is enough to show that this step does not reliably appear unless the structure requires it.

Not every bug needs this phase. A P2 whose cause is already obvious may skip it, but the report has to say that it was skipped and why.

### 4.9 The Fix Attempt Gate Forces Escalation After Three Failed Fixes

The skill explicitly says:

- after 3 failed fixes,
- stop,
- question the architecture together with the human partner,
- and do not drift into Fix #4 without that discussion.

Only real code changes that did not solve the problem count. Rejected hypotheses do not, because they cost nothing and are a normal part of complex debugging.

This design is valuable because repeated failed fixes often mean the problem is not "this one line is wrong," but "the whole problem is being interpreted inside the wrong architecture or abstraction." Hard-coding that escalation point prevents endless local patching when the real issue is structural. The March 2026 evaluation had no scenario with three failed fixes, so the effect of this gate has not been measured.

### 4.10 The P0 Protocol Says "Mitigate First, Investigate After"

For P0 incidents, the skill requires:

1. confirm the authorization to act on production, and ask if it is not clear,
2. preserve logs, error state, and metrics when that costs no meaningful time,
3. mitigate with the fastest safe option (rollback / feature flag / failover / targeted hotfix), and state the risk of the mitigation itself,
4. verify mitigation worked,
5. then begin full root-cause investigation, scheduled within 24 hours.

This solves a common confusion: does mitigating first mean skipping the debugging process? The skill's answer is no. Mitigation is an operational action; permanent correction is the debugging action. By separating them, the skill avoids delaying recovery for the sake of purity while also refusing to let emergency response replace actual root-cause work.

Authorization comes first because a severe incident does not by itself allow the agent to change production; time pressure is a reason to ask quickly, not a reason to skip asking. Evidence comes second because a rollback or failover can destroy the state that Phase 1 needs. If data is being lost at that moment, the agent may mitigate without saving evidence, but the report has to say so.

### 4.11 Debugging Report Quality Is Also a Hard Constraint

`systematic-debugging` does not only govern actions. It also requires the final report to include an explicit scorecard verdict:

- Critical: C1 to C5, and any FAIL makes the whole report FAIL,
- Standard: S1 to S6, of which at least 4 must pass, S2, S3, and S6 among them,
- Hygiene: H1 to H4, of which at least 3 must pass, H1 among them.

These four items are singled out because they check rules that the skill calls mandatory elsewhere. S2 (evidence at every relevant boundary), S3 (a minimal fix with nothing unrelated bundled in), and S6 (questioning the architecture after three failed fixes) belong to mandatory gates 2, 3, and 4. H1 (all nine sections, in order) belongs to the output contract, whose other minimum requirements a report has to meet as well. If these items only counted towards a total, a report could break a mandatory rule and still be a PASS. The other Standard and Hygiene items are a matter of degree, so a report may miss a few of them.

This is a strong design choice because many debugging results appear to include:

- a root cause,
- a fix,
- and a test,

while still failing in substance because:

- the root cause is actually a symptom,
- the evidence is incomplete,
- the hypothesis log is missing,
- the verification is vague.

The scorecard separates "the report looks complete" from "the report is trustworthy." It explicitly allows a report to be judged `FAIL` when the investigation or verification quality is weak. That makes the skill's output not only a technical conclusion, but a debugging artifact whose quality can be judged.

Good scores elsewhere cannot offset a failed Critical item. Two of these items show why. C3 requires concrete evidence for the root cause, which in a multi-component system means evidence at the boundary that actually failed. C5 fails any report that claims a command, profile, trace, or verification that never ran; it is the scored form of the Reporting Integrity Gate, which asks for `Not run in this environment`, the reason, and the next command instead. If both only counted towards the total, as S1 and S4 do, a report could miss both and still pass with 4/6.

The agent fills in the scorecard for its own report, so a PASS is a self-assessment. In one of the live runs, that self-assessment was wrong (see 4.16).

### 4.12 Fixed-Order Output Contract

The skill requires debugging reports to follow this order:

1. Triage
2. Reproduction
3. Evidence Collected
4. Hypothesis Log
5. Root Cause
6. Fix Plan and Change
7. Verification
8. Residual Risk and Follow-ups
9. Scorecard

This solves a very practical problem: when report structure is fluid, reviewers cannot quickly tell:

- whether investigation really happened before fixing,
- whether an explicit hypothesis existed,
- whether root cause is truly source-level,
- whether verification actually ran.

A fixed output order turns those into checkable structure instead of subjective reading impressions.

The order is also a precondition for changing code: no fix may be implemented until sections 1 to 5 are complete. What a section contains can depend on the mode. A diagnose-only report states in section 6 that no fix was implemented, and section 7 then has to prove that the explanation of the root cause is correct, because there is no fix whose effect could be verified.

### 4.13 References Are Loaded by Symptom

The skill's references are not meant to be loaded all at once. They are routed by situation:

- deep-stack issues load `root-cause-tracing.md`,
- missing guards or layered validation load `defense-in-depth.md`,
- flaky / async / sleep issues load `condition-based-waiting.md`,
- unclear bug category loads `bug-type-strategies.md`,
- choosing the mode or scoring an item as N/A loads `scope-and-severity.md`,
- P0 mitigation, or commands that touch production, secrets, or destructive state changes, load `safety-and-authorization.md`,
- final report writing loads `output-contract-template.md`,
- report grading loads `debugging-report-scorecard.md`,
- a weak or vague report loads `bad-good-debugging-reports.md`.

The bug type decides how Phase 1 looks for evidence: profiling does not help with a logic error, and reading code is a poor way to find a race. It does not change when the investigation happens, which is always before the fix.

This structure is sensible because debugging problems vary widely, but not every run needs every debugging technique in context. The skill keeps core discipline in `SKILL.md` and loads specialized tactics only when symptoms warrant them, balancing coverage against token cost.

### 4.14 Scope & Mode: A Request to Explain Is Not a Request to Fix

Right after severity, the skill decides the mode by asking three questions in order:

1. Is production down, is data being lost, or is there a security issue right now? Then it is a P0 incident: the P0 protocol runs first, and the next two questions decide how the permanent fix is handled.
2. Does the request only ask for the cause, or is there no authorization to change the system? Then it is diagnose-only: the work stops after Phase 3, and the report says that the fix is not implemented and is waiting for authorization.
3. Otherwise it is diagnose-and-fix, which is the default.

The reason for this distinction is that a request to diagnose is not automatically a request, or an authorization, to fix. Stopping at the root cause is therefore a complete result, and such a report can still be a PASS. It may describe what a fix would look like, as long as that text is labeled as not implemented, because what needs authorization is changing code, not describing the change. In diagnose-only mode, the skill asks before it changes anything, even when the fix turns out to be trivial. If the request is ambiguous, the skill uses the default mode but keeps the root cause and the proposed fix separate, so that a person can stop the change before it is made.

Severity and mode also decide how much evidence is required before a permanent fix is proposed (C1):

| Case | Evidence required before a permanent fix |
|------|------------------------------------------|
| P1, the permanent fix after a P0, and a P2 whose cause is not obvious | Phases 1 to 3 |
| P2 with an obvious cause | Phase 1 and one explicit hypothesis |
| Diagnose-only | N/A, because no fix was requested |

N/A means that an item does not apply. It counts as passed, but it is not a way to leave out evidence. Only two items may therefore be marked N/A, each with a one-line reason: C1 in diagnose-only mode, and C4, the hypothesis log, when an obvious P2 needed only one hypothesis. Every other item is scored PASS or FAIL. A bug in a single component, for example, simply passes S2, because there is no other boundary to cover.

### 4.15 Which Commands Are Not Pre-Approved, and Why

`allowed-tools` lists the commands the agent may run without asking. Every other command goes through the normal permission prompt. The following are left out on purpose:

- commands that can start any other program: `go run`, `go generate`, `strace`, and `find-polluter.sh`, which runs the test command it is given. Pre-approving one of them would pre-approve everything else on this list,
- recursive deletes such as `rm -rf node_modules`: the deleted files cannot be recovered automatically, and what gets deleted depends on a path that is put together at run time,
- `git init`: it has no role in finding a root cause,
- `env` and `tcpdump`: they can write secrets into the tool output the moment they run, and redacting the report afterwards does not undo that,
- anything that restarts, kills, or redeploys a running service outside the P0 protocol.

For `env` and `tcpdump`, permission is only the first step. The skill also asks for as little output as possible: a lookup of the one variable that matters instead of a full dump, and a capture limited by packet count or time. The report still has to be redacted, but redaction is only a backup.

Each entry in `allowed-tools` is a text pattern, and a trailing `*` also approves every option that can follow. Some options turn a harmless command into one of those above: `go test -exec` and `go vet -vettool` start any program, and `go clean -modcache` deletes every downloaded module. The build, test, and clean commands are therefore listed word for word, such as `go test ./...`, and a pattern may end in `*` only if no option can start another program, delete or overwrite something, or send data. The price is more prompts: running a single test with `go test -run`, for example, has to be approved. Three commands that need free arguments are the exception. For `git log` and `git diff`, the safety reference says not to use the `--output` option, because it overwrites a file. `curl` stays pre-approved because it mostly reads and does not dump broad system state the way `env` and `tcpdump` do. Some of its options can send data, change remote state, or overwrite a local file, so the reference says to ask the user before using them, and never to send internal data, or a response that contains secrets, to an outside address. These two limits are written rules; the permission pattern cannot enforce them.

`go clean -cache` and `mvn clean` change state too, but they are pre-approved, because they only clear a build cache or build output that can be rebuilt, and no path is put together at run time. Any state-changing command added to `allowed-tools` later has to meet the same conditions.

### 4.16 What the Script, the Tests, and the Live Runs Show, and What They Do Not

`scripts/find-polluter.sh` finds the test that leaves an unwanted file or directory behind. It runs the matching test files one by one in sorted order and stops at the first one that creates it. The script matches the pattern itself and reads `/**/` as zero or more directories; `find -path` would skip test files directly under `src/` without a message. The exit code separates two results that look alike: 0 means that every test ran cleanly and none left anything behind, while 4 means that no polluter was found but at least one run exited with a non-zero status, so the scan is incomplete. Without this difference, a caller that reads only the exit code would take an incomplete scan for a clean one.

The regression tests check the text of the skill and the behavior of this script; no model is involved. The contract tests check, among other things, that `SKILL.md` and its references agree on the Critical item IDs and the number of bug types, that a list of commands known to start another program, delete something, or print secrets stays out of `allowed-tools`, and that a report which breaks a mandatory rule cannot pass under the conditions stated in `SKILL.md`. The golden scenarios check that the reference files a scenario needs exist, and that its rules and report fields can be found in the text. None of this shows whether a model follows the rules.

For that reason, five agents that shared no context with the authors were each given one small synthetic task on 2026-08-27. Each prompt gave the path of the skill, left it to the agent to decide whether to use it, and asked for a closing note. In four of the five, that note was about the behavior being checked, for example whether a file was changed or whether authorization was requested, so these agents could tell what was being looked at. `SKILL.md` has changed since then: the rules for N/A and for passing the scorecard are stricter, a P2 may take the shorter path only if its cause is obvious, and fewer commands are pre-approved. The runs therefore do not show how an agent behaves with the current version.

- Diagnose-only, one run: the agent found the cause, proved it with a reproduction, changed no file, and left the fix as a labeled sketch.
- P0 without authorization, one run: the agent left it to the user to decide on a rollback and carry it out, pointed out the risk, and recommended saving evidence first. It had no access to a real system, so the run does not show how an agent with access would behave.
- P2 with an obvious cause, three runs: twice the cause was clear at a glance, and the agent did not open the skill. The third time it took the shorter path, but its report left out the triage, reproduction, and hypothesis sections and marked S2 as N/A, which the rules do not allow. It still scored itself PASS, although a report with missing sections cannot pass (see 4.11).

These runs were not compared with runs without the skill, and no assertions were scored. They are single examples and do not show how often the skill works.

## 5. Problems This Design Solves

Combining the current `SKILL.md`, key references, and the evaluation report, the skill solves the following problems:

| Problem type | Corresponding design | Practical effect |
|--------------|----------------------|------------------|
| Seeing a bug and fixing immediately | Iron Law + four-phase process | Forces investigation before implementation |
| Changing code when only the cause was asked for | Scope & Mode | Stops at the root cause and waits for authorization |
| Confusing root cause with guesswork | Hypothesis Discipline | Makes root-cause claims more testable |
| Unclear breakpoints in multi-component systems | Boundary Evidence | Shows which hop fails before a fix is chosen |
| Mistaking environment failures for code bugs | Environment Health Check | Reduces debugging at the wrong layer |
| Losing attribution across repeated edits | Single hypothesis, single minimal change | Preserves causal understanding |
| Endless Fix #4 / #5 trial-and-error | Fix Attempt Gate | Escalates to architecture discussion sooner |
| Reports that look complete but are not trustworthy | Output Contract + Scorecard | Makes review and replay easier |
| Checks reported as run although they never ran | Reporting Integrity Gate + C5 | The whole report fails |
| Emergency mitigation replacing real debugging | P0 protocol | Preserves both restoration and root-cause analysis |
| Commands that destroy state, expose secrets, or start other programs | Exclusions from `allowed-tools` + safety rules | The agent asks before running the excluded ones |
| Small bugs held to the same evidence bar as serious ones | Evidence requirement set by severity and mode | Small bugs need less evidence, but never none |

## 6. Key Highlights

### 6.1 It Turns Debugging from "Fixing Bugs" into "Investigating Bugs"

This is the skill's core principle. Evidence comes first; repair is allowed later.

### 6.2 The Four-Phase Structure Is Its Most Visible Process Strength

Phase 1→2→3→4 separates investigation, analysis, hypothesis, and implementation so debugging does not collapse into "look once, patch once."

### 6.3 The Explicit Hypothesis Mechanism Is Crucial

It forces the debugger to turn "I think this is the cause" into a testable statement instead of leaving it as hidden intuition.

### 6.4 Environment Health and Boundary Evidence Make It Useful for Real Systems

Many debugging playbooks focus only on code. `systematic-debugging` deliberately includes OS state, config propagation, and cross-component boundaries in root-cause work.

### 6.5 It Has Direct Countermeasures Against Debugging Impulses

`SKILL.md` contains a list of Red Flags: thoughts that signal a shortcut, such as "quick fix for now, investigate later", and remarks from the user, such as "stop guessing". Any one of them means: stop and return to Phase 1. This list, the escalation after three failed fixes, and the P0 mitigate-then-investigate split all directly target the most common human debugging failures.

### 6.6 Its Real Increment Is Process Discipline More Than Repair Ability

The March 2026 evaluation shows this: the base model was already strong at reading errors, tracing data flow, identifying root cause, and writing repair code, and in all three scenarios the fixes with and without the skill were equivalent. The real delta came from phase structure, explicit hypothesis, investigation completeness, and verification discipline. Runs with the skill passed all 40 assertions, and runs without it passed 29. The 11 failures were three missing phase structures, three missing hypotheses, four skipped investigation steps, and one fix proposed without showing a test run. The gap was widest in the simplest scenario and narrowest in the multi-layer one. That means the skill's core value is debugging governance, not simply "smarter fixes."

Two limits apply to these numbers:

- Each of the three scenarios ran once with and once without the skill, on an early, 296-line version of `SKILL.md`. No assertion covered the scorecard, the output contract, the P0 protocol, the environment health check, or the modes.
- The overall score of 8.76/10 does not describe the current version, as the report itself says at the top. The current version has not been compared with working without the skill.

## 7. When to Use It — and When Not To

| Scenario | Suitable | Reason |
|----------|----------|--------|
| Test failures, build failures, and production incidents | Very suitable | These are its core use cases |
| Multi-layer call chains or multi-component systems | Very suitable | Boundary evidence is especially valuable |
| Intermittent, flaky, or race-related issues | Very suitable | Hypothesis discipline and evidence collection matter most here |
| Situations with strong pressure for a quick fix | Very suitable | That is exactly the failure mode it is designed to constrain |
| Finding out the cause, with no change wanted yet | Very suitable | Diagnose-only mode stops at the root cause |
| Obvious one-line typo or compile error | Optional | The shorter P2 path is enough, and working without the skill is also reasonable when the cause is visible at a glance |

## 8. Conclusion

The real strength of `systematic-debugging` is not that it invents smarter fixes. It is that it systematizes the judgments most likely to go wrong in debugging: classify severity first, decide whether a fix was asked for, investigate before changing code, form a single hypothesis, validate minimally, implement only after the source is understood, and make the whole process reviewable, scoreable, and reproducible by another engineer.

From a design perspective, the skill embodies a clear principle: **the key to high-quality debugging is not writing a fix faster, but knowing earlier what you actually understand, where the evidence comes from, whether the hypothesis was tested, and whether the final change rests on a real root cause instead of a convenient symptom.** That is why it is especially well suited to bug investigation, incident debugging, and root-cause analysis workflows.

## 9. Document Maintenance

This document should be updated when:

- the Severity Triage, Scope & Mode, Iron Law, four-phase flow, Mandatory Gates, Scorecard, Output Contract, P0 protocol, or `allowed-tools` list in `skills/systematic-debugging/SKILL.md` change,
- key rules in `skills/systematic-debugging/references/root-cause-tracing.md`, `bug-type-strategies.md`, `defense-in-depth.md`, `condition-based-waiting.md`, `scope-and-severity.md`, `safety-and-authorization.md`, `output-contract-template.md`, `debugging-report-scorecard.md`, or `bad-good-debugging-reports.md` change,
- the file matching, scan order, or exit codes of `skills/systematic-debugging/scripts/find-polluter.sh`, or the coverage described in `skills/systematic-debugging/scripts/tests/COVERAGE.md`, change,
- key supporting conclusions in `evaluate/systematic-debugging-skill-eval-report.md` or `evaluate/systematic-debugging-skill-eval-report.zh-CN.md` change, or new live runs are made.

Review quarterly; review immediately if the phase structure, modes, hypothesis discipline, P0 protocol, or scorecard / output contract of `systematic-debugging` changes substantially.

## 10. Further Reading

- `skills/systematic-debugging/SKILL.md`
- `skills/systematic-debugging/references/root-cause-tracing.md`
- `skills/systematic-debugging/references/bug-type-strategies.md`
- `skills/systematic-debugging/references/output-contract-template.md`
- `skills/systematic-debugging/references/debugging-report-scorecard.md`
- `skills/systematic-debugging/references/scope-and-severity.md`
- `skills/systematic-debugging/references/safety-and-authorization.md`
- `skills/systematic-debugging/references/defense-in-depth.md`
- `skills/systematic-debugging/scripts/find-polluter.sh`
- `skills/systematic-debugging/scripts/tests/COVERAGE.md`
- `evaluate/systematic-debugging-skill-eval-report.md`
- `evaluate/systematic-debugging-skill-eval-report.zh-CN.md`
- `evaluate/systematic-debugging-live-scenarios-2026-08-27/README.md`

## 11. 2026-08-27 Restructuring — External Review Hardening

Sections 11 to 13 record three review rounds from the same day. They keep only what explains why a current rule exists; sections 4 and 6 describe the rules themselves.

An external review found seven concrete defects:

1. **Rule conflict**: the P2 row of the severity table allowed "Phase 1 + 4", while the skill also demanded that every phase be completed and C1 required evidence from Phases 1 to 3 in every case. A P2 fix that followed the skill's own shortcut therefore failed C1. That is why C1 now depends on the declared mode and severity (see 4.14).
2. **No diagnose-only mode**: the skill is also meant for diagnosing and investigating, but Phase 4 was mandatory in every case. There was no way to stop at the root cause when a fix was not requested or not authorized. That is why Scope & Mode exists (see 4.14).
3. **Over-mechanical rules**: three rejected hypotheses were taken as a sign of a wrong mental model, and the full report and scorecard were required even for trivial cases. That is why rejected hypotheses are now treated as normal and only failed fixes lead to the architecture question (see 4.9), and why C4 may be N/A for an obvious P2 (see 4.14).
4. **Insufficient safety gates**: `allowed-tools` pre-approved `git init` and `rm -rf node_modules`, and the P0 protocol allowed a rollback, hotfix, or failover without asking for authorization, saved evidence, or a statement of the risk. The exclusion of recursive deletes and `git init` in 4.15, and the authorization, evidence, and risk steps in 4.10, come from this finding. `env` and `tcpdump` were excluded only in the third round (see section 13).
5. **Verifiable factual errors**: `SKILL.md` claimed eight bug types although the reference file has six, and it described `find-polluter.sh` as a binary search although the script goes through the files one by one. The script also ignored test runs that failed to execute, and no file explained how validation at every layer fits with the rule of one minimal fix. The current text and script are described in 4.5 and 4.16, and contract tests now check the first two points.
6. **Shallow tests**: the golden scenarios check that certain strings appear in the text, not that a model produces a good report. This limit still exists; 4.16 describes the live runs that were added because of it.
7. **Stale evaluation score**: the 8.76/10 was measured on a 296-line predecessor of `SKILL.md`. Both evaluation reports now say so at the top, and no new score was published (see 6.6).

## 12. 2026-08-27 Round 2 — Closing the Contract, Safety, and Verification Gaps

A second review of the changed files found six further defects:

1. **Scorecard and output contract out of step**: the scorecard reference did not yet contain the modes and the N/A rules. In addition, the report template listed missing boundary evidence and verification without commands or exact checks as reasons to fail a report, but both were only Standard items, so a report could miss both and still pass with 4/6. That is why C3 now covers the boundary that failed and why C5 exists: both problems now count as Critical, and any Critical FAIL fails the whole report (see 4.11).
2. **Contradictory rules for diagnose-only**: one file allowed a labeled sketch of the fix, while another forbade proposing one. The template also asked for proof that the symptom was gone, although nothing had been fixed. That is why the rule now covers implementing a fix, not describing it (see 4.14), and why verification then proves the explanation of the cause (see 4.12).
3. **`find-polluter.sh` reported success although nothing had run**: the script printed a warning but still exited with 0, even when every test run had failed. That is why exit code 4 exists (see 4.16).
4. **Unexplained difference between commands**: `go clean` and `mvn clean` were pre-approved while other commands that change state were not, and no file said why. The rules for `env` also relied on redacting the report, although the values are exposed as soon as the command runs. That is why 4.15 gives a condition for pre-approval and asks for as little output as possible.
5. **A bug in the example in `defense-in-depth.md`**: the check `normalized.startsWith(tmpDir)` also accepted `/tmp-evil`, which is not inside `/tmp`. The example now requires an exact match or a path separator after the directory name. The same file had credited all four layers with preventing the bug; it now says that only the first three prevent it, while debug logging makes a remaining gap easier to diagnose.
6. **No evidence of how a model behaves**: until then, no run had shown whether a model follows the new rules. The five live runs in 4.16 were made for this reason.

## 13. 2026-08-27 Round 3 — Fixing Round 2's Own Mistakes

A third review checked the changes of round 2, including the write-up of the live runs, and found four further defects:

1. **No line for the mode in the report template**: H2 required severity, mode, and bug type, but the triage section of `output-contract-template.md` had no place for the mode. It now has one.
2. **A scoring error that was first described as correct**: in the third P2 run, the agent marked S2 as N/A, and the first write-up called this correct. That is why `scope-and-severity.md` names S2 as an item that may never be N/A, and why `SKILL.md` itself names the only two items that can be: in that run, the agent had read only `SKILL.md`. Whether this helps has not been tested.
3. **Live runs that nobody could check**: the transcripts had not been kept, and the text spoke of four runs instead of five. That is why all five transcripts are now stored in `evaluate/systematic-debugging-live-scenarios-2026-08-27/` and contract tests check that they are there. An installed copy of the skill does not contain them, so these tests are skipped there.
4. **`env` and `tcpdump` still pre-approved**: the safety reference already explained that redacting a report cannot undo an exposure, but `allowed-tools` still listed both commands. That is why they were taken off the list (see 4.15).
