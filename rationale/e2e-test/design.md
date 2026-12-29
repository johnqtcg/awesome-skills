---
title: e2e-test skill design rationale
owner: awesome-skills maintainers
status: active
last_updated: 2026-12-29
applicable_versions: current repository version
---

# e2e-test Skill Design Rationale

`e2e-test` is an execution framework for end-to-end testing around critical user journeys. Its core idea is: **an E2E task should first establish which journey is worth covering, whether the current environment is actually runnable, which runner fits the repository, whether the result is strong enough to count as stable, and whether the final deliverable is reusable for the team and CI.** That is why the skill turns task classification, repository fact discovery, environment gating, runner selection, stability validation, side-effect control, and structured delivery into one explicit workflow. Generated Playwright code is also checked by a script that ships with the skill before it is reported.

## 1. Definition

`e2e-test` is used for:

- selecting high-value user journeys for E2E coverage,
- creating or updating Playwright tests,
- using Agent Browser for exploration and reproduction,
- handling flaky-test triage,
- designing E2E CI gates,
- using a repository's native test runner in non-JavaScript projects.

Its output is not only test code. It also includes:

- task type and runner-selection rationale,
- environment and configuration status,
- the covered journey or the failure under triage,
- executed commands and execution status,
- artifact locations,
- next actions.

When the result is meant for CI or downstream tooling, it must append a machine-readable JSON summary. If the task generated code, it must also report files created or updated, and for scaffold-only output it must include skip conditions or TODO markers.

## 2. Background and Problems

The main problem this skill solves is not "teams do not know how to write browser scripts." It is that real E2E work usually breaks down in three places at once:

- the testing target is vague, so no one knows which journeys are worth automating;
- the environment and dependencies are incomplete, but the result is still presented as runnable;
- a single passing run is treated as proof of stability, while exploratory findings never become durable assets.

Without a clear framework, failures usually cluster into ten categories:

| Problem | Typical consequence |
|---------|---------------------|
| Every browser task is treated as Playwright code generation | Repositories without Node.js / Playwright get forced into the wrong toolchain |
| Environment, account, and dependency checks never happen first | URLs, users, feature flags, and sandbox assumptions are guessed |
| No execution-integrity discipline | Output reads as if it was run even when it was not |
| A single pass is treated as stability | Flaky defects are incorrectly marked fixed |
| Side effects are not constrained | Tests hit real payments, notifications, or production-like data |
| Exploration and code generation are disconnected | Agent Browser findings never become long-term value |
| Structured delivery is missing | Tests, triage reports, and CI strategies are hard to compare or review |
| Playwright-specific detail is over-applied | Non-JS repositories inherit irrelevant context and decision noise |
| Versions and platforms are never checked | Generated code calls APIs that the installed Playwright does not have, or targets an app that Playwright cannot drive |
| A run completes but did not test what it claims | CI passes after running a single test marked `.only`, or a test that read an unset variable is reported as skipped |

The design logic of `e2e-test` is to answer "is this worth doing, can it be done safely, and what is the right way to do it?" before deciding what code or report should be produced.

## 3. Comparison with Common Alternatives

Before looking at the internals, it helps to compare the skill with a few common alternatives:

| Dimension | `e2e-test` skill | Asking a model to "write an E2E test" | Manual exploration or ad hoc scripts |
|-----------|------------------|---------------------------------------|--------------------------------------|
| Journey-value selection | Strong | Weak | Weak |
| Environment / config gating | Strong | Weak | Weak |
| Runner selection and degradation | Strong | Medium | Weak |
| Execution integrity | Strong | Weak | Weak |
| Stability proof | Strong | Weak | Weak |
| Side-effect control | Strong | Weak | Weak |
| Exploration-to-code bridge | Strong | Medium | Weak |
| Structured delivery | Strong | Weak | Weak |
| CI integration friendliness | Strong | Medium | Weak |

Its value is not only that it can produce tests. Its value is that it turns E2E work into an auditable, reusable, governable engineering process.

## 4. Core Design Rationale

### 4.1 It Classifies the Task Before Writing Code

The first step in the Operating Model is to classify the task:

- new journey coverage,
- flaky triage,
- failed CI investigation,
- exploratory browser reproduction,
- test architecture or CI gate design.

This matters because these tasks may all be called "E2E," but they serve very different goals.

- New journey coverage emphasizes maintainable code.
- Flaky triage emphasizes reproduction, classification, fix, and quarantine decisions.
- CI gate design emphasizes triggers, artifacts, secrets, and execution tiers.
- Exploratory reproduction emphasizes quickly finding the real user path and stable selectors.

Without explicit classification, tool choice, output shape, and quality expectations all get mixed together.

### 4.2 Repository Fact Discovery Comes Before Judgment

The skill requires `scripts/discover_e2e_needs.sh` before gate decisions, invoked as `bash ${CLAUDE_SKILL_DIR}/scripts/discover_e2e_needs.sh` from the target repository's root. The script ships with the skill, not with the repository under test, and a bare `scripts/…` path from the target repository names that repository's own directory. The discovery step lets the skill detect:

- whether Playwright is installed, and in which version,
- whether another E2E runner, such as Cypress, is already in use,
- Node.js and framework signals,
- whether the repo contains a Go, Python, or Rust web service and existing E2E tests,
- whether `E2E_BASE_URL`, `E2E_USER`, and `E2E_PASS` have a value, are only declared, or are missing, and whether the Playwright or Cypress config sets a base URL,
- environment files, dev-server commands and port, CI platform, and related tooling.

This is important because one of the most common E2E mistakes is making assumptions about the repository. Scripted discovery matters because it:

- turns repository state into evidence before runner and gate choices,
- makes the rationale reproducible instead of situational,
- prevents the whole workflow from starting on a false premise.

That is one of the clearest ways the skill goes beyond a prompt that merely says "inspect the repo first."

Two parts of the script's report are designed to avoid wrong conclusions:

- **The version is the one that runs.** The script reads the installed `@playwright/test` first, then the lockfile, and only then the lower bound of the range in `package.json`, and it reports which of these it used. A project that declares `^1.25.0` may have a much newer version installed. Judging by the declared range would withhold `getByRole` from a project that has it.
- **`blockers` and `unknowns` are kept apart.** A blocker means that no runnable test can be produced, for example because nothing shows where the base URL comes from. An unknown is only something to confirm first. A base URL in the Playwright or Cypress config is one example, because someone still has to confirm that it points at the right environment. A missing test account is another, because a public site needs no login. Counting unknowns as blockers produces false `blocked` verdicts for public pages and non-JS projects. A setting that is commented out is no evidence. The config that `npm init playwright` writes contains `baseURL` only as a comment, so a project in that state still has no base URL.

### 4.3 Agent Browser and Playwright Form a Dual-Runner Model

`e2e-test` does not treat Agent Browser and Playwright as interchangeable. It separates them intentionally:

- Agent Browser is preferred for exploration, reproduction, screenshots, and understanding real interactions.
- Playwright is preferred for committed, repeatable, CI-ready automated coverage.

That is a strong design choice because real E2E work usually has two phases:

- first understand how the user journey actually behaves and where it breaks,
- then convert that validated understanding into durable code.

If the workflow starts directly in Playwright, it often writes code before understanding the real page behavior. If it stays only in Agent Browser, the knowledge stays ephemeral. The dual-runner model connects discovery and durable automation instead of forcing one tool to do both jobs badly.

### 4.4 It Supports Native Runners vs. Forcing Playwright Everywhere

Even though `e2e-test` prefers Playwright for maintainable browser automation, it explicitly states that non-JS projects should use the repository's native test framework rather than installing Playwright just to fit the skill. All five Mandatory Gates still apply, whichever runner is chosen.

The March 2026 evaluation, made on an earlier version of the skill, tested this on a pure Go web project. Each of its three scenarios ran once with the skill and once without it. With the skill, the model chose the Go HTTP client path instead of generating Playwright by default. Without the skill, the model made the same choice in all three, so the choice itself is not what the skill added. What it added was a recorded reason for the choice, which reviewers can check.

The same thinking applies when a JavaScript repository already uses another E2E runner, such as Cypress. The discovery script then suggests that runner, because adding a second framework alongside one already in use is usually the wrong recommendation. A Cypress config without `cypress` in `package.json` does not settle the question, so the script lists it under `unknowns` for the user to confirm.

That shows the skill is not trying to promote one tool. It is trying to produce the strongest deliverable the current environment can honestly support. This makes it much more engineering-oriented than a generic "Playwright-style" prompt.

### 4.5 Configuration Gate and Environment Gate Must Come Early

The first two Mandatory Gates solve two different problems:

- the Configuration Gate checks variables, accounts, feature flags, and dependencies;
- the Environment Gate checks whether local, preview, staging, or CI is actually runnable.

These gates cannot be merged or deferred, because:

- having configuration does not mean the environment is safe or ready,
- having an environment does not mean accounts and dependencies are available,
- either kind of ambiguity makes any later "runnable test" claim unreliable.

The skill is explicit here: if required values are missing, do not guess them. Produce a guarded scaffold with `test.skip` and TODO markers when that is still useful, or stop and report the blockers.

The Configuration Gate also separates knowing a name from having a value. It marks every variable, account, flag, and dependency with one of four states:

| State | Meaning | Consequence |
|-------|---------|-------------|
| `available` | A non-empty value exists now | Usable |
| `declared` | The name is known, but nothing here supplies a value | Not usable until the runtime source is confirmed |
| `missing` | No evidence that the project uses it | Scaffold or stop |
| `unknown` | Not inspected yet | Inspect before deciding |

`declared` is the state most easily mistaken for `available`. An entry in `.env.example` proves that a variable is expected, not that it has a value. If the two are treated as the same, a suite that cannot run is reported as ready.

The gate has two more rules:

- The skip guard must cover every variable the suite needs. If it checks only the user name, an unset password still reaches the page and shows up as a login failure instead of a missing setting.
- The skill reports the state of a variable and never prints its value, because CI logs, screen recordings, and agent transcripts all capture stdout.

### 4.6 Execution Integrity Is a Hard Requirement in E2E Work

`e2e-test` requires the output to say `Not run in this environment` when nothing actually ran, together with the reason and the next commands. If something did run, it must report:

- the command,
- the target environment,
- the pass/fail status,
- the artifact locations.

This is especially important in E2E work because it is easy for readers to confuse three very different states:

- code was generated,
- tests were executed,
- stability was actually validated.

The skill's Execution Integrity Gate keeps those states separate. That is one of its most important design contributions.

The skill applies the same rule to its own examples. The pass counts, timings, and trace paths in `golden-examples.md` are invented to show the shape of a report. The file says so before the first example, because copying one of them into a real answer would fabricate evidence.

### 4.7 The Stability Gate Explicitly Rejects "One Pass = Stable"

The Stability Gate states that a single pass is not proof of reliability for critical journeys or flaky failures. It requires repeat runs, traces, screenshots, and environment evidence before concluding:

- the bug is fixed,
- the test is stable,
- the failure is only infrastructure-related.

This is especially important in flaky triage, where the skill requires a full sequence:

- reproduce,
- classify,
- fix,
- quarantine only with an owner, tracking issue, and removal deadline when needed.

Quarantine is temporary. The test keeps running in CI without gating, it leaves quarantine only after at least 20 consecutive stable runs, and a missed deadline is escalated instead of silently extended.

In the March 2026 evaluation, flaky triage showed the largest gap between the runs with and without the skill. The gap was not in finding the root cause, where the two runs were comparable. The run without the skill left out several things that the skill requires, including a reproduction command with repeated runs, repeated passes before the test is called stable, an artifact plan, quarantine rules, and checks on configuration, execution status, and side effects.

So the skill contributes a triage methodology, not just a list of repair ideas.

The CI strategy takes the same view of retries: they may be increased only for known infrastructure problems, not to hide a product bug. It also separates a blocking PR gate for critical journeys from a nightly lane that runs a wider browser matrix, accessibility sweeps, and visual regression.

### 4.8 The Side-Effect Gate Must Remain Separate

E2E tests naturally touch real-world side effects, such as:

- creating or mutating real records,
- triggering payments,
- sending notifications,
- crossing irreversible workflow boundaries.

That is why `e2e-test` keeps the Side-Effect Gate as a separate mandatory layer. The default posture is safe behavior, with destructive operations requiring explicit approval or isolation.

This is crucial because E2E work is much closer to real system behavior than unit testing. Without an explicit side-effect gate, "test automation" can cross directly into "real operation." For a payment form in an iframe, for example, sandbox mode must be confirmed before anything runs.

The gate is prose, and `allowed-tools` only auto-approves; it never forbids. So the tool surface is cut to match the gate instead of contradicting it. Only Agent Browser's observing commands (`snapshot`, `screenshot`, `wait`) are pre-approved. `open`, `click`, `fill`, `select` and `evaluate` act on whatever environment the browser has open, so each goes through a permission prompt where the user sees the step and its target. `npm ci` / `npm install` run the repository's lifecycle scripts and also prompt. An earlier `agent-browser*` grant let every state-changing browser action run silently, which is exactly the surface this gate exists to control.

Playwright commands are narrowed in the same way: only `test`, `show-report`, `show-trace`, and `--version` are pre-approved. `npx playwright install` prompts, because it downloads browsers and, with `--with-deps`, installs OS packages. A broad `npx playwright*` pattern would approve the install command, and also `npx playwright-<any npm package>`, which `npx` downloads and runs. `curl` is not pre-approved, and `npm run` is pre-approved only for scripts whose names begin with `test:e2e` or `e2e`. A `curl` pattern would allow a POST to any host, and a general `npm run` pattern would allow every script in the target repository's `package.json`. The permission tests do more than compare the patterns with a ban list. They also run concrete commands through the patterns, because the text of a pattern does not show what it really approves.

### 4.9 The Agent Browser Bridge Is an Explicit Rule

`e2e-test` does not treat Agent Browser as a one-off helper. It explicitly requires bridge steps:

- record the environment and entry URL,
- record the command sequence,
- save milestone screenshots,
- identify stable selectors or semantic targets,
- translate the validated flow into Playwright assertions and helpers.

This is valuable because the common failure in exploratory work is not inability to find the issue. It is inability to preserve what was learned in a structured way. The bridge solves a knowledge-transfer problem: it turns exploration into maintainable automation assets.

### 4.10 References Are Loaded Selectively by Scenario

The reference structure in `e2e-test` is very intentional:

- `checklists.md` and `environment-and-dependency-gates.md` are always loaded,
- Playwright-only references are loaded only for JS / Playwright projects, and the large `playwright-deep-patterns.md` is opened only at the section that is needed,
- Agent Browser workflows are loaded only when browser exploration is involved,
- `anti-examples.md` is loaded only for a mistake that is not among the core cases in `SKILL.md`,
- `golden-examples.md` is loaded only when shaping the final report.

The core cases stay in `SKILL.md`, and the extended catalog does not repeat them, because loading both files used to mean reading the same cases twice.

This is a strong design choice because the skill covers a broad range of E2E work. If every Playwright detail, Agent Browser workflow, and golden example were loaded every time, two things would happen:

- irrelevant detail would drown non-matching repositories,
- the highest-value gate and decision rules would lose salience.

Selective loading allows the skill to stay broad without turning simple scenarios into context-heavy noise.

### 4.11 The Quality Scorecard Is a Governance Interface, Not Decoration

The Quality Scorecard splits quality into `Critical`, `Standard`, and `Hygiene`, and it explicitly allows Playwright-specific items to be marked `N/A` for non-Playwright runners. Items are numbered by tier: C1–C4, S1–S6, and H1–H4. Any failed Critical item fails the whole scorecard.

That is a mature design for three reasons:

- it turns "what good E2E work looks like" into a reviewable checklist,
- it avoids incorrectly punishing non-JS projects with Playwright-only criteria,
- it integrates naturally with CI, review, and triage workflows.

Because of this, the skill is useful not only for generating tests, but also for E2E governance.

The Standard and Hygiene bars are ratios of applicable items, rounded up (⌈⅔ n⌉ and ⌈¾ n⌉), printed as a lookup table so the count is read, not computed. The earlier fixed `≥ 4/6` contradicted the N/A rule it sat next to. A Go HTTP suite, where S1 (accessible selectors) and S4 (trace, screenshot, and video settings) never apply, has at most four applicable Standard items, so it had to pass all of them, and one more N/A item put the bar out of reach. The skill's own Go golden example had three applicable items and still reported PASS. With every row applicable the ratios reproduce the old bars (4/6, 3/4), so a full Playwright suite is held to the same standard as before.

Part of the scorecard is checked by a script. For Playwright output, the skill requires running `scripts/lint_e2e_spec.py` on the spec before reporting. The script looks for fixed sleeps (C1), test data shared between tests (C2), hard-coded URLs and credentials (C3), environment variables without a skip guard, or with one that runs too late (the only part of C4 that it checks), fragile selectors (S1), UI tests without assertions (S3), serial mode without a stated reason (S5), and vague test names (H2). Auth strategy (S2), artifact settings (S4), mock boundaries (S6), shared helpers (H1), CI strategy (H3), and repeat runs (H4) need repository and CI context that it cannot see, so the model still assesses them. It also runs three checks that are not scorecard items:

| Check | Finding | Effect |
|-------|---------|--------|
| W1 | A network wait starts after the action that triggers the response, so a fast response is missed | `STANDARD` finding |
| L1 | `test.info()` is called while the file loads, so the file runs no tests | Overall FAIL |
| F1 | A `.only` was left in, so only the focused tests run | Overall FAIL |

The rules prefer a miss over a false alarm, so a clean report is weaker evidence than a report with findings. Both the script and `SKILL.md` state this limit, because a linter that overclaims is worse than no linter: its clean report gets read as a pass.

### 4.12 Output Contract for Humans and Tooling

The Output Contract always requires 9 human-readable fields, and machine-readable JSON must be appended when the result is meant for CI or downstream tooling. If code was generated, the output must also include files created or updated, plus skip conditions or TODO markers for scaffold-only results.

Those two layers serve different needs:

- for humans, structured output answers "what is the current state, what is missing, and what should happen next?";
- for automation, JSON answers "can this result be consumed directly by pipelines, reporting, or governance systems?"

The evaluation report makes this difference very clear: the base model could still produce good content, but without standardized structure or JSON summaries it could not provide the same cross-task governance value.

### 4.13 Shipped Examples Are Verified by Execution, Not Only by Reading

A skill that ships examples teaches by example as well as by rule, so an example that breaks a rule teaches the opposite of that rule. The GOOD TypeScript examples therefore go through the first two checks below, and the third check grades what a model writes after reading the skill. Each one answers a different question:

| Check | Question | Limit |
|-------|----------|-------|
| `lint_e2e_spec.py` over every GOOD example | does it break a rule that the linter rates `CRITICAL`? | heuristic; cannot see through helpers |
| `verify_examples_load.py` (opt-in, real Playwright) | does the file load at all? | not a type check, not a browser run; skips examples that depend on a sibling file |
| live skill-output eval (opt-in, real model) | does a model following the skill produce a passing answer? | one sample per fixture; no without-skill arm yet |

The last two are opt-in because they need npm and network access, or a model. The regression script ends by naming every layer it did not run, because a green line that hides a skipped layer reads as coverage it is not. The CI examples have their own check in the regression suite. It runs their steps up to the test command, with stand-ins for `npm` and `curl`, and requires that the app answers before the tests start.

The second check exists because the first was not enough. Anti-example 3 shipped a GOOD fix with `test.info()` at file scope. That throws during collection, so the file runs zero tests, and the linter passed it. Reading code cannot settle what a runtime does at load time. The linter now has an L1 check for this shape, but the load check is the one that would have caught it without anyone knowing the shape in advance.

Which blocks count as GOOD is decided by their **label** (`BAD:` / `GOOD:` above the fence, `// WRONG` / `// CORRECT` segments inside it), never by searching nearby prose. A block without a label counts as GOOD. The earlier selector skipped any block with a BAD marker in the 200 characters before it. That window always contains the BAD block a GOOD fix is paired with, so all seven SKILL.md anti-example fixes were never graded. That is how the crashing example went unnoticed. One function now owns the split, and both the linter self-check and the load check use it.

The first two attempts at the live eval graded the harness, not the skill. Three defects had to be fixed: missing isolation flags; user-level plugin hooks injecting the launching session's context into the child; and a prompt that never said the run was tool-less. Isolation is therefore part of what the eval measures, and it is pinned by offline tests. After the fixes, all three fixtures passed in October 2026. That shows that a model following the skill can produce passing answers. It does not show that the skill adds anything over the same model without it, because that comparison has not been run.

### 4.14 Generated Code Must Match the Version and Platform It Runs On

Besides the five Mandatory Gates, the skill has a Version and Platform Gate, which applies before any Playwright code or config is recommended. It settles two questions.

**Which APIs the project has.** A test that calls an API missing from the installed Playwright throws at run time. The skill therefore lists the version in which commonly used APIs first appeared, for example 1.27 for `getByRole` and 1.29 for `expect(...).toPass()`, and what to use below that version. The installed version comes from the discovery script (see 4.2). When it cannot be determined, the skill targets the oldest plausible version and says so in the Output Contract. Node.js needs one more distinction, because a version that meets Playwright's install requirement can still be outside its supported list. Such a project is reported as runnable but unsupported.

**Whether Playwright fits the platform.** Native iOS and Android apps have no browser to drive, so the skill routes them to Detox, Maestro, or Appium. Tauri apps render in the operating system's webview, which Playwright cannot attach to, so they go to WebdriverIO with `@wdio/tauri-service`. Electron and React Native Web stay with Playwright. When Playwright does not fit, the skill says so, names the right tool, and stops, because a plausible-looking Playwright suite for a Tauri app is worse than no answer.

### 4.15 A Completed Run Does Not Prove That It Tested What It Claims

The Execution Integrity Gate covers what a report says, and the Stability Gate covers how often a test has passed. A run can also be real, and even pass, without testing what it appears to test. The skill guards against three known cases:

- **A leftover `.only`.** Only the focused tests run, and CI still passes. The linter reports it as F1 before the commit, and `forbidOnly: !!process.env.CI` in the config baseline makes the CI run fail. There are two guards because either one can be missing.
- **A skip guard that runs too late.** A guard in `afterEach` or `afterAll` stops nothing, because the test body has already read the unset value. A failure is still reported, but a run that passed is relabelled as skipped, so its result is lost. Inside a test or a hook, a guard stops only what stands below it. A guard in `beforeEach` does not stop a `beforeAll` hook, which has already run, or the after hooks, which still run, and a guard in `beforeAll` does not stop `afterAll`. A hook that uses the variable there needs a check of its own. Guards therefore belong at file or describe level, or first in the test body or in a `beforeEach` / `beforeAll` hook. The linter reports a guard that runs too late.
- **A silent fallback to localhost in CI.** With `E2E_BASE_URL` unset, the run would start a local server and pass against an environment nobody meant to test. The config baseline throws an error instead. When the variable is set, the baseline assumes that the app already runs there and starts nothing, so a CI job that tests its own checkout starts the app itself and waits for it.

The guard rule is a claim about how Playwright behaves at run time, so it is measured, not assumed. `scripts/verify_hook_semantics.sh` installs Playwright and runs a real suite for each place where a guard can stand. It needs network access, so it is not part of the regression run, and it has to be run again when the targeted Playwright version changes.

## 5. Problems This Design Solves

Combining the current `SKILL.md`, references, scripts, and evaluation report, the skill addresses the following engineering problems:

| Problem type | Corresponding design | Practical effect |
|--------------|----------------------|------------------|
| E2E task types get mixed together | Task classification | Switches among coverage, triage, CI design, or exploratory reproduction paths |
| The wrong runner is chosen | Discovery script + Runner Selection Guidance | Uses repository facts to choose Playwright, Agent Browser, or a native runner |
| Generated code does not fit the project's version or platform | Version and Platform Gate | Uses only APIs that the installed Playwright has, and routes Tauri and native mobile apps to other tools |
| Missing config is presented as runnable | Configuration Gate | Produces runnable tests, guarded scaffolds, or blockers honestly |
| Environment readiness is vague | Environment Gate | Separates local / preview / staging / CI decisions and stop conditions |
| Output sounds executed when it was not | Execution Integrity Gate | Distinguishes generated, executed, and validated states |
| One passing run is treated as enough | Stability Gate + Flaky Test Policy | Adds repeat runs, traces, and quarantine discipline |
| A run completes but did not test what it claims | Linter + guard placement rule + config baseline | Reports a leftover `.only`, a skip guard that runs too late, and a CI run without a base URL as errors |
| Real-world side effects are ignored | Side-Effect Gate | Constrains destructive and irreversible flows |
| Exploration does not become durable code | Agent Browser Bridge | Converts exploratory findings into maintainable automation |
| Reports are hard to compare or automate | Output Contract + optional JSON | Supports both team collaboration and CI/tooling consumers |

## 6. Key Highlights

### 6.1 It Turns E2E Work into a Full Execution Framework

The center of `e2e-test` is not one testing library. It is the end-to-end workflow connecting journey selection, runner choice, environment readiness, stability proof, and final delivery.

### 6.2 It Handles Environment Adaptation and Honest Degradation Well

It does not assume that every E2E task should end in Playwright. It requires repository facts first, and then produces the strongest result the environment can actually support.

### 6.3 It Is Especially Strong for Flaky Triage

In the March 2026 evaluation, its largest advantage was in flaky triage. The advantage was not in finding the root cause, which the base model also did. It was in the proof the skill asks for: reproduction with repeated runs, repeated passes before a test counts as stable, and quarantine only with an owner and a deadline.

### 6.4 It Balances Exploration Speed with Long-Term Maintainability

Agent Browser handles fast exploration and reproduction. Playwright or the repository's native framework handles durable committed code. That division prevents exploratory learning from staying trapped in one-off sessions.

### 6.5 Its Structured Output Fits Test Governance Naturally

Task type, runner choice, environment gate, config status, executed commands, artifacts, next actions, plus required JSON in CI / tooling contexts and file/skip metadata when code is generated together create a shape that is easy for teams to review, for CI to consume, and for governance systems to summarize.

### 6.6 Selective Loading Keeps a Large Skill Practical

`e2e-test` has a large reference surface, but it avoids mandatory full loading. The "always load + scenario-specific load" pattern is one of the reasons a complex skill like this can stay useful in day-to-day work.

## 7. When to Use It — and When Not To

| Scenario | Suitable | Reason |
|----------|----------|--------|
| Automating critical user journeys | Yes | This is the core use case |
| Flaky test triage | Yes | This scenario showed the largest gap in the March 2026 evaluation |
| Designing E2E CI gates | Yes | Structured output, artifacts, and execution tiers fit well |
| Exploring first, then converting to durable automation | Yes | Agent Browser Bridge is designed for this |
| E2E work in non-JS web projects | Yes | It supports native runners and honest degradation |
| Native mobile or Tauri desktop apps | No | Playwright cannot drive them; the skill names the right tool and stops |
| Purely visual design review | No | That is outside automated journey value |
| Load or performance testing | No | That is not the skill's purpose |
| Work that requires guessed private accounts, secrets, or endpoints | No | The skill explicitly forbids that behavior |

## 8. Conclusion

The real strength of `e2e-test` is not that it prefers Playwright or knows how to use Agent Browser. It is that it systematizes the parts of end-to-end testing most likely to become unreliable: classify the task first, collect repository facts through discovery, run configuration, environment, execution-integrity, stability, and side-effect gates, choose the right runner, check generated specs with a script, and then deliver the result in a structure that works for both humans and systems.

From a design perspective, the skill embodies a very clear principle: **the value of E2E work is not only that a journey was covered, but that the coverage is real, the judgment is honest, the result is reusable, and failures can be governed.** That is why it is especially well suited to critical journeys, flaky triage, and CI gate design.

## 9. Document Maintenance

This document should be updated when:

- the runner strategy, Mandatory Gates, Version and Platform Gate, Output Contract, Quality Scorecard, or CI Strategy in `skills/e2e-test/SKILL.md` change,
- key rules in `skills/e2e-test/references/checklists.md`, `environment-and-dependency-gates.md`, `agent-browser-workflows.md`, `golden-examples.md`, `anti-examples.md`, or the Playwright references change,
- the detected fields, verdict logic, or report shape in `skills/e2e-test/scripts/discover_e2e_needs.sh` change,
- the checks in `skills/e2e-test/scripts/lint_e2e_spec.py`, the GOOD/BAD selection or loading rules in `scripts/verify_examples_load.py`, the hook behaviour measured by `scripts/verify_hook_semantics.sh`, or the live-eval isolation in `scripts/tests/test_llm_skill_eval.py` change,
- the `allowed-tools` surface changes,
- key supporting conclusions in `evaluate/e2e-test-skill-eval-report.md` change,
- the skill is materially refactored around runner adaptation or output structure.

Review quarterly; review immediately if the gates, runner strategy, or discovery script of `e2e-test` changes substantially.

## 10. Further Reading

- `skills/e2e-test/SKILL.md`
- `skills/e2e-test/references/checklists.md`
- `skills/e2e-test/references/environment-and-dependency-gates.md`
- `skills/e2e-test/references/golden-examples.md`
- `skills/e2e-test/references/agent-browser-workflows.md`
- `skills/e2e-test/references/playwright-patterns.md`
- `skills/e2e-test/references/playwright-deep-patterns.md`
- `skills/e2e-test/references/anti-examples.md`
- `skills/e2e-test/scripts/discover_e2e_needs.sh`
- `skills/e2e-test/scripts/lint_e2e_spec.py`
- `skills/e2e-test/scripts/verify_examples_load.py`
- `skills/e2e-test/scripts/verify_hook_semantics.sh`
- `skills/e2e-test/scripts/tests/COVERAGE.md`
- `evaluate/e2e-test-skill-eval-report.md`
