'use strict';
// GOOD (and pinned BAD) Node patterns from references/lang-nodejs.md, as real runnable code.
// Regions between `bind-begin: NAME` and `bind-end: NAME` are quoted verbatim in the reference
// under a `<!-- bind: examples/node/security_examples.js#NAME -->` marker; the Python suite
// fails if the two differ. Built-in modules only, so this runs with no npm install.

const crypto = require('node:crypto');
const https = require('node:https');
const net = require('node:net');
const tls = require('node:tls');

// --- TLS agents ---------------------------------------------------------------
// Each agent is built inside a function so the two `const agent` lines can coexist; the test
// drives a handshake through each agent's own createConnection.

function tlsAgentBad() {
  // bind-begin: tls-agent-bad
  // BAD: disabled certificate verification
  const https = require('https');
  const agent = new https.Agent({ rejectUnauthorized: false }); // MitM
  // bind-end: tls-agent-bad
  return agent;
}

function tlsAgentGood() {
  // bind-begin: tls-agent-good
  // GOOD: default verification with minimum TLS version
  const agent = new https.Agent({
    minVersion: 'TLSv1.2',
    // rejectUnauthorized defaults to true
  });
  // bind-end: tls-agent-good
  return agent;
}

// --- Constant-time token comparison -----------------------------------------
// The reference quotes these blocks with a call site that names `providedToken` and
// `storedToken`, so each is bound inside a function taking those two values.

function rawTimingSafeEqual(providedToken, storedToken) {
  // bind-begin: timing-safe-equal-also-bad
  // ALSO BAD: timingSafeEqual THROWS RangeError when byte lengths differ
  // ("Input buffers must have the same byte length"). providedToken is attacker-controlled,
  // so any wrong-length token becomes an unhandled exception -> 500 / crash, not a rejection.
  if (crypto.timingSafeEqual(Buffer.from(providedToken), Buffer.from(storedToken))) { /* ... */ }
  // bind-end: timing-safe-equal-also-bad
}

// Runs the call site with the given tokens and hands back the two helpers.
function tokenComparison(providedToken, storedToken) {
  // bind-begin: token-compare-good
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
  // bind-end: token-compare-good
  return { safeTokenEqual, safeFixedWidthEqual };
}

// --- Command injection --------------------------------------------------------
// Express-shaped handlers are mounted on whatever `app` the caller passes, so the test drives
// them with a stub router and stub req/res — no listening socket, no Express install.

function mountCommandInjectionBad(app) {
  // bind-begin: command-injection-bad
  // BAD: exec with string interpolation
  const { exec } = require('child_process');
  app.get('/ping', (req, res) => {
    exec(`ping -c 4 ${req.query.host}`, (err, stdout) => {
      // host=; rm -rf / → command injection
      res.send(stdout);
    });
  });
  // bind-end: command-injection-bad
}

function mountCommandInjectionGood(app) {
  // bind-begin: command-injection-good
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
  // bind-end: command-injection-good
}

// bind-begin: ssrf-deny-list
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
// bind-end: ssrf-deny-list

// --- SSRF handlers ------------------------------------------------------------
// The allowlist the ALSO BAD block assumes; the MINIMUM DEFENSE block declares its own copy.
const ALLOWED_HOSTS = new Set(['api.example.com', 'cdn.example.com']);

function mountSsrfBad(app) {
  // bind-begin: ssrf-bad
  // BAD: user URL fetched without validation
  app.get('/proxy', async (req, res) => {
    const resp = await fetch(req.query.url); // SSRF
    res.send(await resp.text());
  });
  // bind-end: ssrf-bad
}

function mountSsrfAllowlistOnly(app) {
  // bind-begin: ssrf-allowlist-only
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
  // bind-end: ssrf-allowlist-only
}

function mountSsrfMinimum(app) {
  // bind-begin: ssrf-minimum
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
  // bind-end: ssrf-minimum
}

// bind-begin: ssrf-strong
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
// bind-end: ssrf-strong

// bind-begin: prototype-pollution-bad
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
// bind-end: prototype-pollution-bad

// bind-begin: prototype-pollution-good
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
// bind-end: prototype-pollution-good

module.exports = {
  tlsAgentBad,
  tlsAgentGood,
  rawTimingSafeEqual,
  tokenComparison,
  mountCommandInjectionBad,
  mountCommandInjectionGood,
  mountSsrfBad,
  mountSsrfAllowlistOnly,
  mountSsrfMinimum,
  isPublicAddress,
  DENY,
  PinnedAgent,
  fetchPinned,
  assertBlockListEnforced,
  deepMerge,
  applySettings,
  safeMerge,
};
