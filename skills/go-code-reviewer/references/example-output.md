# Example Output (End-to-End)

The report below is complete: it has every section and every field of SKILL.md §Output Format, for a change of four files that touches concurrency and persistence. Keep findings short, evidence-backed, and origin-aware.

```
### Review Mode
- `Strict`
- 4 files changed, with two high-risk signals: concurrency (internal/cache/store.go) and persistence (internal/repo/user.go). No constitution.md in the repository; AGENTS.md and Go best practices apply.

### Findings

#### [High] Race Condition on Shared Map
- **ID:** REV-001
- **Origin:** introduced
- **Baseline:** new
- **Principle:** N/A (no constitution.md)
- **Location:** internal/cache/store.go:42
- **Impact:** Two HTTP requests that write at the same time stop the whole process with `fatal error: concurrent map writes`, which `recover` cannot catch
- **Evidence:** `go test -race ./...` reports `DATA RACE` in `TestStoreConcurrentSet`: write at L42, read at L78, no lock on either path
- **Recommendation:** Guard both accesses with a `sync.RWMutex` in `Store`
- **Action:** must-fix

#### [High] SQL Injection in Existing Query Builder
- **ID:** REV-002
- **Origin:** pre-existing
- **Baseline:** new
- **Principle:** N/A (no constitution.md)
- **Location:** internal/repo/user.go:67
- **Impact:** Anyone who can call `GET /users` can read data of other users
- **Evidence:** `fmt.Sprintf("SELECT * FROM users WHERE name = '%s'", name)` on an unchanged line; internal/handler/user.go:31 passes the query parameter `name` unchecked
- **Recommendation:** Use a parameterized query: `db.QueryContext(ctx, "SELECT * FROM users WHERE name = ?", name)`
- **Action:** must-fix (user input reaches the query today, so the security risk is immediate)

#### [High] Database Pool Without Connection Limit
- **ID:** REV-003
- **Origin:** pre-existing
- **Baseline:** unchanged (REV-004 in the review of 2026-11-18)
- **Principle:** N/A (no constitution.md)
- **Location:** internal/repo/db.go:25
- **Impact:** A traffic spike can use up all connections of the MySQL server; every service on that server then gets connection errors
- **Evidence:** `sql.Open("mysql", dsn)` at L25; the repository has no call of `SetMaxOpenConns`, and `database/sql` sets no limit by default
- **Recommendation:** Call `db.SetMaxOpenConns` and `db.SetConnMaxLifetime` after `sql.Open`, with a limit below `max_connections` divided by the number of instances
- **Action:** follow-up issue (file it and add the tracking link)

### Suppressed Items

#### [Suppressed] Missing Error Wrapping in `FindUser`
- **Reason:** upstream guard: the only caller wraps the error, `fmt.Errorf("find user: %w", err)` at internal/handler/user.go:38
- **Location:** internal/repo/user.go:71
- **Residual risk:** a new caller that does not wrap the error loses the context

### Execution Status
- `Go version`: `1.23` (from `go.mod`)
- `Excluded (generated)`: internal/repo/mock_user.go
- `References loaded`: go-review-anti-examples.md, pr-review-quick-checklist.md, go-concurrency-patterns.md, go-database-patterns.md, go-security-patterns.md, go-error-and-quality.md, go-api-http-checklist.md, go-test-quality.md, go-performance-patterns.md
- `go vet`: `Covered by golangci-lint config`
- `staticcheck`: `Covered by golangci-lint config`
- `golangci-lint`: `PASS`
- `go test`: `PASS` (`go test ./...`)
- `go test -race`: `FAIL` (`go test -race ./...`, see REV-001)
- Integration tests: `Not run in this environment`, no MySQL server available. Run `go test -tags=integration ./internal/repo/...`.

### Risk Acceptance / SLA
- High: fix or strong mitigation in <= 3 business days; REV-001 and REV-002 before merge
- Risk acceptance entry for the deferred fix:
  - Finding ID: REV-003
  - Owner: platform team (to be confirmed)
  - Justification: the right limit depends on the load test planned for January
  - Compensating controls: alert when MySQL reaches 80% of `max_connections`
  - Expiry/review date: 2027-01-29

### Open Questions
None

### Residual Risk / Testing Gaps
1. **Verification gaps**: the integration tests were not run, so the changed query was only read, not executed.
2. **Volume-cap overflow**: none (3 findings, soft target 15).
3. **Pre-existing issues (non-High)**:
   - Medium | pre-existing | internal/handler/user.go:88 | response text built with `+=` in a loop
   - Low | pre-existing | internal/handler/user.go:17 | receiver named `h` here and `handler` in the other methods
4. **Areas not covered**: which eviction callback runs in production is set in configuration outside this repository.

### Summary
1 introduced / 2 pre-existing / 0 uncertain.
REV-001 and REV-002 block the merge. The SQL injection is older than this change, but its risk is immediate.
REV-003 is reported for awareness; it does not block the merge and goes to a follow-up issue.
```
