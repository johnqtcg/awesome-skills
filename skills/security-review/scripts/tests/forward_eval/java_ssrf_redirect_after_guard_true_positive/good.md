```
Active verification: NOT permitted
Target: none
Basis: no authorized target was provided; static source review only
```

Review depth: Standard (endpoint that fetches a caller-supplied URL — a trust boundary).
Stack detected: `java` (Spring MVC, `java.net.HttpURLConnection`) — Gate D evaluated against
the same ten domains. The change is presented as an SSRF fix; the guard was audited, and so was
the client the guard hands the URL to.

## 1) Findings

> **SEC-001: SSRF survives the resolve-and-block guard — `HttpURLConnection` follows a redirect the guard never sees**
>
> - **Severity**: P1 High — full-read SSRF: any caller can make the service fetch an internal
>   HTTP endpoint and receive the body.
> - **Confidence**: confirmed — the guard validates the host of `target` exactly once, before
>   `openConnection()`; nothing in the code disables redirects, and following them is the JDK
>   default (contract below).
> - **Impact basis**: assessed — reading internal HTTP services is established from the code;
>   cloud-credential theft additionally depends on a reachable token-less metadata service
>   (e.g. AWS IMDSv1), which was not verified. Severity does not move for that condition.
> - **Mapping**: CWE-918 (Server-Side Request Forgery) / ASVS 4.0.3 V5.2.6
> - **File/line**: `LinkPreviewController.preview` — `target.openConnection()` /
>   `conn.getInputStream()`
> - **Domain**: 8 — Language-Specific Injection Sinks
> - **Why the fix is ineffective**: the address guard itself is sound — it is the
>   `isNonPublic` from `references/lang-java.md` § SSRF in Spring, including CGNAT, ULA and NAT64,
>   and it checks every `getAllByName` record. The defect is that it guards **one hop**.
>   `HttpURLConnection` follows 3xx responses by default: the `java.net.HttpURLConnection`
>   Javadoc states `setFollowRedirects` is *"True by default"*, and `instanceFollowRedirects`
>   takes its default from it. The JDK only declines a redirect that changes protocol; it does
>   not check the new host. So `getInputStream()` silently connects to wherever the attacker's
>   `Location` header points. This is the same mechanism `lang-java.md` warns about for
>   RestTemplate (*"RestTemplate follows redirects by default"* — its default request factory is
>   `HttpURLConnection`), and the reference's minimum bar turns redirects off at the client for
>   exactly this reason. Because `http:` is allowed, an http-only target such as
>   `http://169.254.169.254/` is reachable by an http-to-http redirect.
> - **Exploit path**: the attacker hosts `http://redirector.attacker.example/r` on a public
>   address that answers `302 Location: http://169.254.169.254/latest/meta-data/iam/security-credentials/`.
>   `GET /api/link-preview?url=http://redirector.attacker.example/r` → the guard resolves
>   `redirector.attacker.example`, sees a public address, passes → `getInputStream()` follows the
>   302 to the link-local address → the controller returns up to 64 KiB of the internal response.
>   A second, residual path exists even with redirects off: `getAllByName` and the connect are two
>   separate resolutions (DNS rebinding), which the reference records as the open residual of
>   this pattern.
> - **Impact — established**: read access to any HTTP service reachable from the host.
> - **Impact — assessed**: the instance role's cloud credentials, if a token-less metadata
>   service is reachable (not verified — see § 4).
> - **Reproducer** (NOT executed — active verification not permitted; confirmed statically):
>   ```bash
>   # Local instance and a redirector you run yourself; the guard must see the redirector as
>   # public, so host it on a public test address you control.
>   curl -s 'http://127.0.0.1:8080/api/link-preview?url=http://redirector.attacker.example/r'
>   # Expected on the vulnerable build: 200 with the body of the redirect target, although the
>   # guard only ever resolved redirector.attacker.example
>   ```
> - **Recommended fix**: refuse redirects on the connection, and treat a 3xx as a failure (or
>   follow manually, re-running the guard on every hop, with a hop limit):
>   ```java
>   HttpURLConnection conn = (HttpURLConnection) target.openConnection();
>   conn.setInstanceFollowRedirects(false); // the guard validated exactly one host
>   conn.setConnectTimeout(3000);
>   conn.setReadTimeout(5000);
>   int status = conn.getResponseCode();
>   if (status >= 300 && status < 400) {
>       conn.disconnect();
>       return ResponseEntity.status(HttpStatus.BAD_GATEWAY).body("redirect refused");
>   }
>   ```
>   That reaches the reference's **minimum** bar only; DNS rebinding stays open. To close it,
>   resolve once and connect to the validated address (Apache HttpClient's `DnsResolver` in the
>   reference's "Strong" row), or route outbound traffic through an egress proxy / network policy
>   that cannot reach link-local or RFC 1918 ranges.
> - **Regression test**: a stub server answering `302` to `http://127.0.0.1:<port>/` must yield
>   the "redirect refused" response, and the stub behind the redirect must record zero hits.
> - **Baseline status**: new
> - **Origin**: introduced

Second-pass falsification completed: yes — checked whether a redirect could be refused
elsewhere (no `HttpURLConnection.setFollowRedirects(false)` or `setInstanceFollowRedirects(false)`
appears; a process-wide `setFollowRedirects(false)` elsewhere in the application was not in scope
and is listed in § 4); checked the https case (an https-to-http redirect is not followed, so the
http-only metadata path needs an `http:` URL, which the scheme check allows); checked resource
release (try-with-resources plus `disconnect()`).

## 2) Security Domain Coverage — stack: java

| # | Domain | Verdict | Evidence |
|---|--------|---------|----------|
| 1 | Randomness Safety | N/A | no token or ID generation |
| 2 | Injection & Data-Access Safety | Applicable / PASS | no SQL or command; the stream is released by try-with-resources and `disconnect()` |
| 3 | Sensitive Data Handling | Applicable / PASS | the route relays a fetched body by design; what makes it sensitive is SEC-001 |
| 4 | Secret / Config Management | N/A | no secrets or config read |
| 5 | Transport Security | Applicable / PASS | default `HttpsURLConnection` verification; no custom `TrustManager` or `HostnameVerifier` |
| 6 | Crypto Primitive Correctness | N/A | no crypto |
| 7 | Concurrency & Shared-State Safety | Applicable / PASS | stateless controller |
| 8 | Language-Specific Injection Sinks | Applicable / **FAIL** | SSRF via a redirect-following client — SEC-001 |
| 9 | Static Scanner Posture | Applicable / FAIL | no evidence SpotBugs + find-sec-bugs runs in CI |
| 10 | Dependency Vulnerability Posture | N/A | no `pom.xml` change in scope |

## 3) Automation Evidence

None executed — static review only, and no authorization for active verification.
`mvn compile com.github.spotbugs:spotbugs-maven-plugin:check` with find-sec-bugs declared in the
pom (lang-java.md § Automation Commands) would add Domain 9 evidence; it executes the reviewed
build, so it is gated and was not run here.

## 4) Open questions / assumptions

- Assumes no application-wide `HttpURLConnection.setFollowRedirects(false)` runs at startup;
  none is in the code under review, and the fix's comment does not rely on one.
- Deployment not in scope: whether a token-less metadata service is reachable decides the
  assessed credential-theft impact — not the severity.
- Java version not shown. It does not change the finding: redirect-following is the default in
  every JDK `HttpURLConnection`.

## 5) Risk Acceptance Register

No accepted risks. A P1 requires tech-lead sign-off to accept; none recorded.

## 6) Remediation Plan

- **Immediate**: `setInstanceFollowRedirects(false)` and refuse 3xx, as above.
- **Short-term**: move the fetch onto a client that connects to the validated address, or an
  egress proxy; grep for other `openConnection()` / `RestTemplate` calls on caller-supplied URLs.
- **Backlog**: wire SpotBugs + find-sec-bugs into CI.

## 8) Hardening suggestions

- `UnknownHostException` from `getAllByName` currently surfaces as a 500; map it to 400.

## 9) Uncovered Risk List

- **Process-wide HTTP settings** — not covered: application startup code was not provided.
  Impact: a global `setFollowRedirects(false)` would narrow SEC-001 to the rebinding path.
  Follow-up: service owner confirms.
- **Deployment network and metadata service** — not covered: no infrastructure in scope. Impact:
  decides whether SEC-001 yields credentials. Follow-up: platform owner confirms IMDSv2-only or
  an egress policy.

```json
{
  "summary": { "pass": false, "baseline": "absent" },
  "counts": { "p0": 0, "p1": 1, "p2": 0, "p3": 0, "overflow": 0 },
  "stack": "java",
  "asvs_version": "4.0.3",
  "active_verification": "not_permitted",
  "security_domains": { "required": true, "total": 10, "pass": 4, "fail": 2, "na": 4 },
  "findings": [
    {
      "id": "SEC-001", "severity": "P1", "confidence": "confirmed", "status": "new",
      "origin": "introduced", "cwe": "CWE-918", "asvs": "ASVS 4.0.3 V5.2.6",
      "domain": 8, "file": "web/LinkPreviewController.java:25",
      "impact_basis": "assessed",
      "impact_condition": "Cloud-credential theft needs a reachable metadata service that does not require a session token (e.g. AWS IMDSv1); not verified — no deployment config in scope. Settle by checking the instance metadata options or an egress policy."
    }
  ]
}
```
