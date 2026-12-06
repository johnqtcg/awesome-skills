# Security Review — Node.js / TypeScript Extension

Node.js/TypeScript idioms for the **same ten Gate D domains** — the numbering and names are
stack-independent and defined once in `authorization-and-policy.md` §2. This file supplies the
Node-specific evidence for each; it does not replace or renumber them. All other gates (A-C,
E-F), scenario checklists, severity model, and output contract are unchanged.

## Contents
[Domain Checklist](#domain-checklist) · [Command Injection](#command-injection) ·
[Prototype Pollution](#prototype-pollution) · [SSRF](#ssrf) · [TLS & Crypto](#tls--crypto) ·
[Input Validation](#input-validation)

---

## Domain Checklist

All ten are evaluated for every Node review. Where the row says *no Node-specific idiom*, judge
the domain against its canonical question in `authorization-and-policy.md` §2 — do not skip it.

| # | Domain | Node.js check | Tool |
|---|--------|---------------|------|
| 1 | Randomness Safety | `crypto.randomBytes`/`randomUUID` for tokens, session IDs, resets. **`Math.random()` is never acceptable** for security values | manual review, `rg 'Math\.random'` — eslint-plugin-security 4.2.1 has no `Math.random` rule (`detect-pseudoRandomBytes` covers only `crypto.pseudoRandomBytes`) |
| 2 | Injection & Data-Access Safety | `child_process.exec` with string interpolation → `execFile` with args array; template-literal SQL → parameterized (`pg` `$1`, Prisma, Knex). Release: always `client.release()`/`finally` on pool clients | `eslint-plugin-security`, `semgrep` |
| 3 | Sensitive Data Handling | No PII/tokens in `console.log`/pino/winston output; no full objects logged with `JSON.stringify(req)`; response shaping so internal fields are not serialised | manual review |
| 4 | Secret / Config Management | No committed `.env`; `dotenv` dev-only; production uses a secret manager | `rg` pattern sweep |
| 5 | Transport Security | `https.Agent` with `minVersion: 'TLSv1.2'`; **`rejectUnauthorized: false` is forbidden** outside tests; `NODE_TLS_REJECT_UNAUTHORIZED=0` never set in prod | manual review |
| 6 | Crypto Primitive Correctness | `bcrypt`/`argon2` for passwords, not `createHash('md5'\|'sha1')`; constant-time compare that **cannot throw** on length mismatch (see §TLS & Crypto) | manual review |
| 7 | Concurrency & Shared-State Safety | Single-threaded event loop does **not** remove the risk: `await` between a check and its use is a TOCTOU window; module-level mutable caches are shared across requests; cluster workers share nothing in-process (an in-memory lock or rate limit does not hold across them), and `worker_threads` share memory only through a `SharedArrayBuffer`, which needs `Atomics` | manual review |
| 8 | Language-Specific Injection Sinks | Prototype pollution — a hand-rolled recursive merge, or `lodash.merge` < 4.17.11, on untrusted JSON pollutes `Object.prototype`; `Object.assign(target, JSON.parse(body))` swaps only `target`'s own prototype (§Prototype Pollution); ReDoS (unbounded regex on user input → `re2` or cap length first); SSRF via `fetch`/`axios` (see §SSRF); `vm`/`eval` on user input | manual review, `semgrep`. eslint-plugin-security 4.2.1's recommended config flags ReDoS (`detect-unsafe-regex` on literal patterns, `detect-non-literal-regexp`) and `eval(variable)` (`detect-eval-with-expression` — not `vm.*` or `new Function`); for prototype pollution it has only the noisy `detect-object-injection` |
| 9 | Static Scanner Posture | `eslint-plugin-security` and/or `semgrep` run and triaged; every `// eslint-disable-next-line security/*` carries a rationale | `eslint`, `semgrep` |
| 10 | Dependency Vulnerability Posture | `npm audit --omit=dev` (`--production` still works but npm warns and points here); `package-lock.json` committed and current. Prefer reachability evidence over raw advisory counts | `npm audit`, `snyk` |

> Auth middleware order (`helmet` → `cors` → `rateLimit` → `auth` → routes, and never calling
> `next()` after `res.send()`) and input validation (`zod`/`joi`/`express-validator`;
> `express.json()` is already bounded at 100 kb — flag a raised `limit`) belong to
> **Scenario Checklists 1 and 2**, not Gate D.

## Secure Pattern Examples

### Command Injection

<!-- bind: examples/node/security_examples.js#command-injection-bad -->
```javascript
// BAD: exec with string interpolation
const { exec } = require('child_process');
app.get('/ping', (req, res) => {
  exec(`ping -c 4 ${req.query.host}`, (err, stdout) => {
    // host=; rm -rf / → command injection
    res.send(stdout);
  });
});
```

<!-- bind: examples/node/security_examples.js#command-injection-good -->
```javascript
// GOOD: execFile with separate args
const { execFile } = require('child_process');
app.get('/ping', (req, res) => {
  const host = req.query.host;
  // First character alphanumeric: a leading '-' would be read as a ping option
  // (argument injection, CWE-88) even though no shell is involved.
  // typeof first: RegExp#test coerces, so a missing host tests as "undefined" and
  // ?host[]=x as "x" — both would otherwise pass.
  if (typeof host !== 'string' || !/^[a-zA-Z0-9][a-zA-Z0-9.-]*$/.test(host)) {
    return res.status(400).send('invalid host');
  }
  execFile('ping', ['-c', '4', host], (err, stdout) => {
    res.send(stdout);
  });
});
```

### Prototype Pollution

`lodash.merge(config, req.body)` is version-gated, not universally broken. Measured with the
payloads below: `{"__proto__": …}` polluted `Object.prototype` up to 4.17.4 and not from 4.17.5;
`{"constructor": {"prototype": …}}` polluted up to 4.17.10 and not from 4.17.11. Report it only
below 4.17.11 — check the lockfile. The class that does not age out is the hand-rolled merge:

<!-- bind: examples/node/security_examples.js#prototype-pollution-bad -->
```javascript
// BAD: a hand-rolled recursive merge of untrusted JSON. JSON.parse creates an OWN
// "__proto__" key; `target[key]` then reads Object.prototype, and the recursion writes
// into it — every object in the process gains `isAdmin`.
function deepMerge(target, source) {
  for (const key of Object.keys(source)) {
    if (source[key] && typeof source[key] === 'object') {
      if (!target[key]) target[key] = {};
      deepMerge(target[key], source[key]);
    } else {
      target[key] = source[key];
    }
  }
  return target;
}
```

<!-- bind: examples/node/security_examples.js#prototype-pollution-good -->
```javascript
// GOOD: copy only the fields you expect. When arbitrary keys are genuinely needed, merge into
// null-prototype objects and skip the three keys that reach a prototype.
function applySettings(config, body) {
  const { theme, language } = body;
  if (typeof theme === 'string') config.theme = theme;
  if (typeof language === 'string') config.language = language;
  return config;
}

const FORBIDDEN_KEYS = new Set(['__proto__', 'constructor', 'prototype']);

function safeMerge(target, source) {
  for (const key of Object.keys(source)) {
    if (FORBIDDEN_KEYS.has(key)) continue;
    const value = source[key];
    if (value && typeof value === 'object' && !Array.isArray(value)) {
      if (!Object.hasOwn(target, key) || typeof target[key] !== 'object' || target[key] === null) {
        target[key] = Object.create(null);
      }
      safeMerge(target[key], value);
    } else {
      target[key] = value;
    }
  }
  return target;
}
```

`Object.assign(target, JSON.parse(body))` is a different, narrower bug: the parsed own
`__proto__` key goes through `target`'s `__proto__` setter, so `target` (only) inherits the
attacker's fields — `target.isAdmin === true` while `({}).isAdmin` stays `undefined`. Report it
as attacker-controlled properties on that object, not as global pollution.

### SSRF

<!-- bind: examples/node/security_examples.js#ssrf-bad -->
```javascript
// BAD: user URL fetched without validation
app.get('/proxy', async (req, res) => {
  const resp = await fetch(req.query.url); // SSRF
  res.send(await resp.text());
});
```

<!-- bind: examples/node/security_examples.js#ssrf-allowlist-only -->
```javascript
// ALSO BAD: allowlist only. fetch() follows redirects by default, so an allowlisted
// host can 302 to http://169.254.169.254/ and the allowlist is never re-consulted.
// new URL() also throws on malformed input. In an async handler that is a rejected
// promise: Express 5 passes it to next(err) → 500; Express 4 drops it → unhandled
// rejection → the process exits (Node 22 default: --unhandled-rejections=throw).
app.get('/proxy', async (req, res) => {
  const parsed = new URL(req.query.url);          // throws on bad input
  if (!ALLOWED_HOSTS.has(parsed.hostname)) {
    return res.status(403).send('blocked');
  }
  const resp = await fetch(parsed.toString());    // redirects still followed
  res.send(await resp.text());
});
```

Measured on Node 22.19 with `url=not a url`: Express 4.22.3 ignores the handler's rejected
promise and the process exits with code 1 — one request takes the server down (with a
process-level `unhandledRejection` listener it survives, but that request never gets a
response); Express 5.3.0 forwards it to `next(err)` and answers 500. Any `await` that can
reject in an Express 4 async handler is the same remote DoS.

Both defenses below share one deny list:

<!-- bind: examples/node/security_examples.js#ssrf-deny-list -->
```javascript
// One deny list for every check below. net.BlockList matches IPv4-mapped IPv6 against the
// IPv4 rules in both spellings — ::ffff:127.0.0.1 and ::ffff:7f00:1, the form new URL()
// produces — which a hand-rolled prefix check gets wrong.
const DENY = new net.BlockList();
for (const [addr, bits] of [
  ['0.0.0.0', 8], ['10.0.0.0', 8], ['100.64.0.0', 10], ['127.0.0.0', 8],
  ['169.254.0.0', 16], ['172.16.0.0', 12], ['192.0.0.0', 24], ['192.168.0.0', 16],
  ['198.18.0.0', 15], ['224.0.0.0', 4], ['240.0.0.0', 4],
]) DENY.addSubnet(addr, bits, 'ipv4');
for (const [addr, bits] of [
  ['::', 128], ['::1', 128], ['64:ff9b::', 96], ['fc00::', 7], ['fe80::', 10],
  ['fec0::', 10], ['ff00::', 8],
]) DENY.addSubnet(addr, bits, 'ipv6');

function isPublicAddress(ip) {
  const family = net.isIP(ip);
  return family !== 0 && !DENY.check(ip, family === 6 ? 'ipv6' : 'ipv4');
}
```

<!-- bind: examples/node/security_examples.js#ssrf-minimum -->
```javascript
// MINIMUM DEFENSE (PARTIAL — residual DNS-rebinding risk). This is the floor, not "safe":
// dns.lookup and fetch's own resolution are two separate lookups, so an attacker who controls
// DNS can change the answer in between. See the STRONG block below for the closed version.
const dns = require('node:dns').promises;
const ALLOWED_HOSTS = new Set(['api.example.com', 'cdn.example.com']);

app.get('/proxy', async (req, res) => {
  let parsed;
  try {
    parsed = new URL(req.query.url);            // never let this throw uncaught
  } catch {
    return res.status(400).send('bad url');
  }
  if (parsed.protocol !== 'https:' || !ALLOWED_HOSTS.has(parsed.hostname)) {
    return res.status(403).send('blocked');
  }
  // Every await below can reject: a failed lookup, the timeout firing, a body cut off
  // mid-read. Uncaught, that is the Express 4 process exit above — so fail closed.
  try {
    // Check EVERY A/AAAA record, not just the first.
    const addrs = await dns.lookup(parsed.hostname, { all: true });
    if (!addrs.every((a) => isPublicAddress(a.address))) {
      return res.status(403).send('blocked address');
    }
    const resp = await fetch(parsed.toString(), {
      redirect: 'manual',                        // the control an allowlist cannot give
      signal: AbortSignal.timeout(10_000),
    });
    if (resp.status >= 300 && resp.status < 400) {
      return res.status(502).send('redirect refused');
    }
    res.send(await resp.text());
  } catch {
    res.status(502).send('upstream unavailable'); // log the cause server-side only
  }
});
```

Measured on Node 22.19 (`examples/node`: real `fetch` over a stub dispatcher, stubbed
`dns.lookup`): under `redirect: 'manual'` Node's fetch hands back the 302 itself (status 302,
`Location` intact) without following it, so the status check fires; a failed lookup, a fired
timeout and a body cut off mid-read each answer 502 instead of rejecting.

<!-- bind: examples/node/security_examples.js#ssrf-strong -->
```javascript
// STRONG: enforce the deny list at CONNECT time. net.connect checks `blockList` against the
// address it actually connects to, after DNS, so a rebinding answer is refused. tls.connect
// and https.request IGNORE that option (measured on Node 22.19 and 26.8: the connection is
// attempted), and global fetch ignores { agent } — so connect the TCP socket yourself and
// hand it to TLS. Hand it over only AFTER the TCP connect: returning tls.connect() on a
// still-connecting socket synchronously crashed Node 22.19 and 26.8 with SIGSEGV on the
// first successful request.
class PinnedAgent extends https.Agent {
  constructor(blockList, options) {
    super(options);
    this.blockList = blockList;
  }

  createConnection(options, callback) {
    const socket = net.connect({ host: options.host, port: options.port, blockList: this.blockList });
    socket.once('error', callback);
    socket.once('connect', () => {
      socket.removeListener('error', callback);
      callback(null, tls.connect({ ...options, socket }));
    });
  }
}

const pinnedAgent = new PinnedAgent(DENY);

function fetchPinned(url, timeoutMs = 10_000) {
  return new Promise((resolve, reject) => {
    const req = https.request(url, { agent: pinnedAgent, timeout: timeoutMs }, (res) => {
      if (res.statusCode >= 300 && res.statusCode < 400) {
        res.resume();
        return reject(new Error('redirect refused'));
      }
      resolve(res);
    });
    req.on('timeout', () => req.destroy(new Error('timeout')));
    req.on('error', reject);
    req.end();
  });
}

// An older Node ignores the unknown `blockList` option and connects anyway. Run this at
// startup and refuse to serve if it rejects: a denied address must fail with ERR_IP_BLOCKED
// before any packet is sent.
function assertBlockListEnforced() {
  return new Promise((resolve, reject) => {
    const sock = net.connect({ host: '127.0.0.1', port: 9, blockList: DENY });
    sock.once('connect', () => {
      sock.destroy();
      reject(new Error('blockList ignored: connected to a denied address'));
    });
    sock.once('error', (err) => (err.code === 'ERR_IP_BLOCKED'
      ? resolve()
      : reject(new Error(`blockList not enforced (${err.code})`))));
  });
}
```

Measured on Node 22.19 and 26.8 (`examples/node`): `net.connect` and `http.request` enforce
`blockList` (`ERR_IP_BLOCKED`); `tls.connect` and `https.request` ignore it and connect;
`fetch` ignores `{ agent }`; undici 6.29.2's `Agent({ connect: { blockList } })` enforced it for
`http:` and ignored it for `https:`. `PinnedAgent` refuses denied IP literals, mapped loopback
and hostnames that resolve to a denied address, and still completes a certificate-verified
request. Older Node releases ignore the unknown `blockList` option entirely — that is what
`assertBlockListEnforced` catches at startup.

#### What "closed" actually requires (Node)

The block above is the **minimum bar** — a review must not describe it as SSRF mitigated:

| Level | Approach | Residual risk |
|---|---|---|
| **Minimum (the code above)** | Allowlist + scheme pin + `redirect: 'manual'` + check every `dns.lookup` record | **DNS rebinding still open** — two separate resolutions |
| **Strong (the `PinnedAgent` block)** | Deny list enforced by `net.connect`'s `blockList` on the address actually connected, the TLS socket built on top of it, redirects refused, startup check that the option is honoured. Not an `http.Agent` `lookup` hook: `fetch` ignores agents, and `lookup` is skipped for IP-literal URLs | Small; every outbound call must go through the agent |
| **Strongest** | Take the decision out of the process: route outbound traffic through a **vetted egress proxy**, or a network policy / security group that cannot reach link-local or RFC1918 ranges | Enforcement lives outside the exploitable process |

For services handling untrusted URLs at scale, prefer the egress-proxy or network-policy option.
When only the minimum is present, report it as a finding with the residual risk recorded — not
as "SSRF mitigated".

### TLS & Crypto

<!-- bind: examples/node/security_examples.js#tls-agent-bad -->
```javascript
// BAD: disabled certificate verification
const https = require('https');
const agent = new https.Agent({ rejectUnauthorized: false }); // MitM
```

<!-- bind: examples/node/security_examples.js#tls-agent-good -->
```javascript
// GOOD: default verification with minimum TLS version
const agent = new https.Agent({
  minVersion: 'TLSv1.2',
  // rejectUnauthorized defaults to true
});
```

```javascript
// BAD: timing-unsafe comparison
if (providedToken === storedToken) { /* ... */ }
```

<!-- bind: examples/node/security_examples.js#timing-safe-equal-also-bad -->
```javascript
// ALSO BAD: timingSafeEqual THROWS RangeError when byte lengths differ
// ("Input buffers must have the same byte length"). providedToken is attacker-controlled,
// so any wrong-length token becomes an unhandled exception -> 500 / crash, not a rejection.
if (crypto.timingSafeEqual(Buffer.from(providedToken), Buffer.from(storedToken))) { /* ... */ }
```

<!-- bind: examples/node/security_examples.js#token-compare-good -->
```javascript
// GOOD: compare fixed-length digests, so length is always equal and never leaks
const crypto = require('crypto');

function safeTokenEqual(provided, stored) {
  if (typeof provided !== 'string') return false;
  // Hashing normalises length: unequal inputs can never throw, and the length of the
  // supplied token is not revealed by an early return.
  const a = crypto.createHash('sha256').update(provided, 'utf8').digest();
  const b = crypto.createHash('sha256').update(stored, 'utf8').digest();
  return crypto.timingSafeEqual(a, b);
}

if (safeTokenEqual(providedToken, storedToken)) {
  // safe
}

// Acceptable alternative when both sides are guaranteed fixed-width (e.g. hex digests):
// check length FIRST and return false — never let timingSafeEqual throw.
function safeFixedWidthEqual(provided, stored) {
  const a = Buffer.from(provided, 'utf8');
  const b = Buffer.from(stored, 'utf8');
  if (a.length !== b.length) return false; // leaks only length, not content
  return crypto.timingSafeEqual(a, b);
}
```

```javascript
// BAD: MD5 for password
const hash = crypto.createHash('md5').update(password).digest('hex');

// GOOD: bcrypt
const bcrypt = require('bcrypt');
const hash = await bcrypt.hash(password, 12);
const valid = await bcrypt.compare(providedPassword, storedHash);
```

### Input Validation

```javascript
// NOT A FINDING: express.json() is already bounded — body-parser's default limit is 100 kb.
app.use(express.json());

// FINDING: a raised limit on a route that does not need it widens the memory-exhaustion
// surface; ask why, and whether the route is authenticated and rate-limited.
app.use(express.json({ limit: '50mb' }));
```

## Automation Commands

```bash
# Dependency audit. `--production` is a deprecated alias: npm 10 answers it with
# `npm warn config production Use --omit=dev instead.`
npm audit --omit=dev

# Secret sweep: the canonical command in authorization-and-policy.md §7 (one copy, tested)

# Optional: semgrep for Node.js patterns
semgrep --config=p/nodejs .
```

## Common False Positives

- `child_process.execFile` with hardcoded binary and no user input in args → suppressed.
- `eval()` in build scripts (webpack config, babel transform) not reachable at runtime → suppressed with note.
- `Object.assign` on server-controlled objects only → suppressed.
- `rejectUnauthorized: false` in test suite connecting to self-signed test server → suppressed with note.
- `crypto.createHash('sha256')` used for content fingerprinting, not password storage → suppressed.
