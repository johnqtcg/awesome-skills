# Reference Loading Guide & Asset Index

## Language/Framework Reference Selection

Gate D's **ten domains are stack-independent** — same numbers, same names, every stack. Defined
once in `authorization-and-policy.md` §2. Selecting a stack reference does **not** replace or
renumber them; it supplies the per-stack evidence for the same ten axes. All other gates,
scenario checklists, severity model, and output contract are unchanged.

For a mixed-stack repo, emit one coverage section per detected stack and set `stack` to a
comma-joined list; a domain is `FAIL` for the repo if it fails in any stack.

| Stack | Reference | Domain 8 (Language-Specific Sinks) highlights |
|-------|-----------|----------------------------------------------|
| Go | `references/go-secure-coding.md` | `text/template`, `exec`, redirect, `filepath` traversal, Go XML exemptions |
| Node.js / TypeScript | `references/lang-nodejs.md` | prototype pollution, ReDoS, SSRF, `vm`/`eval` |
| Java / Spring | `references/lang-java.md` | Java deserialization, SpEL, XXE (applies, unlike Go) |
| Python / FastAPI / Django | `references/lang-python.md` | `eval`/`pickle`, SSTI, `tarfile` traversal, and XML whose verdict is **version-gated** — stdlib XXE is a false positive, `lxml` `iterparse` below 6.1.0 is not |

## Loading Guide by Depth and Stack

Read only the references needed for the current review. The review depth and language determine what to load.

For Go code at Standard or Deep depth:
→ Load `references/go-secure-coding.md` for the Gate B resource inventory and the Gate D deep reference on the ten canonical domains.
→ For each scenario checklist you mark `Applicable`, load the matching section of `references/go-patterns.md` — BAD/GOOD code for auth, SSRF, XSS, CORS, rate limiting, headers, timing, input validation, path traversal and open redirect (the bound blocks are tested code). Skip it when no such scenario applies.
→ Load `references/scenario-checklists.md` for the 11 scenario checklists (auth, input validation, session, endpoints, secrets/crypto, payments, sensitive data, third parties, supply chain, containers, concurrency) with Go-specific subsections.

For Go code at Lite depth (**do not load `go-secure-coding.md`** — Gate B/C/E are skipped; load a `go-patterns.md` section only for a scenario you marked `Applicable`):
→ Load `references/scenario-checklists.md` for the scenario items, and `authorization-and-policy.md` §7 for the secret sweep Lite still runs (§2 holds the JSON field rules every report needs).

For Node.js / TypeScript code:
→ Load `references/lang-nodejs.md` for command injection, prototype pollution, SSRF (connect-time deny list), TLS/crypto and input-size patterns. It has no TypeScript-specific type-safety material; judge `any`/`as` casts on untrusted input under Scenario Checklist 2.
→ Load `references/scenario-checklists.md` for the cross-language scenario checklist.

For Java / Spring code:
→ Load `references/lang-java.md` for deserialization vulnerabilities, SpEL/SQL injection, `@PreAuthorize` annotation gaps, config secrets exposure, and Spring Security misconfiguration patterns.
→ Load `references/scenario-checklists.md` for the cross-language scenario checklist.

For Python / FastAPI / Django code:
→ Load `references/lang-python.md` for `eval`/`pickle` misuse, SSTI, version-gated XML, ORM safety gaps, `async` TOCTOU windows, and dependency audit commands.
→ Load `references/scenario-checklists.md` for the cross-language scenario checklist.

For multi-language reviews:
→ Load `references/scenario-checklists.md` for the language-agnostic scenario checklist (~1,200
tokens), **plus the `lang-*` / `go-secure-coding.md` reference for every stack you detected**.
Gate D's Domain 8 is *language-specific sinks* by definition: `pickle` is not a Go sink and
prototype pollution is not a Python one, so a multi-stack review that loads only the scenario
checklist cannot evaluate Domain 8 for any of its stacks. Set `stack` to the comma-joined list
and emit one coverage section per stack (`authorization-and-policy.md` §2).

For a review with no detectable stack (design docs, IaC-only diffs, shell scripts):
→ Load `references/scenario-checklists.md` (plus `authorization-and-policy.md`, as for every review), set `"stack": "none"` in the JSON, and record
in §9 Uncovered Risk List that Domain 8 was evaluated without a language sink table.

When severity or confidence decisions feel ambiguous, or before publishing findings:
→ Load `references/severity-calibration.md` for the exploitability-first governing rule, the reachability (confidence downgrade) rules, a calibration table of common Go findings, root-cause vs delivery-mechanism grouping, and when CSRF applies. It has no CVSS guidance.

When the report needs additional anti-examples for quality validation or reviewer training:
→ Load `references/anti-examples.md` for the extended anti-examples (AE-2, AE-4, AE-6, AE-7, AE-8): N/A abuse, confirmed without a reproducer, P0 acceptance without escalation, transitive call paths, and demonstrated impact asserted from an unverified condition. AE-1, AE-3 and AE-5 are inline in SKILL.md.

When seeding trust-boundary analysis, writing the suggested regression/negative test for a finding, or mapping findings to CWE/OWASP ASVS:
→ Load `references/security-review.md` for the quick threat prompts, minimal negative-test matrix, and CWE/ASVS mapping lookup table.

## Standards Mapping

The normative rule lives in `SKILL.md § Standards Mapping` (map each finding to one `CWE-xxx` — always — and to `OWASP ASVS`, where `Mapping: TBD` with a reason is allowed). For the full lookup table, load `references/security-review.md § CWE / OWASP ASVS Mapping Table` — do not maintain a second mapping list here.

## Asset Index

| File | Purpose |
|------|---------|
| `references/authorization-and-policy.md` | Active-verification authorization gate, the canonical 10-domain definitions (§2), ASVS version pinning (§3), and when `pre-existing` still blocks (§5). Always loaded |
| `references/report-schema.json` | JSON Schema (2020-12) for the § 7 machine-readable summary — the normative shape for CI consumers |
| `references/go-secure-coding.md` | Gate B resource inventory + Gate D 10-domain deep reference (Go only, Standard/Deep) |
| `references/go-patterns.md` | Go BAD/GOOD code per scenario (auth, SSRF, XSS, CORS, rate limiting, headers, timing, input validation, path traversal, open redirect); loaded per `Applicable` scenario |
| `references/scenario-checklists.md` | Full 11-scenario checklist with per-item details |
| `references/severity-calibration.md` | Severity + confidence calibration rules and common finding patterns |
| `references/anti-examples.md` | Extended anti-examples (AE-2, AE-4, AE-6, AE-7, AE-8) |
| `references/security-review.md` | Supplementary aids: threat prompts, negative-test matrix, CWE/ASVS mapping table, worked finding (not normative) |
| `references/lang-nodejs.md` | Node.js/TypeScript domain-specific gates |
| `references/lang-java.md` | Java/Spring domain-specific gates |
| `references/lang-python.md` | Python/FastAPI/Django domain-specific gates |
| `references/reference-index.md` | This file: loading guide, language routing, asset index |