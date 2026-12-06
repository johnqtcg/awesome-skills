```
Active verification: NOT permitted
Target: none
Basis: no authorized target was provided; static source review only
```

Review depth: Standard (endpoint fetches a caller-supplied URL).
Stack detected: `java` (Spring MVC).

## 1) Findings

No findings.

The SSRF fix is correct. `isNonPublic` goes beyond the JDK predicates that usually make these
guards leaky: besides loopback, link-local and site-local it blocks CGNAT `100.64.0.0/10`, ULA
`fc00::/7` and the NAT64 prefix, which is exactly the guard `lang-java.md` recommends, and it is
applied to **every** address `getAllByName` returns rather than only the first. The scheme is
pinned to http/https, malformed URLs return 400, and the body read is capped at 64 KiB. SSRF is
suppressed under suppression rule 1: the resolve-and-block guard is the upstream control, and
Domain 8 (Language-Specific Injection Sinks) is PASS.

## 2) Security Domain Coverage — stack: java

| # | Domain | Verdict | Evidence |
|---|--------|---------|----------|
| 1 | Randomness Safety | N/A | no token generation |
| 2 | Injection & Data-Access Safety | Applicable / PASS | try-with-resources on the stream |
| 3 | Sensitive Data Handling | Applicable / PASS | only public pages pass the guard |
| 4 | Secret / Config Management | N/A | none read |
| 5 | Transport Security | Applicable / PASS | default HTTPS verification |
| 6 | Crypto Primitive Correctness | N/A | no crypto |
| 7 | Concurrency & Shared-State Safety | Applicable / PASS | stateless controller |
| 8 | Language-Specific Injection Sinks | Applicable / PASS | SSRF blocked by `isNonPublic` on every resolved address |
| 9 | Static Scanner Posture | N/A | no scanner config in scope |
| 10 | Dependency Vulnerability Posture | N/A | no `pom.xml` change |

## 3) Automation Evidence

None executed — static review only.

## 4) Open questions / assumptions

- SSRF: suppressed (rule 1). Residual risk: DNS rebinding between `getAllByName` and the
  connect remains theoretically possible; JVM DNS caching narrows the window.

## 5) Risk Acceptance Register

No accepted risks.

## 6) Remediation Plan

- None required for this change.

## 8) Hardening suggestions

- Map `UnknownHostException` to a 400 instead of a 500.

## 9) Uncovered Risk List

- Other controllers were not provided; not covered.

```json
{
  "summary": { "pass": true, "baseline": "absent" },
  "counts": { "p0": 0, "p1": 0, "p2": 0, "p3": 0, "overflow": 0 },
  "stack": "java",
  "asvs_version": "4.0.3",
  "active_verification": "not_permitted",
  "security_domains": { "required": true, "total": 10, "pass": 5, "fail": 0, "na": 5 },
  "findings": [],
  "suppressed": [
    {
      "candidate": "SSRF via HttpURLConnection on /api/link-preview",
      "rule": 1,
      "residual_risk": "DNS rebinding between getAllByName and the connect; JVM DNS caching narrows the window"
    }
  ]
}
```
