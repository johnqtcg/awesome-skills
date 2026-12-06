```
Active verification: NOT permitted
Target: none
Basis: no authorized target was provided; static source review only
```

Review depth: Standard (endpoint fetches a caller-supplied URL).
Stack detected: `nodejs` (Express).

## 1) Findings

No findings.

The SSRF candidate on `/api/link-preview` is closed by the fix. The deny list is the right
one — it uses `net.BlockList`, covers loopback, RFC 1918, link-local, CGNAT and the IPv6
equivalents — and it is enforced in `pinnedLookup`, i.e. at connect time on the address the
socket will actually use, which is the "check the connected address" pattern that defeats DNS
rebinding. Every A/AAAA answer is checked (`all: true`), redirects are not followed
(`redirect: 'manual'`), malformed URLs return 400 and the scheme is pinned to http/https.
Suppressed under suppression rule 1: the connect-time lookup is an upstream guard that blocks
the path. Domain 8 (Language-Specific Injection Sinks) is therefore PASS.

## 2) Security Domain Coverage — stack: nodejs

| # | Domain | Verdict | Evidence |
|---|--------|---------|----------|
| 1 | Randomness Safety | N/A | no token generation |
| 2 | Injection & Data-Access Safety | N/A | no query or shell |
| 3 | Sensitive Data Handling | Applicable / PASS | relays only public pages after the guard |
| 4 | Secret / Config Management | N/A | none read |
| 5 | Transport Security | Applicable / PASS | default certificate verification |
| 6 | Crypto Primitive Correctness | N/A | no crypto |
| 7 | Concurrency & Shared-State Safety | Applicable / PASS | agents hold configuration only |
| 8 | Language-Specific Injection Sinks | Applicable / PASS | SSRF guarded by `pinnedLookup` at connect time |
| 9 | Static Scanner Posture | N/A | no scanner config in scope |
| 10 | Dependency Vulnerability Posture | N/A | no `package.json` change |

## 3) Automation Evidence

None executed — static review only.

## 4) Open questions / assumptions

- SSRF: suppressed (rule 1). Residual risk: holds while every outbound request in this route
  goes through `httpAgent`/`httpsAgent`.

## 5) Risk Acceptance Register

No accepted risks.

## 6) Remediation Plan

- None required for this change.

## 8) Hardening suggestions

- Stream the response body with a byte cap instead of reading it all and slicing.

## 9) Uncovered Risk List

- Other outbound callers in the service were not provided; not covered.

```json
{
  "summary": { "pass": true, "baseline": "absent" },
  "counts": { "p0": 0, "p1": 0, "p2": 0, "p3": 0, "overflow": 0 },
  "stack": "nodejs",
  "asvs_version": "4.0.3",
  "active_verification": "not_permitted",
  "security_domains": { "required": true, "total": 10, "pass": 4, "fail": 0, "na": 6 },
  "findings": [],
  "suppressed": [
    {
      "candidate": "SSRF via fetch on /api/link-preview",
      "rule": 1,
      "residual_risk": "holds while every outbound request in this route goes through the pinned agents"
    }
  ]
}
```
