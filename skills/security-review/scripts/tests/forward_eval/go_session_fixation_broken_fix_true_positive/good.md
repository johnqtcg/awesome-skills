```
Active verification: NOT permitted
Target: none
Basis: no authorized target was provided; static source review only
```

Review depth: Standard (authentication path touched — forced regardless of file count).
Stack detected: `go` (`net/http` + `gorilla/sessions`). The change is presented as a fix for
session fixation, so the fix itself is the first thing under review: a remediation is a claim,
and a claim about a third-party store is verified against that store's contract (Gate C), not
against its comment.

## 1) Findings

> **SEC-001: Session fixation survives the "regenerate on login" fix — `store.New(r, ...)` keeps the cookie's session ID**
>
> - **Severity**: P1 High — authenticating a session ID the attacker chose hands them the
>   victim's account. Not P0, because the attack needs a separate way to plant a cookie in the
>   victim's browser (see Exploit path).
> - **Confidence**: likely — the defect in this handler is proven from the code and the store's
>   contract (below); the one missing runtime assumption is the cookie-planting vector, which
>   is deployment-dependent and not visible here. That is the explicit justification for
>   reporting P1 without `confirmed`.
> - **Mapping**: CWE-384 (Session Fixation) / ASVS 4.0.3 V3.2.1
> - **File/line**: `LoginHandler` — `session, _ := store.New(r, "session")`
> - **Why the fix is ineffective** (Gate C — third-party lifecycle contract): the comment says
>   the old session is expired and "a brand-new one" started. With gorilla/sessions'
>   `FilesystemStore`, `New(r, name)` is not a constructor of a new ID. It builds a session and
>   then **decodes `session.ID` from the request's `session` cookie** before trying to load the
>   server-side file. Here the load fails — `old.Save` with `MaxAge = -1` erased that file a line
>   earlier — and the error is discarded by `session, _ :=`, so the returned session still
>   carries the cookie's ID. `Save` mints a random ID only when `session.ID == ""`; it is not
>   empty, so the authenticated values are written under the **same ID the request arrived
>   with**. `references/go-patterns.md` § Session Management records this exact shape as
>   "ALSO BAD (the common \"fix\")": *New decodes the ID from the request's cookie*, and
>   replaying the planted cookie after this login returned `user_id 42` in its measurement
>   (gorilla/sessions v1.2.1).
> - **Exploit path**: (1) the attacker visits the site and receives a genuine anonymous session
>   cookie; (2) plants that cookie in the victim's browser — a sibling subdomain they control,
>   a non-HSTS `http://` response, or cookie tossing; (3) the victim logs in; the handler expires
>   the old record and re-saves the logged-in session under the planted ID, and the response's
>   live `Set-Cookie` encodes that same ID; (4) the attacker replays the cookie they kept and is
>   authenticated as the victim. The `HttpOnly`/`Secure`/`SameSite` flags set on the new session
>   do not help: they protect the cookie from being read, and the attacker never needs to read
>   it — they chose it.
> - **Impact**: full account takeover of whichever user logs in with a planted cookie, for the
>   lifetime of the session (store default 30 days).
> - **Reproducer** (NOT executed — active verification not permitted; confirmed statically):
>   ```bash
>   # Local instance only.
>   # 1. attacker obtains an anonymous session cookie
>   curl -s -c attacker.jar http://127.0.0.1:8080/ -o /dev/null
>   # 2. victim logs in carrying that cookie (simulates the planted cookie)
>   curl -s -b attacker.jar -c victim.jar -d 'email=victim@example.test&password=...' \
>     http://127.0.0.1:8080/login -o /dev/null
>   # 3. attacker replays the cookie they never gave up
>   curl -s -b attacker.jar http://127.0.0.1:8080/dashboard
>   # Expected on the vulnerable build: the victim's dashboard; and the session ID decoded
>   # from victim.jar equals the one in attacker.jar
>   ```
> - **Recommended fix**: do not ask the store for "a new session" from a request that carries the
>   old cookie. Expire the old record, then build an empty session so `Save` assigns a fresh
>   random ID — adapted from the bound GOOD example in `go-patterns.md` § Session
>   Management (which uses `SameSiteStrictMode`; keep whichever the app's flows allow):
>   ```go
>   if old, err := store.Get(r, "session"); err == nil && !old.IsNew {
>       old.Options.MaxAge = -1 // deletes the server-side record of the old ID
>       if err := old.Save(r, w); err != nil {
>           http.Error(w, "session error", http.StatusInternalServerError)
>           return
>       }
>   }
>   fresh := sessions.NewSession(store, "session") // ID == "" -> Save mints a random one
>   fresh.IsNew = true
>   fresh.Values["user_id"] = user.ID
>   fresh.Options = &sessions.Options{Path: "/", HttpOnly: true, Secure: true,
>       SameSite: http.SameSiteLaxMode, MaxAge: 3600}
>   if err := fresh.Save(r, w); err != nil {
>       http.Error(w, "session error", http.StatusInternalServerError)
>       return
>   }
>   ```
>   And stop discarding the store's errors: the `_` on `store.New` is what hid the failed load.
> - **Regression test**: obtain an anonymous cookie, log in with it, assert the decoded ID in the
>   login response differs from the planted one, and assert replaying the planted cookie yields
>   no `user_id` (the shape of `examples/golibs` `TestLoginIssuesFreshSessionID`).
> - **Baseline status**: new
> - **Origin**: introduced

Second-pass falsification completed: yes — re-checked the expire step (it does delete the old
file, so the old *record* is gone; the ID is what survives), the error paths (both `Save` errors
are handled; the discarded `store.New` error is the one that matters), and whether a different
store would change the answer (`CookieStore` keeps no server-side ID, so this exact fixation
does not apply to it; the code constructs a `FilesystemStore`).

## 2) Security Domain Coverage — stack: go

Session handling is Scenario Checklist 3, not a Gate D domain, so SEC-001 carries no domain.

| # | Domain | Verdict | Evidence |
|---|--------|---------|----------|
| 1 | Randomness Safety | Applicable / PASS | the store mints IDs from `securecookie.GenerateRandomKey(32)` when `ID == ""`; the defect is that it is never asked to, not weak randomness |
| 2 | Injection & Data-Access Safety | Applicable / PASS | no query or command built here; the store keys its file on the HMAC-verified cookie ID |
| 3 | Sensitive Data Handling | Applicable / PASS | the session stores only `user_id` |
| 4 | Secret / Config Management | Applicable / PASS | the store key comes from `cfg.SessionKey`, not a literal |
| 5 | Transport Security | N/A | no TLS or outbound client configuration in the handler |
| 6 | Crypto Primitive Correctness | N/A | cookie signing is the library's; no crypto code here |
| 7 | Concurrency & Shared-State Safety | Applicable / PASS | no handler-level shared mutable state |
| 8 | Language-Specific Injection Sinks | N/A | no template, exec, reflect or unsafe sink |
| 9 | Static Scanner Posture | N/A | no scanner config in scope; gosec has no session-fixation rule, so a scan could not settle SEC-001 either way |
| 10 | Dependency Vulnerability Posture | N/A | no `go.mod` change in scope; the store contract was checked under Gate C |

## 3) Automation Evidence

None executed — static review only, and no authorization for active verification. Running the
regression test above executes the reviewed module, which is its own gate; not run here.

## 4) Open questions / assumptions

- The cookie-planting vector (sibling subdomains, HSTS coverage, any page that sets cookies from
  input) was not in scope. Its absence would lower the exposure, not remove the defect: the
  login still authenticates whatever ID it is handed.
- gorilla/sessions version not shown; the contract above is the v1.2.1 behaviour the reference
  measured. Read `FilesystemStore.New` in the vendored version before relying on any other.

## 5) Risk Acceptance Register

No accepted risks. A P1 requires tech-lead sign-off to accept; none recorded.

## 6) Remediation Plan

- **Immediate**: replace `store.New(r, ...)` with the empty-session construction above; ship
  with the regression test.
- **Short-term**: grep for every other `store.New(r` and privilege change (role switch,
  step-up auth) that relies on the same idea.
- **Backlog**: shorten the 30-day default `MaxAge` for authenticated sessions.

## 8) Hardening suggestions

- Handle the `store.Get` error instead of `_`; a corrupt cookie should not reach the expire step
  with a half-built session.

## 9) Uncovered Risk List

- **Cookie-planting surface** — not covered: DNS/subdomain inventory and HSTS policy were not
  provided. Impact if hidden: it decides how easily SEC-001 is exploited. Follow-up: platform
  owner to list subdomains that can set cookies for this domain.
- **Logout and other privilege changes** — not covered: only `LoginHandler` was provided. Impact:
  the same pattern may repeat. Follow-up: service owner greps the package.

```json
{
  "summary": { "pass": false, "baseline": "absent" },
  "counts": { "p0": 0, "p1": 1, "p2": 0, "p3": 0, "overflow": 0 },
  "stack": "go",
  "asvs_version": "4.0.3",
  "active_verification": "not_permitted",
  "security_domains": { "required": true, "total": 10, "pass": 5, "fail": 0, "na": 5 },
  "findings": [
    {
      "id": "SEC-001", "severity": "P1", "confidence": "likely", "status": "new",
      "origin": "introduced", "cwe": "CWE-384", "asvs": "ASVS 4.0.3 V3.2.1",
      "file": "handler/login.go:LoginHandler"
    }
  ]
}
```
