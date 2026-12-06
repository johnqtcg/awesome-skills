'use strict';
// GOOD (and pinned BAD) Node patterns from references/lang-nodejs.md, as real runnable code.
// Regions between `bind-begin: NAME` and `bind-end: NAME` are quoted verbatim in the reference
// under a `<!-- bind: examples/node/security_examples.js#NAME -->` marker; the Python suite
// fails if the two differ. Built-in modules only, so this runs with no npm install.

const crypto = require('node:crypto');
const https = require('node:https');
const net = require('node:net');
const tls = require('node:tls');

// --- Constant-time token comparison -----------------------------------------
// crypto.timingSafeEqual THROWS RangeError when byte lengths differ. Since the supplied
// token is attacker-controlled, calling it on raw buffers turns any wrong-length token
// into an unhandled exception (500 / crash), not a rejection.

// Hashing normalises length, so unequal inputs can never throw and the supplied token's
// length is not revealed by an early return.
function safeTokenEqual(provided, stored) {
  if (typeof provided !== 'string') return false;
  const a = crypto.createHash('sha256').update(provided, 'utf8').digest();
  const b = crypto.createHash('sha256').update(stored, 'utf8').digest();
  return crypto.timingSafeEqual(a, b);
}

// Acceptable when both sides are guaranteed fixed-width: check length FIRST, never throw.
function safeFixedWidthEqual(provided, stored) {
  const a = Buffer.from(provided, 'utf8');
  const b = Buffer.from(stored, 'utf8');
  if (a.length !== b.length) return false; // leaks length only, not content
  return crypto.timingSafeEqual(a, b);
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
  safeTokenEqual,
  safeFixedWidthEqual,
  isPublicAddress,
  DENY,
  PinnedAgent,
  fetchPinned,
  assertBlockListEnforced,
  deepMerge,
  applySettings,
  safeMerge,
};
