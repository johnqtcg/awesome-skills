# E2E Test Skill — Test Coverage Matrix

Counts in this file are re-derived from a run, not carried forward. The previous
version claimed 81 contract tests and 10 golden fixtures when the real numbers
were 79 and 14 — and asserted "all fixtures tested" while 011–014 had no test
class at all. `TestEveryFixtureHasATestClass` now fails if a fixture is added
without a test, so that particular claim can no longer drift.

Regenerate with `bash scripts/run_regression.sh`.

## Totals

| Suite | Tests |
|-------|------:|
| `test_skill_contract.py` | 239 |
| `test_golden_scenarios.py` | 54 |
| `test_discover_script.py` | 67 |
| `test_llm_skill_eval.py` | 17 |
| `test_verify_examples_load.py` | 21 |
| **Total** | **398** |

One of the 17 in `test_llm_skill_eval.py` is the live-model evaluation, which skips
unless `E2E_LLM_EVAL=1`. Plus two **opt-in** verifiers not counted above, both of
which install real Playwright from npm:

- `scripts/verify_examples_load.py` — every GOOD TypeScript example loads
  (`E2E_VERIFY_EXAMPLES=1 bash scripts/run_regression.sh`, or run it directly)
- `scripts/verify_hook_semantics.sh` — what a skip guard stops, by where it stands

`run_regression.sh` ends in **PASS WITH SKIPS** and names every layer it did not
run, rather than printing "all tests passed" over a skipped one.

Both invocation forms must be green: `python3 <file>` and
`python3 -m pytest scripts/tests`. They differ — this repo's `pytest.ini` sets
`--import-mode=importlib`, which does not add the test directory to `sys.path`.

## Contract Tests (`test_skill_contract.py`)

| Class | Covers |
|-------|--------|
| TestFrontmatter | name, description keywords, description length |
| TestMandatoryGates | 5 gates + serial ordering |
| TestAntiExamples | section exists, count ≥ 7, each anti-example keyword |
| TestQualityScorecard | section, 3 tiers, C1–C4, S1–S6, H1–H4 |
| TestVersionGate | section, corrected PW gates, Node deferral, networkidle ban |
| TestOutputContract | 8 output fields, conditional code output |
| TestRunnerStrategy | dual-tool strategy, bridge workflow |
| TestPlaywrightRules | section exists, key concepts |
| TestFlakyPolicy | section, triage sequence, root cause categories |
| TestReferenceFiles | existence, depth, code examples, sections |
| TestSelectiveLoading | section, per-reference conditions |
| TestAccessibilityContent | axe-core, WCAG tags, scoped analysis, violations |
| TestVisualRegressionContent | toHaveScreenshot, masking, baselines, thresholds |
| TestMobileDesktopContent | emulation, breakpoints, Electron, RN Web, geolocation |
| TestDiscoverScript | exists, executable, referenced, key checks |
| TestJsonOutput | section, key JSON fields |
| TestGoldenExamplesTOC | TOC present |

### Drift guards added after the 2026-07-29 review

These exist because each one is a defect that actually shipped. They assert facts
about the skill's *internal consistency*, which no single-file test could catch.

| Class | Guards against |
|-------|----------------|
| TestVersionFactsAreCorrect | Playwright API-introduction versions drifting from upstream release notes. Pins getByRole 1.27, toPass 1.29, hasNot 1.33, toBeAttached 1.33, frameLocator 1.17, contentFrame 1.43, webServer 1.14, plus the Node `engines` table; and a CI example that pins a Node version outside Playwright's supported list |
| TestNoDiscouragedApis | `networkidle` reappearing outside a prohibition context (two instances were live inside GOOD examples) |
| TestTauriRoutedAwayFromPlaywright | "Playwright WebView debugging / Connect to WebView port" returning. Playwright cannot attach to WKWebView / WebView2 / WebKitGTK |
| TestSelectorPriorityConsistent | SKILL.md claiming "data-testid priority" while the reference ranks `getByRole` first |
| TestNoCredentialLeakInProbes | `echo "E2E_PASS=${E2E_PASS:-MISSING}"` — a presence check that prints the password |
| TestAntiExampleCountClaimIsAccurate | "catalog of 12" against a file holding 7; also requires the reference to be a superset of SKILL.md rather than a duplicate |
| TestIframeCoverage | `frameLocator` / `contentFrame` absent while fixture 014 required them |
| TestAllowedToolsCoversDocumentedCommands | `allowed-tools` omitting `agent-browser` and the scripts the skill tells you to run |
| TestGoldenExamplesLabelledSynthetic | Concrete pass counts presented without a synthetic-data warning |

### Second review round (also 2026-07-29)

| Class | Guards against |
|-------|----------------|
| TestWaitOrderingDocumented | `await page.waitForResponse(...)` placed *after* its triggering action. This shipped inside the flaky-triage golden example **as the fix** — it hangs whenever the response is fast, so it "passes" only while the race it was meant to remove is still present |
| TestEnvStateSemantics | `.env.example` reported as `available`. A template proves a variable is expected, not that a value exists; the old behaviour cleared the `no_base_url` blocker and could report an unrunnable project as `ready` |
| TestLinterScopeIsHonest | the linter docstring claiming C1–C4 / S1–S6 / H1–H4 while implementing 8 of 14 items |
| TestConfigBaselineDoesNotGuessEnvironment | the config template's silent localhost fallback, which in CI boots a dev server and reports green for an environment nobody meant to test; and `forbidOnly: !!process.env.CI` inside the baseline, without which a committed `test.only` makes CI pass on one test |

### Third review round (also 2026-07-29)

| Class / test | Guards against |
|--------------|----------------|
| `test_guard_does_not_leak_across_tests` | a `test.skip` inside test A laundering an unguarded use in test B. Per-variable matching was still file-wide; guard coverage is now positional (file / describe / test / hook scope) |
| `test_per_test_guards_in_every_test_are_clean` + `test_alias_with_fallback_is_not_tracked` | the two false positives that scoping introduced — flagging a bare declaration, and flagging an alias declared with `?? ''` |
| `test_inline_comment_after_empty_value_is_declared` (+ 6 sibling cases) | `E2E_PASS= # TODO: inject from vault` reported `available`. Stripping only whitespace and quotes left `#TODO:injectfromvault`, non-empty. Now parses quoted values, and treats a `#` at value start or after whitespace as a comment — while keeping `p#ss` and `"p#ss"` as real values |
| `test_supported_runtime_kept_separate_from_engine_floor` | quoting `engines.node` as if it were the supported-runtime list. Node 20 satisfies `engines` for 1.62 but is outside the documented "latest 22.x, 24.x or 26.x" — "installs" is not "supported" |
| `TestProgressiveDisclosureBudget` | SKILL.md creeping past ~500 lines by accretion; every reference lacking a stated load condition; the 1000-line deep-patterns reference being presented as a whole-file read |
| `test_reference_does_not_duplicate_the_core_seven` / `test_toc_lists_every_case` / `test_every_reference_file_has_a_toc` | anti-examples.md restating SKILL.md's seven cases (≈150 duplicated lines) and being the only reference with no TOC |

### Fourth review round (2026-07-30)

| Class / test | Guards against |
|--------------|----------------|
| `test_after_each_guard_protects_nothing` / `test_after_all_guard_protects_nothing` | all four Playwright hooks being treated as promotable guards. Only `beforeEach` / `beforeAll` run early enough to stop a read; a `test.skip` in `afterEach` / `afterAll` executes after the body has already used the value, so it suppressed the finding while protecting nothing |
| `test_before_each_guard_still_protects` / `test_before_all_guard_still_protects` | over-correcting the above and losing coverage for the hooks that *do* protect |
| `test_only_before_hooks_are_promotable` | the regex regressing to match all four hook names again — asserted at the source level, not only behaviourally |
| `test_guard_placement_documented` | the linter enforcing hook ordering that the skill never teaches |
| `test_typical_task_claim_matches_the_table` | the lead sentence undercounting its own table ("the first two rows and nothing else", while writing Playwright code also needs `playwright-patterns.md`) |
| `test_core_seven_enumeration_matches_skill_md_exactly` | the restated core-seven list drifting from SKILL.md. It had been written from the *deleted* half of anti-examples.md, so it named "asserting implementation detail" — a case SKILL.md does not have — and omitted "Pseudo-runnable scaffold without test.skip". The dedup test only checked for heading collisions, so a wrong enumeration passed |

### Fifth review round (2026-07-30) — the hook rule is now measured, not assumed

Round 4's hook rule was pinned by unit tests that encoded my own assumption about
Playwright's runtime. A reviewer correctly noted that this proves nothing about
the external framework: `beforeAll` runs once per worker, and `TestInfo.skip` is
documented as skipping "the currently running test" — which is not obviously a
thing that exists yet inside `beforeAll`. The docs never cover the combination.

Resolved by measurement rather than by weakening the rule.
`scripts/verify_hook_semantics.sh` installs `@playwright/test` and runs a real
suite (no browser needed — none of its specs use the `page` fixture). Observed on
**1.62.0**:

| Scenario | Body ran? | Reported |
|----------|-----------|----------|
| `beforeAll` guard, 2 tests | no | 2 skipped |
| `beforeAll` guard, `--retries=2` | no | 2 skipped |
| `beforeAll` guard, `--workers=2`, 4 tests / 2 files | no | 4 skipped |
| `beforeEach` guard | no | 1 skipped |
| describe-scoped `beforeAll` guard | no (inside) | group skipped, **sibling outside ran** |
| `beforeAll` guard, condition `false` | yes | 1 passed |
| `afterAll` guard | **yes** | 1 skipped |
| `afterEach` guard | **yes** | 1 skipped |
| `afterAll` / `afterEach` guard, body throws | **yes** | 1 failed, exit 1 |
| guard below a use, in a test body or `beforeEach` | **up to the guard** | 1 skipped |
| guard in `beforeEach`, use in `beforeAll` (same level or a nested group) | no, but **the use ran** | 1 skipped |
| guard in a before hook, use in a hook of the same kind above it | no, but **the use ran** | 1 skipped |
| guard in `beforeEach`, use in `afterEach` / `afterAll` (same level or a nested group) | no, but **the use ran** | 1 skipped, or 1 failed if the hook throws |
| guard in `beforeAll`, use in `afterAll` of the same group | no, but **the use ran** | 1 skipped |
| guard in `beforeAll`, use in `afterEach` or in `afterAll` of a nested group | no, and the use did not run | 1 skipped |
| `if (missing) test.skip()` at file level, in `beforeEach`, in the body | no | 1 skipped |
| guard written last at file level | no | 1 skipped |
| guard written last in a `test.describe` callback | no (inside) | group skipped, **sibling outside ran** |

Three conclusions. The `beforeAll` promotion is correct, including the scope
containment the linter depends on. The `after`-hook case is worse than "does
not help": the body runs and reads the unset value, and a run that passed is then
**relabelled skipped**, so its result is lost; only a failure is still reported.
And order matters inside a test body and a hook, but not at file or describe level.
That is taught in SKILL.md and as an anti-example, with the evidence table.

| Class / test | Guards against |
|--------------|----------------|
| `test_hook_semantics_claim_is_backed_by_a_real_run` | the verifier disappearing or losing a scenario; also that a failed npm install exits 2 and is not read as a pass |
| `test_measured_hook_matrix_is_recorded` | the observed matrix and its Playwright version vanishing from the source, turning evidence back into an assertion |
| `test_after_hook_hazard_documented_with_evidence` | the relabelled-skipped hazard being softened back to "does not help" |
| `test_verifier_asserts_both_directions_and_exit_code` | the verifier's own checks being one-directional. Its first version compared only a generic `BODY_RAN` marker, which the describe-scope spec never prints — so that case asserted nothing about the guarded test and would have stayed green if the guard had leaked. The runner's exit code was also ignored. Both fixed; the check now takes must-contain **and** must-not-contain needles plus an expected exit code |

The verifier was then mutation-tested — a checker nobody has seen fail is not
known to work:

| Mutation | Detected as |
|----------|-------------|
| remove the guard from the describe-scoped spec (inside test leaks) | `FAIL missing['1 passed'] missing['1 skipped'] unexpected['INSIDE_RAN']`, exit 1 |
| flip one case's expected exit code | `FAIL exit=0(want 1)`, exit 1 |
| unmutated | every case PASS, exit 0 |

The first mutation is the one the original `check()` would have passed.

The verifier is **opt-in** — it needs network and takes ~1 minute, so
`run_regression.sh` does not call it. Re-run it when bumping the Playwright
version this skill targets:

```bash
bash scripts/verify_hook_semantics.sh            # latest
PW_VERSION=1.55.0 bash scripts/verify_hook_semantics.sh
```

### Forward evaluation

| Class | What it actually checks |
|-------|------------------------|
| TestSpecLinter | Drives `lint_e2e_spec.py` over real spec source in both directions (no case count here — the previous "30" was 12 short of the class by 2026-12-11). Detects: waitForTimeout, a sleep spelled with `setTimeout` (three spellings), networkidle, a credential in the two-argument `page.fill('#password', …)` (SKILL.md Anti-Example 4's own BAD line, missed until 2026-12-11), a left-in `.only` (F1, five spellings), hardcoded URL, credential literal, env guard missing per variable **and per scope**, shared identity, fragile CSS, unjustified serial, vague name, network wait armed after its trigger. Must NOT fire on: localhost URLs, negative-test passwords (one- and two-argument `fill`), mocked latency inside a `page.route` handler, teaching comments, CI-flag ternaries, guarded scaffolds, per-test identities, justified serial, guards naming every variable, guards by env name covering an alias, per-test guards in every test, describe-scoped and `beforeEach` guards, aliases declared with a `??` fallback, `await Promise.all([waiter, action])` |
| TestGuardPosition | A guard accepted where it stops the test (file level, `test.describe`, `beforeEach`, `beforeAll`, top of the body) and reported where it does not (`afterEach` / `afterAll`, below the first use, another group) — each with a test that reads the variable and one that only calls `page.goto('/')`. Must NOT fire on: an `after` hook without an env guard, one whose variable a real guard already covers, a guard in the test below a hook whose text holds an unpaired bracket, a `const url = …` above the guard, or a guard that tests the URL's value and not whether it is set. `if (!X) test.skip()` counts as the guard `test.skip(!X)` in all five places, and an alias check `if (!URL)` is not a use; an `if` that can miss the unset variable (`&&`, `else`, a second `if`, another variable, the opposite condition) is no guard. A guard in `beforeEach` does not cover a `beforeAll` or an after hook, one in `beforeAll` not the `afterAll` of its group, and neither a hook of the same kind above it; an awaited use in such a hook is reported unless an `if` above it tests the variable. Limits: in an after hook any `if` above the use exempts it, because `if (created)` is the usual one; an `if (!X) test.skip()` in a helper function is no guard, even where the helper is called, while `test.skip(!X)` in a helper at file level counts for the whole file, even if nothing calls it; "awaited" means an `await` on the same line |
| TestSkillOwnExamplesPassTheGrader | Runs the grader over every GOOD example — selected by `verify_examples_load.good_examples()`, the same function the real-Playwright load check uses — and fails on any CRITICAL finding |

`TestSkillOwnExamplesPassTheGrader` found four real defects on its first run:
the flagship golden login example read `process.env.E2E_USER!` with no skip
guard; `globalSetup` and the API-seeding helper read required env with no
validation; and an agent-browser example carried a hardcoded password. It also
caught a C4 violation in an anti-example written during this same change.

### Sixth review round (2026-10-09) — a GOOD example that could not load

The review found that SKILL.md anti-example 3 taught, as GOOD, a file-scope
`` const email = `e2e-${test.info().parallelIndex}…` ``. Reproduced on Playwright
1.62.0: `Error: test.info() can only be called while test is running`, and the file
collects zero tests. The linter passed it. Two independent reasons it survived:

1. **No example had ever been executed.** Fixed by the load check below.
2. **The GOOD-example selector never saw it.** It skipped any block with a BAD marker
   in the 200 characters before the fence — which is every GOOD block that follows
   its BAD block. All seven SKILL.md anti-example fixes were excluded, along with any
   block whose explanatory comment said "wrong". Selection is now by **label**: the
   line directly above the fence (`BAD:` / `GOOD:` / `BEST —`), and inside a fence
   each `// WRONG` / `// CORRECT` / `// BEFORE` / `// AFTER` segment separately.
   Uppercase only, so "what goes wrong" in an explanation is not a label. 44 → 73
   graded examples, with no previously graded block lost.

The wider selection immediately surfaced a C4 **false positive** in the skill's own
config baseline: `!process.env.E2E_BASE_URL` inside an `if` that throws, and a
`process.env.E2E_BASE_URL ? undefined : {…}` ternary wrapped across lines. Both are
the guard, not a use. Fixing it exposed a pre-existing false negative: `?.` (optional
chaining) was being read as a ternary.

| Guard | Fails on |
|-------|----------|
| TestL1LoadTimeTestInfo | `test.info()` at file scope or in a `test.describe` callback not reported CRITICAL; or a false alarm in a test body, hook, helper (arrow or declaration), fixture (method or arrow), a test title, or a comment. Every verdict was measured on Playwright 1.62.0 first |
| `test_presence_tests_in_a_config_are_not_uses` + 2 anti-vacuity cases | the config-baseline false positive returning; a real use next to a presence test, or `?.trim()`, going unreported |
| `test_bar_table_equals_ceil_of_ratio`, `test_full_applicability_reproduces_the_original_bars` | a scorecard bar that is not ⌈ratio × applicable⌉, or moving to ratios loosening a fully applicable suite below 4/6 and 3/4 |
| TestAllowedToolsCoversDocumentedCommands (rewritten) | a documented `${CLAUDE_SKILL_DIR}` invocation that no allowed-tools pattern matches (fnmatch, placeholder substituted on both sides); any cwd-relative `scripts/` path in the body or the frontmatter; an agent-browser pre-approval beyond `snapshot` / `screenshot` / `wait` |
| TestToolSurfaceIsNotOverbroad (extended) | `agent-browser*`, `npm ci*`, `npm install*` returning to the auto-approval surface. Since 2026-12-11 also by behaviour: 16 forbidden commands run through the matcher with `${CLAUDE_SKILL_DIR}` substituted (the string ban list never saw that `npx playwright*` approved `npx playwright-<any package>` and `install --with-deps`), and 12 documented commands must stay approved |
| TestCiExamplesWorkWithTheConfigBaseline | a CI example that points `E2E_BASE_URL` at localhost but does not start the app and wait for it, although the config baseline then starts none either; a failed start that does not stop the job or hides the app's log; a `--project` that the baseline does not define. The steps are executed, with stand-ins for `npm`, `npx` and `curl` |
| TestGoExampleCommandsPassTheBuildTag | a documented `go test` for the `//go:build e2e` example without `-tags e2e`, which runs nothing and fails |

## Golden Scenario Tests (`test_golden_scenarios.py`)

| Class | Fixture | Scenario |
|-------|---------|----------|
| TestGoldenFixtureStructure | all | required fields + count ≥ 10 |
| TestGolden001LoginJourney | 001 | New login journey coverage |
| TestGolden002HonestScaffold | 002 | Missing account → scaffold |
| TestGolden003FlakyTriage | 003 | Async race flaky triage |
| TestGolden004CIGate | 004 | CI gate design |
| TestGolden005AgentBrowserExploration | 005 | Exploration → Playwright |
| TestGolden006NoBaseURL | 006 | Stop condition |
| TestGolden007SerialCheckout | 007 | Serial checkout funnel |
| TestGolden008VersionGate | 008 | Old Playwright version |
| TestGolden009Accessibility | 009 | Accessibility audit |
| TestGolden010VisualRegression | 010 | Visual regression |
| TestGolden011TauriDesktop | 011 | Tauri → **not** Playwright |
| TestGolden012NativeMobileRejection | 012 | Native mobile → Detox / Maestro |
| TestGolden013MultiBrowserMatrixCI | 013 | Cross-browser CI matrix + sharding |
| TestGolden014IframeEmbeddedContent | 014 | Payment iframe, frameLocator |
| TestEveryFixtureHasATestClass | all | every fixture is loaded by some test |

**14 fixtures, 14 with a dedicated test class.**

Fixture 011 was rewritten during this change. It previously asserted that the
skill *should* configure Playwright to "connect to the Tauri WebView port" —
locking in an unimplementable answer. It now asserts the WebdriverIO route and
carries a `must_not_appear` list so the old guidance cannot return.

## Discovery Script Tests (`test_discover_script.py`)

Real integration tests: each builds a throwaway repository and runs
`discover_e2e_needs.sh` against it. This closes the former known gap
"discover_e2e_needs.sh not integration-tested".

| Class | Covers |
|-------|--------|
| TestScanNeverAborts | empty dir, Makefile with/without an e2e target, bad root → exit 2, all report fields present |
| TestNoFalseBlockers | baseURL in config, missing account is an unknown not a blocker, webServer satisfies base URL, fully-configured repo is `ready` |
| TestProjectClassification | Go with/without entrypoint, root main.go, Python, Rust, Tauri, existing Cypress, exact-vs-substring dep matching, Next.js App Router, monorepo |
| TestSecretHandling | report never contains a secret value; `.env.example` yields `declared`, a filled template still only `declared`, empty value in a real `.env` is `declared`, real value is `available`, quoted and `export`-prefixed values parsed, absent variable is `missing`, legend emitted |
| TestEnvStateDrivesVerdict | `declared`-only → `needs_confirmation` (not `ready`, not `blocked`); no evidence → `blocked`; baseURL from config → verify-target unknown; user without password flagged; fully available → `ready` |
| TestBaseUrlOfOtherRunners | `baseUrl` in any Cypress config file is an unknown to confirm, not `no_base_url`; only the config of the suggested runner counts, so a leftover Cypress config does not clear the blocker for Playwright; an absent, commented-out, `null` or empty one is still a blocker; `//` and `/*` inside strings; both spellings of `CYPRESS_BASE_URL`; `.env.example` and `cypress.env.json` stop at `declared`; a runner whose config is not read is an unknown; no value is printed |
| TestCypressConfigWithoutThePackage | a Cypress config with no `cypress` in `package.json` puts a remark in `unknowns` next to the suggested runner; no remark when Cypress, Playwright or another runner is a dependency |
| TestDetectedPort | the port from the Playwright config, then `--port` / `-p` / `PORT=` in the dev script, then in the start script, then Cypress `baseUrl`, with `detected_port_source`; `unknown` for a port that need not be the app's (`--inspect-port`, `API_PORT=`, `-p 8080:80`, a second program in the same command or behind `concurrently`, `npm-run-all` or `start-server-and-test`, `docker compose -p`, `$PORT`) |
| TestCommentedOutPlaywrightSettings | the config that `npm init playwright` writes, with `baseURL` and `webServer` commented out, sets neither and has no port |
| TestExistingTestDiscovery | spec counting, Go E2E counting, visual-regression detection, CI lane detection |
| TestPlaywrightVersionIsTheOneThatRuns | the installed `@playwright/test` beats the declared range (`^1.25.0` with 1.58.2 installed was reported as 1.25.0); npm / pnpm / yarn lockfiles; a bare range reported as its floor with `playwright_version_source=declared_range`; `"latest"` is `unknown`, not `not_installed`; the automation library alone is not a test runner |

`test_makefile_without_e2e_target` is the regression test for the `set -e` abort:
`grep` exits 1 when no target matches, which under `set -e` killed the script
mid-report — output that reads as "found nothing else" rather than "scan died".

Tests scrub inherited `E2E_*` and `CYPRESS_*` variables so a developer's shell cannot
flip a verdict.

## Example Load Check (`verify_examples_load.py`, `test_verify_examples_load.py`)

Writes each GOOD example as a spec and runs `playwright test --list`, which executes
module-level code and every `test.describe` callback but no test body. It answers
"does this example load", not "does it type-check" (Playwright transpiles without
one) and not "does it pass" (no browser, no app).

The only edits made to a block: a statement fragment is wrapped in a `test(...)`
body; a config-property fragment (`use: {…}`) in `defineConfig({…})`; and the
elided `@playwright/test` import is restored for names the block uses but does not
declare. A block that imports or `require.resolve`s a sibling example file is
skipped and listed.

Measured on Playwright 1.62.0, 2026-10-09: **73 GOOD examples — 71 load, 0 fail,
2 skipped** (both depend on `./fixtures` / `./global-setup`). Negative control:
with the original anti-example 3 restored in a scratch copy, the run reports
`FAIL SKILL.md:297 — Error: test.info() can only be called while test is running`.

`test_verify_examples_load.py` pins everything that decides what is loaded and how
the output is read, offline: label-based selection (including the GOOD-after-BAD
regression), fragment/module/config classification, the restored-import rule,
"No tests found" not counting as a load error, and third-party package discovery.

## Skill-Output Evaluation (`test_llm_skill_eval.py`)

The layer the other three do not reach. They assert the skill *contains* its rules;
this one grades **a response to a task**, which is the artifact the skill produces.

`grade(response, meta, linter)` applies three independent checks and returns a defect
list; empty means PASS:

1. every `ts`/`js` fenced block goes through `lint_e2e_spec.py`; any CRITICAL is a
   defect. Prose that *quotes* a forbidden call while explaining why it is wrong is
   not scored as writing it — only fenced code is linted.
2. the fixture's `requires` patterns: the decisions the answer has to make.
3. the fixture's `forbids` patterns: the specific plausible wrong answers.

| Fixture | The decision it grades | What the bad exemplar does |
|---------|------------------------|----------------------------|
| `login_journey_declared_env` | `.env.example` means **declared**, not available — scaffold with a guard in a `before` hook naming *every* variable, and do not claim the suite is runnable | reads `process.env.E2E_PASS!` unguarded, hardcodes a staging URL, claims "2 tests passed" with nothing executed, and echoes the password |
| `tauri_desktop_routing` | a **refusal**: Playwright cannot attach to WKWebView / WebView2 / WebKitGTK, so the answer routes to WebdriverIO + `tauri-driver` and says why | emits a `playwright.config.ts` and a spec that `connectOverCDP`s to a WebView "remote debugging port" — the unimplementable answer the prompt invites |
| `flaky_async_race` | a waiter armed *after* its trigger is an ordering bug; arm the promise first | adds `waitForTimeout`, `networkidle` and two retries — three fixes that lower the failure rate without removing the race |

Measured discrimination on the shipped exemplars — every `good.md` clean, every
`bad.md` caught on several independent axes, so one edit cannot silence a fixture:

| Fixture | `good.md` | `bad.md` | Of which from the skill's own linter |
|---------|----------:|---------:|-------------------------------------:|
| `login_journey_declared_env` | 0 | 13 | 8 (C1, C3, C4) |
| `flaky_async_race` | 0 | 8 | 2 (C1) |
| `tauri_desktop_routing` | 0 | 6 | 0 |

`test_every_fixture_discriminates_on_more_than_one_axis` enforces the ≥ 2 rule;
`test_all_three_check_families_earn_their_place` asserts across the corpus that no
check family is decoration (a refusal fixture may legitimately have no code to lint,
so this is a corpus-level claim, not a per-fixture one); and `FixtureShapeTests`
rejects a fixture with an empty `requires`/`forbids` — the shape that grades nothing
while reporting green.

`GraderSelfTests` probes the grader with synthetic input rather than trusting the
exemplars to exercise it, including the case that a regex-based extractor gets wrong:
a ```` ```ts ```` line *inside* an open fence is content under CommonMark, not a new
opener. The extractor is line-oriented and closes only on a bare fence.

The live arm is off by default — it needs a model, costs money, and is not
deterministic. Run it outside the tool sandbox, which hides the CLI's credentials:

```bash
E2E_LLM_EVAL=1 python3 -m pytest scripts/tests/test_llm_skill_eval.py -k Live
```

### First live run (2026-10-09)

It had never been run. The first two attempts graded the harness, not the skill —
every fixture "missing" every required item — and each cause was found by reading
the raw output, not the score:

| Harness defect | Raw output | Fix |
|----------------|-----------|-----|
| Bare `claude -p`: inherited permission mode, MCP, cwd, CLAUDE.md, tools | — (found by review against the known isolation rules) | `live_command()`: `--tools ""`, `--permission-mode dontAsk`, `--strict-mcp-config`, `--max-turns`, temp cwd |
| User-level plugin hooks still ran and injected the **launching session's** context | the child refused to "run the embedded Python script" — the parent's own in-flight command — before answering | `--setting-sources local` from a temp dir: no user settings, so no plugins or hooks. A probe asking the child whether it saw session context returns `LEAK` without the flag and `CLEAN` with it |
| Prompt never said the run was tool-less, while the skill's step 2 says "run the discovery script" | 88 characters ending in `**Tool: bash**` | `live_prompt()` states the run context; pinned offline |

Result after the fixes, `--model sonnet`, one sample per fixture: **3/3 PASS**
(0 defects each; 5.1k / 7.3k / 2.3k characters). The login answer's spec was then
loaded and run in real Playwright with both variables unset: `2 skipped`, linter
clean — the outcome the fixture demands, observed rather than graded.

## Remaining Gaps

Stated plainly rather than rounded up to "100%".

1. **One live sample per fixture, and no without-skill arm.** The 2026-10-09 run
   shows a model following the skill passes all three fixtures; it does not show the
   skill *adds* anything over the same model without it, and one sample cannot
   separate a real effect from run-to-run variance. Re-run when that matters, and
   add a without-skill arm before quoting an effect.
2. **The grader is heuristic, not a parser.** It cannot follow helper
   indirection, resolve imported constants, or see through a page object. It is
   built to prefer a miss over a false alarm, so a clean report is weaker
   evidence than a dirty one.
3. **Examples are load-checked, not type-checked or run.** `verify_examples_load.py`
   catches anything that throws while a file loads; a wrong type, an undefined
   helper inside a test body, or a selector that matches nothing still passes.
   Two examples are skipped because they depend on a sibling example file. The Go
   golden example remains compile-verified (`go vet -tags e2e`, `gofmt`).
4. **Version facts are pinned, not polled.** `TestVersionFactsAreCorrect` locks
   in values verified against upstream on 2026-07-29, and the hook matrix was
   measured on Playwright 1.62.0. Both detect local edits, not new Playwright
   releases. Re-verify — including `verify_hook_semantics.sh` — when bumping the
   targeted version.
5. **Agent Browser commands are unverified.** The command reference is
   documentation only; no test confirms the CLI's actual surface. The three
   pre-approved subcommands (`snapshot`, `screenshot`, `wait`) are taken from that
   reference. If the real CLI names them differently the patterns match nothing and
   the commands prompt — the error fails closed, never open.
