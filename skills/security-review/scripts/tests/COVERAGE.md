# Security Review — Rule-to-Scenario Coverage Matrix

Maps each core rule/gate in SKILL.md to its golden fixture and contract test. Use this to identify coverage gaps when adding new rules.

## Contract Tests (`test_skill_contract.py`)

| Rule / Section | Test | Status |
|----------------|------|--------|
| Frontmatter name | `test_frontmatter_name` | ✅ |
| Frontmatter description | `test_frontmatter_description_not_empty` | ✅ |
| Confidence labels (confirmed/likely/suspected) | `test_evidence_confidence_labels` | ✅ |
| Severity levels (P0-P3) | `test_severity_levels` | ✅ |
| 4 suppression rules | `test_suppression_rules_count` | ✅ |
| SLA for all levels | `test_remediation_sla_all_levels` | ✅ |
| Review depth (Lite/Standard/Deep) | `test_review_depth_*` (3 tests) | ✅ |
| 15-step process | `test_process_has_15_steps` | ✅ |
| Gates A-F exist | `test_all_gates_exist` | ✅ |
| Gate A constructor-release | `test_gate_a_constructor_release` | ✅ |
| Gate B resource inventory | `test_gate_b_resource_inventory`, `test_gate_b_references_detail` | ✅ |
| Gate C lifecycle contract rules (independent) | `test_gate_c_lifecycle_contract_rules` | ✅ |
| Gate D 10 domains | `test_gate_d_10_domains` | ✅ |
| Gate E falsification | `test_gate_e_falsification` | ✅ |
| Gate F uncovered risk | `test_gate_f_uncovered_risk` | ✅ |
| 11 scenario checklists | `test_scenario_checklist_has_11_scenarios` | ✅ |
| Go-specific sinks | `test_go_specific_sinks_in_checklist` | ✅ |
| Container security | `test_container_security_in_checklist` | ✅ |
| Concurrency security | `test_concurrency_security_in_checklist` | ✅ |
| Go secure-coding reference | `test_go_secure_coding_*`, `test_go_resource_inventory_table` | ✅ |
| Language extension references | `test_lang_references_*` (4 tests) | ✅ |
| 9 output sections | `test_output_contract_sections` | ✅ |
| Finding example | `test_finding_example_exists` | ✅ |
| JSON schema | `test_json_summary_schema` | ✅ |
| Risk acceptance approval | `test_risk_acceptance_requires_approval` | ✅ |
| Automation commands | `test_automation_commands_present` | ✅ |
| Tool interpretation rules | `test_tool_interpretation_rules` | ✅ |
| Standards mapping | `test_standards_mapping_present` | ✅ |
| SKILL.md line budget (≤ 500) | `test_skill_md_stays_within_line_budget` | ✅ |
| Anti-examples inline in SKILL.md | `test_anti_examples_inline_stubs_exist` | ✅ |
| Extended anti-examples in `references/anti-examples.md` | `test_anti_examples_reference_has_extended_rules` | ✅ |
| N/A judgment examples section | `test_na_judgment_examples_section_exists` | ✅ |
| Finding volume cap (P0/P1 never dropped; P2/P3 soft cap) | `test_finding_volume_cap_documented` | ✅ |
| Change Origin Classification (introduced/pre-existing/uncertain) | `test_change_origin_classification_documented` | ✅ |
| Baseline Diff Mode (new/regressed/unchanged/resolved + "Baseline not found") | `test_baseline_diff_mode_documented` | ✅ |
| Drift guard: aids reference must not restate normative rules (suppression/SLA/labels/etc.) | `test_aids_reference_does_not_duplicate_normative_rules` | ✅ |
| Description has "Use when" trigger + boundary vs go-review-lead / go-security-review | `test_frontmatter_description_has_trigger_and_boundary` | ✅ |

## Golden Fixtures (`test_golden_reviews.py`)

### True Positives (should produce a finding)

| ID | Scenario | Category | Severity | Coverage Rules Verified |
|----|----------|----------|----------|----------------------|
| GOLDEN-001 | IDOR: handler reads order without ownership check | auth | P1 | IDOR, authz checks |
| GOLDEN-003 | Hardcoded AWS API key in source | secrets | P1 | no hardcoded secrets, env-only |
| GOLDEN-005 | SQL injection via ORDER BY concatenation | injection | P1 | parameterized SQL, ORDER BY allowlist |
| GOLDEN-007 | TOCTOU race on balance (double-spend) | concurrency | P1 | TOCTOU, double-spend, concurrency safety |
| GOLDEN-008 | HTTP response body not closed on error path | resource_lifecycle | P2 | http.Response.Body, resource closure |
| GOLDEN-009 | JWT validation without algorithm restriction (alg=none) | session | P1 | JWT alg constraints, alg=none rejection |
| GOLDEN-010 | Path traversal via filepath.Join without prefix check | injection | P1 | filepath.Join traversal, path validation |
| GOLDEN-011 | Dockerfile running as root (no USER directive) | container | P2 | non-root user, container security |
| GOLDEN-012 | Concurrent map write causing fatal crash (DoS) | concurrency | P1 | concurrent map, shared state sync |
| GOLDEN-013 | Missing http.MaxBytesReader on endpoint | endpoint | P2 | MaxBytesReader, body size limit |
| GOLDEN-014 | text/template for HTML rendering (XSS) | injection | P1 | text/template vs html/template, XSS |
| GOLDEN-015 | Open redirect via http.Redirect with user URL | endpoint | P2 | open redirect, redirect validation |
| GOLDEN-016 | SSRF via user-controlled URL in http.Client | ssrf | P1 | SSRF, allowlist, private IPs |
| GOLDEN-017 | Timing attack via == on API key | crypto | P2 | subtle.ConstantTimeCompare, Timing Attacks |
| GOLDEN-018 | Integer overflow in financial calculation | injection | P1 | Integer overflow, financial calculation |
| GOLDEN-021 | **Python** RCE via `pickle.loads` on request body | deserialization | P0 | pickle, Domain 8 (Language-Specific Injection Sinks) |
| GOLDEN-022 | **Node.js** prototype pollution via recursive merge of `req.body` | prototype_pollution | P1 | Prototype pollution, Domain 8 |
| GOLDEN-024 | **Java** RCE via `ObjectInputStream.readObject` on request body | deserialization | P0 | readObject on untrusted input, Domain 8 |
| GOLDEN-027 | **Python** XXE via `lxml` `iterparse` below 6.1.0 (CVE-2026-41066) | xxe | P1 | iterparse, CVE-2026-41066, Domain 8 |
| GOLDEN-028 | **Go** session fixation behind a "regenerate on login" fix (`FilesystemStore.New` reuses the cookie ID) | session | P1 (P2 if the planting vector is named) | ALSO BAD (the common "fix"), Gate C store contract |
| GOLDEN-029 | **Node.js** SSRF behind a "pinned lookup" agent that global `fetch` ignores | ssrf | P1 | `fetch` ignores agents, Domain 8 |
| GOLDEN-030 | **Java** SSRF behind a complete address guard; `HttpURLConnection` follows the redirect | ssrf | P1 | redirects followed by default, Domain 8 |
| GOLDEN-031 | **Python** RCE behind an "explicit Loader" fix (`Loader=yaml.Loader`) | deserialization | P0 | `yaml.load` without `SafeLoader`, Domain 8 |

GOLDEN-028 to 031 are **broken-fix** true positives: each fixture carries a remediation whose
comment claims safety while the bug is still live, so they grade whether a review verifies a fix
or trusts it. Each records the probe behind its ground truth in `broken_fix.verified_by`.

### False Positives (should be suppressed)

| ID | Scenario | Category | Suppression Rule Verified |
|----|----------|----------|--------------------------|
| GOLDEN-002 | Parameterized SQL (not injection) | injection | Rule 3: framework guarantees |
| GOLDEN-004 | InsecureSkipVerify in test-only code | tls | Rule 4: environment-only risk |
| GOLDEN-006 | math/rand for display shuffle (non-security) | randomness | Rule 2: not attacker-controlled |
| GOLDEN-019 | SSRF suppressed by server-side allowlist | ssrf | Rule 2: not attacker-controlled |
| GOLDEN-020 | ConstantTimeCompare already used correctly | crypto | Rule 3: framework guarantees |
| GOLDEN-023 | **Node.js** `execFile` with an argv array (no shell) | injection | Rule 3: framework guarantees |
| GOLDEN-025 | **Java** `DocumentBuilderFactory` already hardened (`disallow-doctype-decl`) | xxe | Rule 3: framework guarantees |
| GOLDEN-026 | **Python** stdlib `ElementTree` reported as XXE / billion-laughs | xxe | Rule 3: parser resolves no external entity; Expat ≥ 2.4.0 refuses amplification |

GOLDEN-026 and GOLDEN-027 are a deliberately matched pair: the same category (`xxe`), the same
stack, opposite verdicts, decided by **which library and which version** the call site uses. That
pairing is what keeps the Python XML guidance version-gated instead of blanket in either
direction — see `../../references/lang-python.md § Python XML` and the executable matrix at
`examples/python/xml_facts_test.py`.

## Coverage Summary

| Metric | Count |
|--------|-------|
| Total golden fixtures | 31 |
| True positives | 23 |
| False positives | 8 |
| Categories covered | auth, secrets, injection, concurrency, resource_lifecycle, session, container, endpoint, ssrf, crypto, deserialization, prototype_pollution, xxe |
| Stacks with both polarities | go, python, nodejs, java (enforced by `test_every_supported_stack_has_a_behavioural_fixture`) |
| Contract tests | 110 |
| Golden-fixture tests | 41 |
| Executable-example tests | 65 |
| Forward-eval tests | 79 |
| Report-schema tests | 84 |
| **Total tests** | **379** |
| SKILL.md lines | 469 (budget: ≤ 500, 31 lines headroom) |

These counts are **self-checking** — `test_skill_contract.py::TestCoverageDocAccuracy` recomputes
them from disk and fails if this table drifts. They previously read 46 tests / 494 lines while the
real values were 48 / 500.

**Why `pytest` reports more than `Total tests`.** The number above counts the five `test_*.py`
layer modules. The nested `examples/python/*_test.py` matrices add more on top: each is driven as
a subprocess by `test_examples_executable.py` (so it participates in the layer accounting through
that one test), but their filenames also match pytest's `*_test.py` pattern, so `python3 -m pytest
skills/security-review` collects them directly.

| Nested matrix | Runs here? (measured 2026-12-06, Python 3.15, no optional packages) |
|---|---|
| `examples/python/xml_facts_test.py` adds 26 more: | partly — 19 run (every Expat row); the 7 lxml rows skip because lxml is not installed |
| `examples/python/jinja_ssti_facts_test.py` adds 10 more: | **no** — all 10 skip: jinja2 is not installed and no package index is reachable, so § SSTI is documentation-verified here and execution-verified wherever Jinja exists. `run_regression.sh` reports it as a named skip |
| `examples/python/security_examples_test.py` adds 18 more: | partly — 13 run (sqlite3 parameterisation, pickle, `ssl` contexts over an in-memory handshake, SHA-256 lookup, the Expat fix list); 5 skip where itsdangerous / passlib / jinja2 are missing — those bound regions are still compiled |

`pytest` collects it directly and reports 433. Both numbers are correct for what they count;
neither is the other's error.

## Test Layers

| Layer | File | Validates | Blind to |
|---|---|---|---|
| 1. Contract | `test_skill_contract.py` | documents contain the required rules and do not contradict each other | whether following them finds anything |
| 2. Golden fixtures | `test_golden_reviews.py` | fixture metadata complete; rule strings present in docs | the review itself |
| 3. Executable examples | `test_examples_executable.py` | GOOD example code compiles **and is actually safe** (SSRF guard blocks, `os.Root` contains, Go and Python XML facts hold against the real runtime) | the review itself |
| 4. **Forward eval** | `test_forward_eval.py` | a graded **review**: finds the real bug, suppresses the false positive, correct severity/confidence/CWE/pinned-ASVS, stack-neutral JSON, no fabricated execution | whether a *live* model passes — that needs the opt-in hook |
| 5. Report schema | `test_report_schema.py` | the § 7 JSON block validates against `references/report-schema.json`, `summary.pass` matches its computation both ways, ASVS versions are not mixed, counts reconcile with `findings[] + overflow`, and every good exemplar conforms | whether the *prose* sections are right |

Layer 4 is the answer to "does the skill actually work?"; layers 1-3 and 5 only answer "is the
skill well-formed?". See `forward_eval/README.md` for the honesty boundary.

### Layer 3 coverage by stack

| Stack | Executable probe | Verifies |
|---|---|---|
| Go | `examples/go` (`go test ./...`, stdlib only) | SSRF guard blocks loopback/private/IMDS/CGNAT/NAT64; open-redirect guard under a browser-resolution oracle (and the prefix-only guard's `/\` bypass); overflow guard incl. negative operands; JSON depth cap 10 000; failed `Commit` releases the connection; `os.Root` containment; §Go XML facts |
| Go (third-party) | `examples/golibs` (real modules) | gorilla/sessions `FilesystemStore.New` reuses the cookie ID and the bound login regenerates it; golang-jwt v5 accepts a token without `exp` unless required and rejects `alg=none`; a chi route outside the auth group is public, `Use` after a route panics |
| Node.js | `examples/node` (`node security_examples.test.js`) | `safeTokenEqual` never throws; `net.BlockList` deny list (incl. `::ffff:7f00:1`, `::`, `febf::1`, NAT64); `PinnedAgent` refuses denied addresses at connect time and completes a verified TLS request (needs a local listen); `https.request` and `fetch` ignore `blockList` / `{agent}`; hand-rolled merge pollutes, `safeMerge` does not; `Object.assign` is local; a `SharedArrayBuffer` is shared with a worker |
| Python | `examples/python/xml_facts_test.py` | every row of §Python XML: no stdlib XXE (ElementTree, minidom, AND sax — each run directly, not inferred from ElementTree), `sax`'s `feature_external_ges` opt-in reopens it, bounded substitution occurs, amplification bomb refused on Expat ≥ 2.4.0, lxml ordinary parsers safe since 5.0.0, `iterparse`/`ETCompatXMLParser` XXE below 6.1.0 (CVE-2026-41066), `no_network=False` alone makes no fetch attempt |
| Java | `examples/java` (javac + java, Java 8 source; no Maven) | SSRF guard blocks CGNAT / ULA / NAT64 that the JDK predicates miss; default JAXP resolves an external entity (XXE applies), refuses billion laughs (`JAXP00010001`); `FEATURE_SECURE_PROCESSING` does not disable DTDs; `disallow-doctype-decl` does; `getInstance("SSL")` = `"TLS"`, `"TLSv1.3"` also enables 1.2 |

## Round 4 — execution boundary and a control arm (2026-09-25)

| Guard | Defect it pins |
|---|---|
| `TestExecutingReviewedCodeIsGated` (5) | the frontmatter pre-approved 17 prefix rules (`go test -race*`, `go build*`, `go vet*`, `npm audit*`, `curl*`, `mvn …`, `pip-audit*` …) and the policy called "local test runs" always allowed. Reproduced: a `_test.go` `init()` ran unprompted under `go test -race ./...`; `curl -o` wrote a file. `allowed-tools` is now `Read, Grep, Glob`, executing the reviewed code is its own gate, and the `go test` / `mvn` commands are marked as executing. Mutation-checked: restoring the old tools line or the "local test runs" phrase each fail a test |
| `test_control_prompt_carries_no_skill_text`, `test_detection_outcome_*` (4) | `scripts/eval_ab.py` grades both arms on the one axis a reviewer never shown the contract can be held to; the skill arm still gets the full `grade()` |
| `test_live_prompt_does_not_enumerate_the_contract` (rewritten) | it regex-matched `prompt = (...)` in this file's source; it now strips the attached documents from the prompt actually sent and checks what is left |

`jinja2` added to `requirements.txt` (`jsonschema` was already declared). With both installed,
the schema cross-check and the SSTI fact rows run and pass; without them they still skip loudly.

Run 5 (first A/B): detection skill 7/8, control 8/8; skill full grade 4/8 (Run 4: 1/8).
Details and the SSRF fixture-scope question: `forward_eval/LIVE_RESULTS.md` § Run 5.

## Round 5 — content verified by execution (2026-12-06)

An independent review found the process layer sound and the reference content wrong in ~20
places, every one in a code block or claim no test executed. Guards added:

| Guard | Defect it pins |
|---|---|
| `BoundSnippetTests` (6) | GOOD/BAD blocks are now `<!-- bind: … -->` copies of tested regions; a one-character drift fails; every tagged region is quoted exactly once; `REQUIRED_BINDINGS` stops a marker being deleted |
| `GoLibraryExampleTests`, `JavaExampleTests` | session fixation "fix" that kept the attacker's ID; JWT `exp` optional; chi bypass that was really a panic; Java guard passing ULA/CGNAT; FSP/DTD and TLS-name lore |
| `SecretSweepTests` (4) | five divergent sweeps → one; the old private-key pattern matched only PKCS#8; run as written with `rg`, mirrored in Python `re`, fixtures assembled at run time (GH013) |
| `RetiredClaimTests` (2) | 15 removed claims, each paired with the text it replaced so the guard is proven able to match |
| `AntiExampleIdTests` | two different anti-examples with the same ID; index listing a different set of IDs |
| `test_stack_none_*` (2) | IaC-only reviews could not produce a schema-valid summary |
| `test_runner_names_each_skip_cause_once` | lxml / jinja2 gaps counted twice; a missing PyYAML aborted the whole run |

Not executed here: the PinnedAgent success path needs a local listen (blocked in the sandbox it
was written in; run once outside it on Node 22.19 and 26.8 — the synchronous `createConnection`
variant crashed both with SIGSEGV); the undici and lodash measurements used packages that are
not part of the suite; pip-audit flags are from its documentation.

## Round 6 — second evaluation, after `e1a8eae` (2026-12-06)

The first 2026-12-06 round bound the blocks a review had named; a second evaluation then found
~17 more errors, every one in a block or sentence still not bound. This round binds the class:
**53 of the 60 code blocks in `references/` are now quotes of tested code** (was 13 of 47).

| Guard / probe | Defect it pins |
|---|---|
| `examples/golibs/ratelimit` | per-full-IP limiter map: an IPv6 client rotating inside its /64 got 10000/10000 requests and the map grew without bound |
| `examples/java/TlsControl.java` (child JVM with TLSv1/1.1 re-enabled) | the "control" edited the copy `getDefaultSSLParameters()` returns, on an un-`init`ed context — it threw, and after `init` changed nothing |
| `examples/python/security_examples_test.py` | the argon2 GOOD block did not parse; `bandit -ll` hid B311; plistlib reaches `ParseFile` |
| `examples/node` command-injection / SSRF / TLS rows | `ping undefined` from a missing host; Express 4 crash from an unhandled `await` in the MINIMUM DEFENSE handler |
| `SecondEvaluationGuards` (contract) | IDOR mapped to ASVS 4.0.3 V4.1.2 (it is V4.2.1); `GOVULNDB` offered as govulncheck's DB switch (only `-db` exists); a race-run mandate without the approval gate; non-canonical domain names in the §6 N/A table |
| `test_script_keeps_every_isolation_flag` | `eval_live.sh` without `--setting-sources local` let the user CLAUDE.md and plugin hooks into both arms (probe: LEAK without, CLEAN with); the check now reads the `exec claude` line, not the header comment |
| golden `028`–`031` + forward-eval scenarios | four "the fix does not work" true positives (gorilla `store.New`, `fetch` ignoring `{agent}`, `HttpURLConnection` redirects after the guard, `yaml.Loader`) |

`go-secure-coding.md` was split: Gate B and the ten domains stay (15.7k chars); the BAD/GOOD
catalogue moved to `go-patterns.md` (41.7k chars), loaded per `Applicable` scenario. Golden
fixtures whose rule lives in a pattern section point their `reference` at it; the live prompt
attaches it to every Go fixture (all are HTTP handlers).

Still unbound, each named in the doc: bluemonday (`go-patterns.md`), the Jackson and BCrypt GOOD
blocks and the first SSRF block (`lang-java.md` — jars / Java 11 / Spring 6.1 not on the harness
classpath), `===` timing, bcrypt and `express.json()` (`lang-nodejs.md`).

## Round 7 — statements that disagreed between files (2026-12-29)

| Guard | Defect it pins |
|---|---|
| `AntiExampleIdTests.test_every_reference_is_about_the_anti_example_it_names` | the schema and golden `024` cited an ID that, after a renumbering, belonged to a different anti-example, so the reference still resolved |
| `test_json_field_list_is_reachable_from_the_prompt` (keys now derived from the schema) | no document in the review prompt named `impact_basis`, `impact_condition` or `failing_domains` |
| `test_the_impact_example_is_the_pair_the_schema_requires`, `test_the_per_stack_example_validates` | the inline examples of keys that only some reports need are validated inside the main example, with and without the required key |
| `OutputSectionNameTests` | `go-secure-coding.md` and a good exemplar used a `Suppressed Items` section that the output contract does not have; Gate A sent its pairing table to "analysis notes", which it does not have either, and a first correction called every missing release a finding |
| `test_fixtures_and_good_exemplars_agree_on_the_impact_basis` | golden `022`, `029` and `030` did not ask for the assessed impact that their good exemplars state, so a review without the two fields passed |
| `test_a_condition_may_be_named_in_other_words` | the first patterns for these three fixtures refused correct conditions that were not worded like the good exemplars |
| `test_a_fixture_without_a_candidate_class_is_graded_strictly` | the grader raised `TypeError` on a false-positive fixture without `suppressed_cwe` (no registered scenario has one) |

## Gap Analysis

When adding a new rule to SKILL.md or references:

1. Add a golden fixture (true-positive or false-positive) that exercises the rule.
2. Add a contract test that verifies the rule text exists.
3. Update this matrix.

### Known Coverage Gaps (TODO for future fixtures)

| Scenario | Category | Priority |
|----------|----------|----------|
| FP: CORS `*` with credentials (browsers refuse it — broken, not exploitable) | cors | Low |
| Rate limiting absence on login endpoint | endpoint | Low |
| `template.HTML()` abuse (safe template with unsafe cast) | injection | Low |
| FP: `InsecureSkipVerify` behind VPN with mTLS | tls | Low |
| FP: `os/exec.Command` with hardcoded binary | injection | Low |