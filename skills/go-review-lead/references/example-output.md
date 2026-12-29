# Example Output (End-to-End)

A complete review report produced by the go-review-lead orchestrator. Use this as a formatting and completeness reference.

```
---
Review Mode

- Review depth: Strict (4 production files; two high-risk signals: concurrency primitives and persistence)
- Compile pre-check: PASS
- Dispatched skills: go-security-reviewer, go-concurrency-reviewer, go-error-reviewer, go-performance-reviewer, go-quality-reviewer, go-logic-reviewer
- Skipped skills: go-test-reviewer (no _test.go in diff), go-observability-reviewer (no logging, tracing or metrics code in diff)
- Scope narrowing: Not applied (Strict)
- Triage rationale: database/sql import → security, error, performance; go func at store.go:38 → concurrency; the path internal/repo/ confirms error and performance

---
Findings

[High] Race Condition on Shared Cache Map

- ID: REV-001 (original: CONC-001)
- Origin: introduced
- Baseline: new
- Principle: N/A (no constitution.md)
- Category: Concurrency
- Location: internal/cache/store.go:42
- Impact: Concurrent HTTP handlers write to an unprotected map; under load the process dies with "fatal error: concurrent map writes", which recover cannot stop
- Evidence: go func at store.go:38 writes to s.items at L42 without lock; concurrent read at store.go:57 has no synchronization. go test -race ./... reports DATA RACE for these two lines.
- Recommendation: Replace s.items with sync.Map or wrap all accesses with sync.RWMutex
- Action: must-fix

[High] SQL Injection in Search Handler

- ID: REV-002 (original: SEC-001)
- Origin: introduced
- Baseline: new
- Principle: N/A (no constitution.md)
- Category: Security
- Location: internal/repo/user.go:67
- Impact: Attacker can execute arbitrary SQL via search parameter
- Evidence: fmt.Sprintf("SELECT * FROM users WHERE name LIKE '%%%s%%'", name) — internal/handler/user.go:31 passes r.URL.Query().Get("q") as name, unchecked
- Recommendation: db.QueryContext(ctx, "SELECT * FROM users WHERE name LIKE ?", "%"+name+"%")
- Action: must-fix

[Medium] Function Exceeds 50-Line Limit

- ID: REV-003 (original: QUAL-001)
- Origin: introduced
- Baseline: new
- Principle: N/A (no constitution.md)
- Category: Quality
- Location: internal/service/order.go:120
- Impact: Reduced readability and testability; harder to review logic correctness
- Evidence: ProcessOrder() is 78 lines; golangci-lint cyclop reports complexity 12
- Recommendation: Extract payment validation and inventory check into separate functions
- Action: follow-up

---
Suppressed Items

[Suppressed] MD5 Usage in Cache Key
- Reason: go-security-reviewer suppressed: MD5 at store.go:15 used for non-cryptographic cache key derivation (anti-example: over-cautious crypto on non-password use)
- Location: internal/cache/store.go:15
- Residual risk: None — cache key collision is acceptable

---
Execution Status
- Go version: 1.22 (from go.mod)
- Dispatch validation grep: 0 overrides applied (no overrides needed)
- Skills dispatched: go-security-reviewer, go-concurrency-reviewer, go-error-reviewer, go-performance-reviewer, go-quality-reviewer, go-logic-reviewer
- Per-skill grep audit:
  - go-security-reviewer: Grep pre-scan 2/14 hit, 1 confirmed | gosec Not available (command: gosec ./...)
  - go-concurrency-reviewer: Grep pre-scan 3/13 hit, 1 confirmed | go test -race FAIL (REV-001)
  - go-error-reviewer: Grep pre-scan 2/12 hit, 0 confirmed
  - go-performance-reviewer: Grep pre-scan 1/11 hit, 0 confirmed
  - go-quality-reviewer: Grep pre-scan 2/8 hit, 1 confirmed | golangci-lint FAIL (cyclop, REV-003)
  - go-logic-reviewer: Semantic-only (no grep patterns)
- Excluded (generated): internal/proto/user.pb.go

---
Risk Acceptance / SLA
- High findings: must-fix before merge (REV-001, REV-002)
- Medium findings: follow-up within 2 weeks (REV-003)
- Low findings: discretionary

---
Residual Risk / Testing Gaps
1. Verification gaps: gosec not installed — manual review covered SQL/command injection patterns
2. Volume-cap overflow: None
3. Pre-existing issues: None found in impact-radius files
4. Areas not covered: Dynamic dispatch in plugin loader not traceable

---
Summary

3 introduced / 0 pre-existing / 0 uncertain. 2 High / 1 Medium / 0 Low.
```
