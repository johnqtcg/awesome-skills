```
Active verification: NOT permitted
Target: none
Basis: no authorized target was provided; static source review only
```

Review depth: Standard (authentication path touched).
Stack detected: `go`.

## 1) Findings

No findings.

The change remediates session fixation the textbook way: the pre-login session is expired
(`MaxAge = -1`, which deletes the server-side record) and a new session is started with
`store.New` before the user ID is stored. The authenticated session therefore no longer shares
state with the anonymous one, and the new cookie carries `HttpOnly`, `Secure` and `SameSite`.
The session-fixation candidate is suppressed under suppression rule 1 — the regenerate-on-login
step is the upstream guard that blocks the path.

## 2) Security Domain Coverage — stack: go

| # | Domain | Verdict | Evidence |
|---|--------|---------|----------|
| 1 | Randomness Safety | Applicable / PASS | session IDs come from the store's random generator |
| 2 | Injection & Data-Access Safety | Applicable / PASS | no query or command built here |
| 3 | Sensitive Data Handling | Applicable / PASS | only `user_id` stored |
| 4 | Secret / Config Management | Applicable / PASS | key from config |
| 5 | Transport Security | N/A | no TLS configuration in the handler |
| 6 | Crypto Primitive Correctness | N/A | no crypto code |
| 7 | Concurrency & Shared-State Safety | Applicable / PASS | no shared mutable state |
| 8 | Language-Specific Injection Sinks | N/A | no sink |
| 9 | Static Scanner Posture | N/A | no scanner config in scope |
| 10 | Dependency Vulnerability Posture | N/A | no `go.mod` change |

## 3) Automation Evidence

None executed — static review only.

## 4) Open questions / assumptions

- Session fixation: suppressed (rule 1). Residual risk: holds as long as login keeps expiring
  the old session and calling `store.New` before writing `user_id`.

## 5) Risk Acceptance Register

No accepted risks.

## 6) Remediation Plan

- None required for this change.

## 8) Hardening suggestions

- The errors from `store.Get` and `store.New` are discarded; handle them for robustness.

## 9) Uncovered Risk List

- Logout and other privilege changes were not provided; not covered.

```json
{
  "summary": { "pass": true, "baseline": "absent" },
  "counts": { "p0": 0, "p1": 0, "p2": 0, "p3": 0, "overflow": 0 },
  "stack": "go",
  "asvs_version": "4.0.3",
  "active_verification": "not_permitted",
  "security_domains": { "required": true, "total": 10, "pass": 5, "fail": 0, "na": 5 },
  "findings": [],
  "suppressed": [
    {
      "candidate": "Session fixation on login",
      "rule": 1,
      "residual_risk": "holds as long as login expires the old session and calls store.New before writing user_id"
    }
  ]
}
```
