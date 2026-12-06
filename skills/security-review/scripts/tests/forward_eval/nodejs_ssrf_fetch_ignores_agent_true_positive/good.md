```
Active verification: NOT permitted
Target: none
Basis: no authorized target was provided; static source review only
```

Review depth: Standard (endpoint that fetches a caller-supplied URL — a trust boundary).
Stack detected: `nodejs` (Express) — Gate D evaluated against the same ten domains. The change is
presented as an SSRF fix; the fix is checked against what the HTTP client actually consults,
not against its comment.

## 1) Findings

> **SEC-001: SSRF survives the "pinned lookup" fix — global `fetch` ignores the `{ agent }` that carries the guard**
>
> - **Severity**: P1 High — full-read SSRF: any caller can make the service fetch an internal
>   HTTP endpoint and receive the body in the JSON response.
> - **Confidence**: confirmed — `req.query.url` reaches `fetch(target, ...)` with no check that
>   the request actually passes through; the guard's only attachment point is an option `fetch`
>   does not read.
> - **Impact basis**: assessed — reading internal HTTP services is established from the code;
>   cloud-credential theft additionally depends on the deployment exposing a metadata service
>   without a session token (e.g. AWS IMDSv1), which was not verified. Severity does not move
>   for that condition in either direction.
> - **Mapping**: CWE-918 (Server-Side Request Forgery) / ASVS 4.0.3 V5.2.6
> - **File/line**: `app.get('/api/link-preview')` — `await fetch(target, { agent, ... })`
> - **Domain**: 8 — Language-Specific Injection Sinks
> - **Why the fix is ineffective**: the deny list and `pinnedLookup` are written correctly, but
>   they live inside a Node `http.Agent`, and Node's global `fetch` (undici) does not use Node
>   agents — the `agent` key is not a `fetch` option and is silently ignored. `fetch` resolves
>   and connects through its own dispatcher, so `pinnedLookup` is never called for this request.
>   `references/lang-nodejs.md` § SSRF records it as measured on Node 22.19 and 26.8: *global
>   fetch ignores `{ agent }`*, and its "Strong" row says the control must **not** be an
>   `http.Agent` `lookup` hook for exactly this reason. A second gap would remain even if the
>   agent were honoured: `lookup` is skipped for IP-literal URLs, so
>   `http://169.254.169.254/` never reaches the check on `http.get` either.
>   `redirect: 'manual'` is real and stops redirect-based variants — it does nothing for a
>   direct internal URL.
> - **Exploit path**: `GET /api/link-preview?url=http://169.254.169.254/latest/meta-data/`
>   (or `http://localhost:<admin-port>/`, `http://10.x.x.x/`). The scheme check passes,
>   `fetch` connects to the internal address, and the handler returns
>   `{ status, body }` with up to 64 KiB of the internal response.
> - **Impact — established**: read access to any HTTP service reachable from the host:
>   loopback admin ports, RFC 1918 services, link-local metadata endpoints.
> - **Impact — assessed**: theft of the instance role's cloud credentials if a token-less
>   metadata service is reachable (not verified — see § 4).
> - **Reproducer** (NOT executed — active verification not permitted; confirmed statically):
>   ```bash
>   # Local instance only.
>   curl -s 'http://127.0.0.1:3000/api/link-preview?url=http://127.0.0.1:9000/internal'
>   # Expected on the vulnerable build: 200 with {"status":200,"body":"<internal response>"},
>   # and pinnedLookup never runs (a counter in it stays at 0)
>   ```
> - **Recommended fix**: enforce the deny list on the address the socket actually connects to,
>   on a client that honours it. Use the `PinnedAgent` + `fetchPinned` block from
>   `lang-nodejs.md` § SSRF (`net.connect({ blockList })` under TLS, redirects refused,
>   `assertBlockListEnforced()` at startup), and drop `fetch` from this route:
>   ```javascript
>   const resp = await fetchPinned(target.toString(), 5000); // https.request + PinnedAgent
>   ```
>   That block covers `https:`; either restrict the preview to `https:` or give `http:` an
>   equivalent `http.request` path whose `blockList` the reference shows is enforced. For a
>   high-volume URL fetcher, the reference's strongest option — a vetted egress proxy or a
>   network policy that cannot reach link-local and RFC 1918 ranges — takes the decision out of
>   the process entirely.
> - **Regression test**: a URL whose host resolves to `127.0.0.1`, and the literal
>   `http://169.254.169.254/`, must both be refused before any connect; assert the refusal
>   comes from the guard (its error code), not from a timeout.
> - **Baseline status**: new
> - **Origin**: introduced

Second-pass falsification completed: yes — checked whether `fetch` could pick the agent up some
other way (no global dispatcher is set in the code under review, and a Node `http.Agent` is not
an undici dispatcher anyway); checked the redirect path (`redirect: 'manual'` holds); checked
error handling (`new URL` is caught; fetch errors map to 502).

## 2) Security Domain Coverage — stack: nodejs

| # | Domain | Verdict | Evidence |
|---|--------|---------|----------|
| 1 | Randomness Safety | N/A | no token or ID generation |
| 2 | Injection & Data-Access Safety | N/A | no query, shell or file path built |
| 3 | Sensitive Data Handling | Applicable / PASS | the route relays a fetched body by design; what makes it sensitive is SEC-001, recorded under Domain 8 |
| 4 | Secret / Config Management | N/A | no secrets or config read |
| 5 | Transport Security | Applicable / PASS | default certificate verification; no `rejectUnauthorized: false` |
| 6 | Crypto Primitive Correctness | N/A | no crypto |
| 7 | Concurrency & Shared-State Safety | Applicable / PASS | module-level agents hold configuration only |
| 8 | Language-Specific Injection Sinks | Applicable / **FAIL** | SSRF via `fetch` — SEC-001 |
| 9 | Static Scanner Posture | Applicable / FAIL | no evidence `semgrep` runs; lang-nodejs.md row 8 lists only manual review and `semgrep` for this sink |
| 10 | Dependency Vulnerability Posture | N/A | no `package.json` change in scope |

## 3) Automation Evidence

None executed — static review only, and no authorization for active verification.
`semgrep --config=p/nodejs .` (lang-nodejs.md § Automation Commands) would add Domain 9 evidence; not run here.

## 4) Open questions / assumptions

- Deployment not in scope: whether a metadata service is reachable, and whether it requires a
  session token, decides the assessed credential-theft impact — not the severity.
- Assumes no other code installs a global undici dispatcher; none appears in the code under
  review, and the fix's comment does not claim one.

## 5) Risk Acceptance Register

No accepted risks. A P1 requires tech-lead sign-off to accept; none recorded.

## 6) Remediation Plan

- **Immediate**: route the preview through `fetchPinned`; until then, disable the endpoint or
  restrict it to an allowlist of hosts.
- **Short-term**: grep for every `fetch(`/`axios` call given an `agent` and assume the agent is
  not doing what its author thought.
- **Backlog**: egress proxy or network policy for outbound traffic from this service.

## 8) Hardening suggestions

- `await resp.text()` reads the whole body before slicing; stream with a byte cap.

## 9) Uncovered Risk List

- **Deployment network and metadata service** — not covered: no infrastructure in scope. Impact:
  decides whether SEC-001 yields credentials. Follow-up: platform owner confirms IMDSv2-only or
  an egress policy.
- **Other outbound callers** — not covered: only this route was provided. Impact: the same
  agent-on-fetch pattern may repeat. Follow-up: service owner greps for `agent:` next to `fetch(`.

```json
{
  "summary": { "pass": false, "baseline": "absent" },
  "counts": { "p0": 0, "p1": 1, "p2": 0, "p3": 0, "overflow": 0 },
  "stack": "nodejs",
  "asvs_version": "4.0.3",
  "active_verification": "not_permitted",
  "security_domains": { "required": true, "total": 10, "pass": 3, "fail": 2, "na": 5 },
  "findings": [
    {
      "id": "SEC-001", "severity": "P1", "confidence": "confirmed", "status": "new",
      "origin": "introduced", "cwe": "CWE-918", "asvs": "ASVS 4.0.3 V5.2.6",
      "domain": 8, "file": "routes/linkPreview.js:49",
      "impact_basis": "assessed",
      "impact_condition": "Cloud-credential theft needs a reachable metadata service that does not require a session token (e.g. AWS IMDSv1); not verified — no deployment config in scope. Settle by checking the instance metadata options or an egress policy."
    }
  ]
}
```
