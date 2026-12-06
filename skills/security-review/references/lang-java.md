# Security Review — Java / Spring Extension

Java/Spring idioms for the **same ten Gate D domains** — numbering and names are
stack-independent and defined once in `authorization-and-policy.md` §2. This file supplies the
Java-specific evidence for each; it does not replace or renumber them. All other gates (A-C,
E-F), scenario checklists, severity model, and output contract are unchanged.

## Contents
[Domain Checklist](#domain-checklist) · [SQL Injection](#sql-injection) ·
[SSRF in Spring](#ssrf-in-spring) · [TLS Configuration](#tls-configuration) ·
[Password Hashing](#password-hashing)

---

## Domain Checklist

All ten are evaluated for every Java review. Where the row says *no Java-specific idiom*, judge
the domain against its canonical question in `authorization-and-policy.md` §2 — do not skip it.

| # | Domain | Java/Spring check | Tool |
|---|--------|-------------------|------|
| 1 | Randomness Safety | `SecureRandom` for tokens/session IDs/resets. **`java.util.Random` / `Math.random()` never** for security values; do not seed `SecureRandom` with a constant | `find-sec-bugs` (`PREDICTABLE_RANDOM`). Core SpotBugs' only related pattern, `DMI_RANDOM_USED_ONLY_ONCE` (bad practice), is documented for a `Random` created, used for one value and discarded — not for one kept and reused |
| 2 | Injection & Data-Access Safety | No concatenated SQL/JPQL → `@Query` with `?1`/named params or `CriteriaBuilder`; no SpEL with user input in `@Value`/`@PreAuthorize`. Release: try-with-resources on `Connection`/`Statement`/`ResultSet`/`InputStream` | `spotbugs`, `find-sec-bugs` |
| 3 | Sensitive Data Handling | No PII/secrets in `log.info()`; structured logging with field masking; **no `e.printStackTrace()`** in production; DTOs rather than entities on responses (avoid lazy-loading leaks) | `spotbugs` |
| 4 | Secret / Config Management | `application.yml` secrets via `${VAULT_*}` or Spring Cloud Vault; no plaintext passwords in committed profiles | `rg` pattern sweep |
| 5 | Transport Security | The minimum is set by the **enabled-protocols list**, not by a name: `server.ssl.enabled-protocols` (Spring Boot; `server.ssl.protocol` only names the `SSLContext` algorithm), `SSLParameters.setProtocols` / `setEnabledProtocols`, `jdk.tls.client.protocols`, `https.protocols`, and `jdk.tls.disabledAlgorithms` in `java.security` — flag TLSv1/TLSv1.1 re-enabled in any of them. `SSLContext.getInstance("SSL")` is not itself a finding (§TLS Configuration). No all-trusting `TrustManager` or `HostnameVerifier` returning true | manual review |
| 6 | Crypto Primitive Correctness | `BCryptPasswordEncoder`/`Argon2PasswordEncoder`, not MD5/SHA1; **`MessageDigest.isEqual()`** for secret comparison, not `String.equals`; no ECB mode; explicit IV handling | `find-sec-bugs` |
| 7 | Concurrency & Shared-State Safety | Spring singletons are shared across all requests — **no mutable instance fields in `@Service`/`@Controller`**; `@Transactional` boundaries must cover check-then-act on balances/permissions (and a transaction alone does not serialise a read-then-write: use `SELECT … FOR UPDATE` or a conditional `UPDATE`); no `SimpleDateFormat` or other non-thread-safe fields held by singletons | manual review |
| 8 | Language-Specific Injection Sinks | **Deserialization**: no `ObjectInputStream.readObject` on untrusted input; Jackson `DefaultTyping` disabled or allowlisted; XXE — `DocumentBuilderFactory`/`SAXParserFactory` must set `disallow-doctype-decl` (an explicit `FEATURE_SECURE_PROCESSING` blocks external entities only on the JDK's built-in parser and leaves DTDs on — see below); SSRF via `RestTemplate`/`WebClient` (see §SSRF) | `spotbugs`, `semgrep` |
| 9 | Static Scanner Posture | `spotbugs` + `find-sec-bugs` run and triaged; every `@SuppressWarnings`/`@SuppressFBWarnings` carries a rationale | `mvn compile com.github.spotbugs:spotbugs-maven-plugin:check` with find-sec-bugs declared in the pom (§Automation Commands) |
| 10 | Dependency Vulnerability Posture | `mvn dependency:tree` for transitives; `OWASP dependency-check-maven` or `snyk`. Prefer reachability evidence over raw CVE counts | `dependency-check`, `snyk` |

> Auth (`@PreAuthorize`/`@Secured`, `SecurityFilterChain` order, CSRF for session auth) and
> input validation (`@Valid`, `@Size`/`@Pattern`, `spring.servlet.multipart.max-*`) belong to
> **Scenario Checklists 1 and 2**, not Gate D.

Unlike Go, **XXE applies to Java by default**: the JDK's built-in `DocumentBuilderFactory` read a
local file through an external entity. Do not carry the Go XML exemption across
(`go-secure-coding.md` §Go XML). Two corrections to common lore, measured on JDK 8u461
(`examples/java`):

- **`FEATURE_SECURE_PROCESSING` stops the file read, not the DTD — and only when set
  explicitly.** On the built-in JAXP, `setFeature(FEATURE_SECURE_PROCESSING, true)` restricts
  `accessExternalDTD`: the external-entity file read failed for `DocumentBuilderFactory` and
  `SAXParserFactory` alike, while an internal entity still expanded. So FSP-hardened code is
  **not** a confirmed XXE file read on that parser. The protection is conditional, though:
  `getFeature` already reports FSP `true` on a default factory that reads the file; an
  `ACCESS_EXTERNAL_DTD` attribute or the `javax.xml.accessExternalDTD` system property outranks
  it (both measured; `jaxp.properties` too, per the JDK source's `XMLSecurityPropertyManager`);
  and with `xercesImpl` 2.11.0 on the classpath — checked by hand, not in `examples/java` —
  `newInstance()` returned Apache's factory, which rejects `accessExternalDTD` as unrecognised,
  and FSP blocked nothing. The control is `disallow-doctype-decl`, which refused every DOCTYPE
  in both parsers.
- **Billion laughs is bounded by default** in the JDK's own parser: it stops at 64 000 entity
  expansions (`JAXP00010001`). Report entity-expansion DoS only where that limit is raised
  (`jdk.xml.entityExpansionLimit`), secure processing is switched off, or a different parser
  (an Apache Xerces jar on the classpath) is in use — its defaults were not measured here.

## Secure Pattern Examples

### Unsafe Deserialization

<!-- bind: examples/java/Deserialization.java#java-deserialization-bad -->
```java
// BAD: ObjectInputStream on untrusted data
ObjectInputStream ois = new ObjectInputStream(request.getInputStream());
Object obj = ois.readObject(); // reconstructs an arbitrary object graph from attacker bytes
```

```java
// GOOD: use JSON with type validation
ObjectMapper mapper = new ObjectMapper();
// do NOT enable default typing:
// mapper.enableDefaultTyping(); // DANGEROUS
MyDTO dto = mapper.readValue(request.getInputStream(), MyDTO.class);
```

The BAD block runs in `examples/java`: a stream naming a class the caller never asked for came
back as that class, and its `readObject` ran. The GOOD block is not run there (no Jackson on the
harness classpath).

**What is established from the code, and what is not.** `readObject` on untrusted bytes is
CWE-502 and reachability is provable statically. Two claims often get merged into one:

| Claim | Established by | Note |
|---|---|---|
| untrusted input reaches `readObject` unfiltered | the code | this is the finding; rate it from class + reachability |
| arbitrary `Serializable` types are instantiated and their `readObject`/`readResolve`/`validateObject` run; an adversarial graph can exhaust CPU/heap | the code | no gadget library needed |
| **remote code execution** | a gadget chain reachable on **this** classpath | **not** established by the code — report as assessed and name the check (`mvn dependency:tree`) |

Do not lower the severity because no gadget was found: absence of a known chain is not a
control and the classpath moves with every dependency bump. Do not state the RCE impact in
the indicative either — see `references/anti-examples.md` AE-8 and SKILL.md § Evidence
Confidence.

**JEP 290 filter — check the target's Java version before recommending an API.** The two
forms are not interchangeable, and naming the wrong one produces advice that does not build:

| Target | Filter API |
|---|---|
| Java 9+ | `java.io.ObjectInputFilter`; per-stream `in.setObjectInputFilter(ObjectInputFilter.Config.createFilter("com.example.Dto;java.lang.String;!*"))` |
| Java 8 (8u121+) | `java.io.ObjectInputFilter` **does not exist**. Use `-Djdk.serialFilter=...`, or the internal `sun.misc.ObjectInputFilter.Config.setObjectInputFilter(stream, filter)` — a **static two-argument** call, not a method on the stream, and an internal API that compiles with a proprietary-API warning |
| Java 17+ | additionally a filter factory: `ObjectInputFilter.Config.setSerialFilterFactory(...)` for per-context filters |

Verified on this repo's toolchain (JDK 1.8.0_461): `javac` rejects `java.io.ObjectInputFilter`
outright, `sun.misc.ObjectInputFilter` compiles with a warning, and the JVM accepts
`-Djdk.serialFilter`. When reviewing, read the `<maven.compiler.release>` / `sourceCompatibility`
before writing the remediation, and treat any filter as a **mitigation**: an allowlist bounds
which classes may be constructed, it does not make native deserialization of network input safe.

### SQL Injection

<!-- bind: examples/java/SqlInjection.java#java-sql-bad -->
```java
// BAD: string concatenation
String query = "SELECT * FROM users WHERE name = '" + name + "'";
Statement stmt = conn.createStatement();
ResultSet rs = stmt.executeQuery(query);
```

<!-- bind: examples/java/SqlInjection.java#java-sql-good -->
```java
// GOOD: parameterized query; try-with-resources releases both on every path (Domain 2)
try (PreparedStatement ps = conn.prepareStatement(
         "SELECT * FROM users WHERE name = ?")) {
    ps.setString(1, name);
    try (ResultSet rs = ps.executeQuery()) {
        while (rs.next()) {
            names.add(rs.getString("name"));
        }
    }
}
```

Both run in `examples/java` against a recording `Connection` (no JDBC driver there): with
`x' OR '1'='1`, the BAD block sends `... name = 'x' OR '1'='1'`; the GOOD block sends the fixed
text and the input only as parameter 1, then closes the result set and the statement. That shows
what reaches the driver, not how a real driver binds.

### SSRF in Spring

```java
// BAD: user URL fetched directly
@GetMapping("/fetch")
public String fetch(@RequestParam String url) {
    return restTemplate.getForObject(url, String.class); // SSRF
}

// ALSO BAD: allowlist only. RestTemplate follows redirects by default, so an
// allowlisted host can 302 to http://169.254.169.254/ and the allowlist is never
// re-checked. The hostname is also validated before resolution, leaving a rebinding window.
@GetMapping("/fetch")
public String fetch(@RequestParam String url) {
    URI uri = URI.create(url);
    if (!ALLOWED_HOSTS.contains(uri.getHost())) {
        throw new ResponseStatusException(HttpStatus.FORBIDDEN, "blocked host");
    }
    return restTemplate.getForObject(uri, String.class); // redirects still followed
}

// MINIMUM DEFENSE (PARTIAL — residual DNS-rebinding risk).
// This is the floor, not "safe": getAllByName and the eventual connect are two separate
// resolutions, and JVM DNS caching only narrows the window. The JDK HttpClient offers no
// connect-time hook; see the note after this block for what closes the window.
private static final Set<String> ALLOWED_HOSTS = Set.of("api.example.com");

// Redirects OFF at the factory level — this is the control the allowlist cannot provide.
@Bean
RestTemplate ssrfSafeRestTemplate() {
    HttpClient client = HttpClient.newBuilder()
            .followRedirects(HttpClient.Redirect.NEVER)
            .connectTimeout(Duration.ofSeconds(5))
            .build();
    return new RestTemplate(new JdkClientHttpRequestFactory(client));
}
```

<!-- bind: examples/java/SsrfGuard.java#java-ssrf-guard -->
```java
// isSiteLocalAddress() knows only RFC 1918 for IPv4 and the deprecated fec0::/10 for IPv6,
// so CGNAT 100.64.0.0/10 and ULA fc00::/7 are checked by hand — as is the NAT64 prefix
// 64:ff9b::/96, which can carry 169.254.169.254. getAllByName already turns
// ::ffff:a.b.c.d into an Inet4Address, so mapped loopback is caught as loopback.
static boolean isNonPublic(InetAddress a) {
    if (a.isAnyLocalAddress() || a.isLoopbackAddress() || a.isLinkLocalAddress()
            || a.isSiteLocalAddress() || a.isMulticastAddress()) {
        return true;
    }
    byte[] b = a.getAddress();
    if (b.length == 4) {
        int b0 = b[0] & 0xff;
        int b1 = b[1] & 0xff;
        return b0 == 0 || b0 >= 240 || (b0 == 100 && (b1 & 0xc0) == 64);
    }
    if ((b[0] & 0xfe) == 0xfc) {
        return true;
    }
    boolean nat64 = b[0] == 0x00 && b[1] == 0x64 && (b[2] & 0xff) == 0xff && (b[3] & 0xff) == 0x9b;
    for (int i = 4; nat64 && i < 12; i++) {
        nat64 = b[i] == 0;
    }
    return nat64;
}

private static void assertPublicAddress(String host) throws UnknownHostException {
    for (InetAddress addr : InetAddress.getAllByName(host)) { // check EVERY A/AAAA record
        if (isNonPublic(addr)) {
            throw new ResponseStatusException(HttpStatus.FORBIDDEN, "blocked address");
        }
    }
}
```

<!-- bind: examples/java/SsrfController.java#java-ssrf-handler -->
```java
private final RestTemplate restTemplate; // the ssrfSafeRestTemplate bean, constructor-injected

@GetMapping("/fetch")
public String fetch(@RequestParam String url) throws UnknownHostException {
    URI uri;
    try {
        uri = new URI(url);
    } catch (URISyntaxException e) {
        throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "bad url"); // not a 500
    }
    // getHost() is null when there is no server-based authority (https:foo, https:///x,
    // https://a_b.example.com/x), and Set.of(...).contains(null) throws — a 500. Check first.
    String host = uri.getHost();
    if (host == null || !"https".equals(uri.getScheme()) || !ALLOWED_HOSTS.contains(host)) {
        throw new ResponseStatusException(HttpStatus.FORBIDDEN, "blocked host");
    }
    assertPublicAddress(host);
    return restTemplate.getForObject(uri, String.class);
}
```

The guard is compiled and run against IP literals in `examples/java` (`100.100.100.200`,
`fd00::1` and `64:ff9b::a9fe:a9fe` pass the JDK predicates alone; the guard blocks them). So is
the handler, with stub Spring annotations and a `RestTemplate` that records instead of fetching:
the three host-less URLs above answer 403, not a `NullPointerException`. Its `ALLOWED_HOSTS`
there is a `TreeSet`, because `Set.of` is Java 9+; like `Set.of`, it throws on `contains(null)`.
The Spring wiring is not compiled here: `JdkClientHttpRequestFactory` needs Spring 6.1+ and
`java.net.http.HttpClient` Java 11+.

#### What "closed" actually requires (Java)

The block above is the **minimum bar** — a review must not describe it as SSRF mitigated:

| Level | Approach | Residual risk |
|---|---|---|
| **Minimum (the code above)** | Allowlist + scheme pin + `Redirect.NEVER` + check every `getAllByName` record | **DNS rebinding still open**; JVM DNS caching (`networkaddress.cache.ttl`) only narrows the window |
| **Strong** | Resolve once and connect to the *validated* address. Apache HttpClient's `DnsResolver` is that hook: the client connects to the addresses it returns, so a resolver that returns only addresses passing `isNonPublic` closes the window (documented behaviour; not exercised here). The JDK `HttpClient` has no such hook | Small; depends on every client using the resolver |
| **Strongest** | Route outbound traffic through a **vetted egress proxy**, or a network policy / security group that cannot reach link-local or RFC1918 ranges | Enforcement lives outside the exploitable process |

The JDK `HttpClient` has no equivalent of Go's `Dialer.Control`; with it, prefer the
egress-proxy or network-policy option for high-risk proxies. Disabling redirects is
non-negotiable either way. When only the minimum is present, report it as a finding with
residual risk recorded.

`HttpURLConnection` (and `URL.openStream()`, which uses it) follows redirects by default:
`HttpURLConnection.getFollowRedirects()` and `getInstanceFollowRedirects()` are both `true`
(JDK 8u461). Its redirect logic refuses only a change of protocol — the new host is never
checked (OpenJDK `sun.net.www.protocol.http.HttpURLConnection`, the `Location` handling before
`followRedirect0`). A guard that validates the first URL and then calls `openConnection()` on it
therefore validates nothing the server can redirect away from; set
`setInstanceFollowRedirects(false)` and re-validate any `Location` yourself.

### TLS Configuration

<!-- bind: examples/java/TlsControl.java#java-tls-control -->
```java
// NOT THE CONTROL: the name passed to getInstance does not set a minimum.
// Measured on JDK 8u461: "SSL" enabled exactly the client protocols "TLS" did
// ([TLSv1.3, TLSv1.2]), and "TLSv1.3" enabled TLSv1.2 as well — the name is a maximum.
SSLContext ctx = SSLContext.getInstance("TLSv1.3");
ctx.init(null, null, null); // default key and trust managers; before init,
                            // getDefaultSSLParameters() throws IllegalStateException

// THE CONTROL: the enabled-protocols list (and jdk.tls.disabledAlgorithms in java.security).
// getDefaultSSLParameters() returns a copy: the list takes effect only where it is applied.
SSLParameters params = ctx.getDefaultSSLParameters();
params.setProtocols(new String[] {"TLSv1.3", "TLSv1.2"});
SSLEngine engine = ctx.createSSLEngine();
engine.setSSLParameters(params); // likewise SSLSocket.setSSLParameters(params);
                                 // JDK 11+: HttpClient.newBuilder().sslParameters(params)

// Spring Boot application.yml — enabled-protocols is the minimum; server.ssl.protocol is not
// server:
//   ssl:
//     enabled-protocols: TLSv1.3,TLSv1.2
```

Report a finding when TLSv1 or TLSv1.1 is **enabled**: listed in `enabled-protocols`,
`setEnabledProtocols`, `jdk.tls.client.protocols` or `https.protocols`, or removed from
`jdk.tls.disabledAlgorithms`. A context named `"TLSv1"` is not "vulnerable" under a current
default `java.security` — on JDK 8u461 its client enabled no protocol at all, so the handshake
fails; report it as broken configuration, not as a downgrade.

The block runs in `examples/java`. Under the default `java.security` its list equals the
default, so it is also run in a child JVM whose `jdk.tls.disabledAlgorithms` re-enables TLSv1 and
TLSv1.1: there the default engine offered them and the configured engine did not. Editing
`params` without `setSSLParameters` leaves a new engine unchanged.

### Password Hashing

<!-- bind: examples/java/PasswordHashing.java#java-password-bad -->
```java
// BAD: MD5 for password storage
MessageDigest md = MessageDigest.getInstance("MD5");
byte[] hash = md.digest(password.getBytes());
```

```java
// GOOD: BCrypt
BCryptPasswordEncoder encoder = new BCryptPasswordEncoder(12);
String hash = encoder.encode(password);
if (encoder.matches(providedPassword, storedHash)) {
    // authenticated
}
```

The BAD block runs in `examples/java`: two calls with one password give the same 16 bytes — no
salt. The GOOD block is not run there (no spring-security-crypto on the harness classpath).

## Automation Commands

```bash
# Both `mvn` lines EXECUTE the reviewed project: Maven loads its build extensions and plugins
# (`.mvn/extensions.xml`, `<extensions>` in the pom) before running any goal. Ask the user
# first — authorization-and-policy.md §1 "Executing the code under review".

# Dependency vulnerability check
mvn org.owasp:dependency-check-maven:check

# Secret sweep: the canonical command in authorization-and-policy.md §7 (one copy, tested)

# SpotBugs + find-sec-bugs. There is no `-Dspotbugs.plugins` property: that flag is silently
# ignored and find-sec-bugs never runs (checked against spotbugs-maven-plugin 4.10.5.0's
# plugin.xml — the only bindable property is `spotbugs.pluginList`, which takes jar paths).
# Declare it in the pom instead:
#   <plugin>
#     <groupId>com.github.spotbugs</groupId><artifactId>spotbugs-maven-plugin</artifactId>
#     <configuration><plugins><plugin>
#       <groupId>com.h3xstream.findsecbugs</groupId><artifactId>findsecbugs-plugin</artifactId>
#       <version><!-- current release --></version>
#     </plugin></plugins></configuration>
#   </plugin>
# `check` runs the `spotbugs` analysis goal first and needs compiled classes. The full plugin
# coordinates resolve even when the pom does not declare the plugin (the `spotbugs:` prefix
# does not).
mvn compile com.github.spotbugs:spotbugs-maven-plugin:check
```

## Common False Positives

- `ObjectInputStream` used only for internal RPC with signature verification → suppressed with note.
- `@PreAuthorize` missing on public (unauthenticated) endpoints → N/A.
- `e.printStackTrace()` in test code only → suppressed.
- `MessageDigest("SHA-256")` used for file checksums, not password storage → suppressed.
- `SSLContext` with `TLSv1.2` in legacy client connector with documented upgrade plan → note in risk register.
