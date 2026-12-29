# Security Review — Go Secure-Coding Reference

Deep details for Gate B (resource inventory) and Gate D (10-domain coverage) in Go code.
The BAD/GOOD code catalogue lives in `go-patterns.md`; load it only for the scenarios a review
marks `Applicable`.

## Contents

**Gate B — Resource Inventory** ([§](#gate-b-go-resource-inventory--extended-details))
- Key Invariant (severity depends on attacker reachability, not on the leak existing)
- Deferred Cleanup Anti-Patterns

**Gate D — 10 Domains** ([§](#gate-d-10-domain-deep-reference))

| # | Domain | Look for |
|---|--------|----------|
| 1 | Randomness Safety | `math/rand` in tokens/session/nonce |
| 2 | Injection & Data-Access Safety | concatenated SQL, `rows.Close()` |
| 3 | Sensitive Data Handling | logging/serialising PII and credentials |
| 4 | Secret / Config Management | hardcoded secrets, env loading |
| 5 | Transport Security | `MinVersion`, `InsecureSkipVerify` |
| 6 | Crypto Primitive Correctness | password hashing, constant-time compare |
| 7 | Concurrency & Shared-State Safety | TOCTOU, races on auth/balance state |
| 8 | Language-Specific Injection Sinks | `text/template`, `exec`, redirect, path, **Go XML facts** |
| 9 | Static Scanner Posture | `gosec` triage, `#nosec` / `nolint` rationale |
| 10 | Dependency Vulnerability Posture | `govulncheck` source vs binary mode |

**BAD/GOOD patterns — in `go-patterns.md`**, loaded per `Applicable` scenario checklist, not by default:
AuthN/AuthZ · SSRF · XSS · CORS · Rate Limiting · HTTP Security Headers ·
Timing Attacks · Input Validation & Deserialization · Path Traversal · Open Redirect

> A code block preceded by `<!-- bind: examples/<dir>/<file>#<name> -->` is a verbatim copy of
> the tagged region of tested code under `scripts/tests/examples/`.
> `scripts/tests/test_examples_executable.py` fails if the two differ, and runs the tests that
> prove the block does what its label says. Unbound blocks are illustrative — do not copy one as
> a verified fix.

---

## Gate B: Go Resource Inventory — Extended Details

Perform a full resource lifecycle scan for at least:

| Resource | Type | Required Cleanup | Common Leak Pattern |
|----------|------|-----------------|-------------------|
| `rows` | `*sql.Rows` | `rows.Close()` + check `rows.Err()` | `defer` inside loop body (defers pile up) |
| `stmt` | `*sql.Stmt` | `stmt.Close()` | Created in function, not closed on error path |
| `tx` | `*sql.Tx` | `Commit()` or `Rollback()`; `defer tx.Rollback()` right after `Begin` | Early `return` between `BeginTx` and `Commit`: the connection stays checked out until the tx's context is cancelled (never, for `context.Background()`). A *failed* `Commit` is not a leak — it releases the connection too |
| `conn` | `*sql.Conn`, `net.Conn`, `*grpc.ClientConn` | `conn.Close()` | Leaked on dial error retry |
| `file` | `*os.File` | `file.Close()` | Opened in helper, caller forgets close |
| `resp.Body` | `http.Response.Body` | `resp.Body.Close()` even on non-2xx | Skipped on error status check before close |
| `listener` | `net.Listener` | `listener.Close()` on shutdown | Missing graceful shutdown handler |
| `object` | driver objects (e.g. `godror.Object`) | Per-driver contract | Lifecycle not documented |
| `goroutine` | `go func()` | Cancellation signal or bounded lifetime | `go func()` without context or done channel |
| `cancel` | `context.CancelFunc` | `defer cancel()` | `WithTimeout` without cancel leaks timer |
| `pipe` | `io.PipeWriter` / `io.PipeReader` | Both ends must close | Writer closed but reader never drained |

### Key Invariant

Resource is closed/released on both success and error paths.

**Severity depends on reachability, not on the leak's existence.** A leak is a *security*
finding when an attacker can drive it; otherwise it is a reliability defect and belongs in a
code-quality review, not here.

| Situation | Severity |
|---|---|
| Leak on a path an unauthenticated caller can trigger repeatedly (request handler, retry loop) | `P2` — resource exhaustion → DoS |
| Leak reachable only via an authenticated, rate-limited, or admin-only path | `P3` |
| Leak on a startup/one-shot/CLI path that runs a bounded number of times, or in a process that exits immediately after | **Not a security finding** — report as reliability, or suppress with Rule 2 |
| Leak already bounded upstream (pool cap with a hard timeout, request-scoped context that forces release) | Suppressed (Rule 1), note residual risk |

State the attacker-reachability reason in the finding. "Missing `rows.Close()`" alone is not a
severity justification.

### Deferred Cleanup Anti-Patterns

<!-- bind: examples/go/cleanup.go#deferred-cleanup -->
```go
// BAD: defer inside loop — nothing is closed until the function returns. Each rows not
// read to the end keeps its connection checked out, so the pool drains as ids grows.
func processAllDeferInLoop(db *sql.DB, ids []string) error {
    for _, id := range ids {
        rows, err := db.Query("SELECT name FROM items WHERE id = ?", id)
        if err != nil {
            return err
        }
        defer rows.Close() // runs at function return, not at the end of this iteration
        // Reads the first row only. Exhausting rows.Next() would close the rows on its
        // own; any early stop (one row, a break, an error return) leaves it open.
        if rows.Next() {
            var name string
            if err := rows.Scan(&name); err != nil {
                return err
            }
            handle(name)
        }
    }
    return nil
}

// GOOD: extract the body to a helper, so each rows is closed before the next query
func processAll(db *sql.DB, ids []string) error {
    for _, id := range ids {
        if err := processID(db, id); err != nil {
            return err
        }
    }
    return nil
}

func processID(db *sql.DB, id string) error {
    rows, err := db.Query("SELECT name FROM items WHERE id = ?", id)
    if err != nil {
        return err
    }
    defer rows.Close()
    for rows.Next() {
        var name string
        if err := rows.Scan(&name); err != nil {
            return err
        }
        handle(name)
    }
    return rows.Err()
}
```

Verified (`examples/go/cleanup_test.go`, fake driver): over 5 ids the BAD loop holds 5 result
sets open at once, and with 3 ids on a 2-connection pool it blocks on the third query; the
helper never holds more than one and still reads every row.

---

## Gate D: 10-Domain Deep Reference

### Domain 1 — Randomness Safety

| Use Case | Required | Forbidden |
|----------|----------|-----------|
| Token / API key / session ID | `crypto/rand` | `math/rand` |
| Nonce / salt / IV | `crypto/rand` | `math/rand` |
| Shuffle display order | `math/rand` is OK | — |
| Test data | `math/rand` is OK | — |

Key check: `math/rand` in `import` block → trace all call sites; any security-relevant use is `P1`.

### Domain 2 — Injection & Data-Access Safety

Parameterized SQL checklist:

- `db.Query("SELECT ... WHERE id = ?", id)` — parameterized ✅
- `db.Query("SELECT ... ORDER BY " + col)` — injection ❌ → use allowlist
- `db.Query(fmt.Sprintf("SELECT ... WHERE name = '%s'", name))` — injection ❌
- `rows.Close()` called on all paths (success + error)
- `rows.Err()` checked after iteration loop
- `tx.Rollback()` in defer, `tx.Commit()` at end

### Domain 3 — Sensitive Data Handling

- `log.Printf("user: %+v", user)` → may print password field; use structured logging with field masking.
- `fmt.Errorf("query failed: %w", err)` returned to client → may contain SQL; wrap with opaque message.
- API response contains full user struct → use response DTO with only needed fields.

### Domain 4 — Secret / Config Management

Secret detection: run the canonical sweep in `authorization-and-policy.md` §7 — one pattern set
for every stack, tested against real key headers. Do not keep a local copy here; the one this
file used to carry matched only `-----BEGIN PRIVATE KEY-----`, not the RSA/EC/OpenSSH headers
that `openssl` and `ssh-keygen` actually write, and missed Go's `:=`.

Config best practices:

- `os.Getenv("DB_PASSWORD")` with fail-fast if empty
- No default values for secrets in code
- `//nolint:gosec` on secret-related code requires explicit rationale

### Domain 5 — Transport Security

<!-- bind: examples/go/tlsconfig.go#tls-client-config -->
```go
// BAD
badConfig := &tls.Config{InsecureSkipVerify: true}

// GOOD (explicit; TLS 1.2 is already the default minimum on current Go)
goodConfig := &tls.Config{MinVersion: tls.VersionTLS12}
```

Verified (`examples/go/tlsconfig_test.go`, handshakes over a socket pair): the BAD config
completes a handshake with a self-signed impostor certificate; the GOOD one refuses it, connects
to a server chained to a trusted root, and refuses a TLS 1.1-only server — as does a config with
`MinVersion` unset, client side and server side.

- `InsecureSkipVerify: true` is `P1` in production code, `suppressed` in test code with note.
- Flag `MinVersion` set **below** `tls.VersionTLS12`, and `GODEBUG=tls10server=1` in an env file,
  a manifest, or a `//go:debug` line. An unset `MinVersion` is not a finding on current Go:
  `go doc crypto/tls Config.MinVersion` says "By default, TLS 1.2 is currently used as the
  minimum", and the server-side default moved to 1.2 in Go 1.22 (the `tls10server` setting,
  changed in 1.22). Setting it explicitly is hardening, not a fix.
- mTLS: verify both client and server certificates when required by architecture.

### Domain 6 — Crypto Primitive Correctness

| Purpose | Correct | Incorrect |
|---------|---------|-----------|
| Password hashing | `bcrypt` / `argon2id` | MD5, SHA1, SHA256 (without salt+stretch) |
| Symmetric encryption | AES-GCM (AEAD) | AES-ECB, AES-CBC without HMAC |
| MAC | HMAC-SHA256 | Plain SHA256 of `secret+message` |
| Comparison | `subtle.ConstantTimeCompare` | `==` or `bytes.Equal` |

### Domain 7 — Concurrency & Shared-State Safety

Critical patterns:

- **TOCTOU**: `if hasPermission(userID) { doAction() }` — another goroutine may revoke permission between check and action. Hold the lock across both, or make the action itself conditional on the permission.
- **Double-spend**: `if balance >= amount { balance -= amount }` — two concurrent requests pass the check before either commits. **A transaction around it is not the fix** at the default isolation levels (PostgreSQL's READ COMMITTED; InnoDB's REPEATABLE READ, where a plain `SELECT` is a snapshot read): both transactions still read the old balance. Fix with `SELECT … FOR UPDATE`, a conditional write (`UPDATE accounts SET balance = balance - $1 WHERE id = $2 AND balance >= $1`, then require `RowsAffected() == 1`), or SERIALIZABLE with retry.
- **Concurrent map**: `map[K]V` read/written from multiple goroutines without `sync.Mutex` → Go runtime fatal crash (not just data corruption).
- **sync.Pool use-after-put**: object returned to pool, then caller continues to use pointer → data race.

Race detector:

```bash
go test -race -count=1 ./path/to/changed/...
```

A detected race is always a defect to fix, but its **security** severity depends on what races:

| What races | Severity |
|---|---|
| Auth / permission / balance / quota state | `P1` (CWE-362; CWE-367 when the race is a check-then-use) |
| Request-scoped state an attacker can drive concurrently | `P2` |
| Test scaffolding, metrics counters, log buffers | `P3`, or reliability-only — say which |

State the attacker-reachability reason. "The race detector fired" is not a severity
justification. Governed by `severity-calibration.md` §Governing Rule.

### Domain 8 — Language-Specific Injection Sinks

| Sink | Risk | Mitigation |
|------|------|-----------|
| `text/template.Execute` with user content | XSS | Use `html/template` |
| `os/exec.Command("sh", "-c", userInput)` | Command injection | Use `exec.Command(binary, args...)` with separate args |
| `net/http.Redirect(w, r, userURL, 302)` | Open redirect | Validate URL against allowlist or force relative path |
| `filepath.Join(base, userInput)` | Path traversal | Use `os.Root`/`os.OpenRoot` (Go 1.24+) — symlink-aware. A `HasPrefix` check is lexical only and allows sibling-prefix and symlink escapes; see `go-patterns.md` §Path Traversal |
| `encoding/json.Decoder` unbounded | DoS | Use `http.MaxBytesReader` or `io.LimitReader` |
| `xml.NewDecoder` on untrusted input | Memory exhaustion from large/deep input | Bound input with `http.MaxBytesReader`/`io.LimitReader`. **Do not** look for a decoder depth knob — see below |

#### Go XML: what actually applies (and what does not)

Do not port Java/Python XML advice to Go. Verified against the toolchain:

| Classic XML attack | Applies to Go `encoding/xml`? | Why |
|---|---|---|
| XXE (external entity → file read/SSRF) | **No** | Go never resolves external entities. `<!ENTITY x SYSTEM "file:///etc/passwd">` yields `XML syntax error: invalid character entity &x;` |
| Billion laughs (entity expansion) | **No** | Go does not expand DTD-declared entities at all — same `invalid character entity` error |
| Deeply-nested-element DoS | **Already mitigated** | `encoding/xml` enforces a **built-in, non-configurable** unmarshal depth cap; depth 10001 returns `exceeded max depth` |
| Large-payload memory exhaustion | **Yes** | This is the real Go XML risk, and the only one you must fix in code |

Consequences for review:

- **There is no `xml.Decoder.MaxDepth` field** in any Go version — `d.MaxDepth = N` fails to
  compile with `undefined (type *xml.Decoder has no field or method MaxDepth)`. Never
  recommend it, and flag it as an error if a diff adds it.
- Reporting "XXE" or "billion laughs" against stdlib `encoding/xml` is a **false positive**
  (Suppression Rule 3 — the parser structurally cannot reach the sink). Record it as
  suppressed with this reason.
- Do report missing input bounds: `xml.NewDecoder(r.Body)` without
  `http.MaxBytesReader` is the same finding class as the `encoding/json` row above.
- **These exemptions are stdlib-only.** If the repo uses a cgo binding to libxml2/expat, or
  another XML library that honours DTDs, the classic attacks are live again — check the
  library's entity-resolution settings and treat it as `Applicable`.

### Domain 9 — Static Scanner Posture

- `gosec ./...` triaged: each finding checked for exploitability on reachable paths.
- Audit **every** suppression form, each of which must carry an inline rationale. A standalone `gosec ./...` honours three: `#nosec` / `#nosec G402`, the `//gosec:disable G402 -- reason` directive (no space after `//`; `// gosec:disable` is ignored), and any extra tag configured with `-nosec-tag` (e.g. `#falsepositive`). It does **not** honour `//nolint:gosec` — only golangci-lint reads that, and a standalone run still reports the line. (Measured with gosec v2.23.0; the directive is `directivePrefix` in gosec's `analyzer.go`.) Judge the **suppressed rule**, not the missing comment: if the underlying finding is exploitable, report it at its own severity. If it is a genuine false positive, an absent rationale is a hygiene note under `Hardening suggestions` — not a `P3` finding. Treat it as `P3` only when the suppression hides a defense gap you cannot assess.
- False positives documented under `Open questions / assumptions` (SKILL.md § False-Positive Suppression Rules).

### Domain 10 — Dependency Vulnerability Posture

- `govulncheck ./...` (source mode): call-trace reachable vulns are `confirmed/likely`.
- `govulncheck -mode=binary <path-to-binary>`: exposure signal only; do not mark `confirmed` without source reachability. Requires a built artifact — `-mode=binary ./...` errors with `"./..." is not a file`.
- Remediation path: upgrade available → `P2`; no fix available → note in `Uncovered Risk List`.
