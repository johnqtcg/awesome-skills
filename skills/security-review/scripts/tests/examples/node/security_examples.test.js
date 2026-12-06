'use strict';
// Plain Node test runner — no dependencies, exits non-zero on failure.
// Run: node security_examples.test.js

const crypto = require('node:crypto');
const http = require('node:http');
const https = require('node:https');
const net = require('node:net');
const { Worker } = require('node:worker_threads');
const ex = require('./security_examples');

let failures = 0;
function check(label, cond) {
  if (cond) {
    console.log(`  ok   ${label}`);
  } else {
    console.error(`  FAIL ${label}`);
    failures++;
  }
}

// The classifier the reference used to ship, kept here only to pin why it was replaced.
function legacyIsPublicAddress(ip) {
  const v = net.isIP(ip) === 6 && ip.startsWith('::ffff:') ? ip.slice(7) : ip;
  if (net.isIP(v) === 4) {
    const [a, b] = v.split('.').map(Number);
    if (a === 10 || a === 127 || a === 0 || (a === 172 && b >= 16 && b <= 31) ||
        (a === 192 && b === 168) || (a === 169 && b === 254) || (a === 100 && b >= 64 && b <= 127)) {
      return false;
    }
    return true;
  }
  const lower = v.toLowerCase();
  return !(lower === '::1' || lower.startsWith('fc') || lower.startsWith('fd') || lower.startsWith('fe80'));
}

// The deny tests above prove PinnedAgent refuses; this proves it still WORKS — certificate
// validation and SNI survive handing a pre-connected socket to tls.connect. Needs openssl
// and a local listen; either missing is reported, not hidden.
async function pinnedAgentServesLegitimateTraffic() {
  const { execFileSync } = require('node:child_process');
  const fs = require('node:fs');
  const os = require('node:os');
  const path = require('node:path');
  const dir = fs.mkdtempSync(path.join(process.env.TMPDIR || os.tmpdir(), 'pinned-'));
  try {
    execFileSync('openssl', ['req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '1',
      '-subj', '/CN=localhost', '-addext', 'subjectAltName=DNS:localhost',
      '-keyout', path.join(dir, 'k.pem'), '-out', path.join(dir, 'c.pem')], { stdio: 'ignore' });
  } catch (e) {
    console.log(`  SKIP PinnedAgent success path: openssl unavailable (${e.code || e.message})`);
    return;
  }
  const cert = fs.readFileSync(path.join(dir, 'c.pem'));
  const server = https.createServer({ key: fs.readFileSync(path.join(dir, 'k.pem')), cert },
    (req, res) => res.end('pinned-ok'));
  const listening = await new Promise((resolve) => {
    server.once('error', (e) => resolve(e));
    server.listen(0, '127.0.0.1', () => resolve(null));
  });
  if (listening) {
    console.log(`  SKIP PinnedAgent success path: cannot listen locally (${listening.code})`);
    return;
  }
  const agent = new ex.PinnedAgent(new net.BlockList(), { ca: cert });
  const body = await new Promise((resolve, reject) => {
    https.get(`https://localhost:${server.address().port}/`, { agent }, (res) => {
      let data = '';
      res.on('data', (c) => { data += c; });
      res.on('end', () => resolve(data));
    }).on('error', reject);
  }).catch((e) => `error ${e.code || e.message}`);
  check(`PinnedAgent completes a verified TLS request (got ${JSON.stringify(body)})`, body === 'pinned-ok');
  agent.destroy();
  server.close();
}

function errorCode(promise) {
  return promise.then(() => 'resolved', (e) => (e && (e.code || (e.cause && e.cause.code))) || String(e));
}

async function main() {
  console.log('timingSafeEqual: raw-buffer misuse actually throws (the bug being prevented)');
  {
    let threw = false;
    try {
      crypto.timingSafeEqual(Buffer.from('abc'), Buffer.from('abcd'));
    } catch (e) {
      threw = e instanceof RangeError;
    }
    check('raw timingSafeEqual throws RangeError on length mismatch', threw);
  }

  console.log('safeTokenEqual: correct results, never throws');
  {
    const stored = 's3cr3t-token';
    const cases = [
      ['exact match', stored, true],
      ['same length, wrong', 's3cr3t-tokeX', false],
      ['shorter', 's3', false],
      ['longer', stored + 'AAAAAAAA', false],
      ['empty', '', false],
    ];
    for (const [label, provided, want] of cases) {
      let got;
      try {
        got = ex.safeTokenEqual(provided, stored);
      } catch (e) {
        got = `threw ${e.constructor.name}`;
      }
      check(`safeTokenEqual(${label}) === ${want}`, got === want);
    }
    check('safeTokenEqual(null) === false (no throw)', ex.safeTokenEqual(null, stored) === false);
    check('safeFixedWidthEqual(shorter) === false (no throw)', ex.safeFixedWidthEqual('s3', stored) === false);
    check('safeFixedWidthEqual(exact) === true', ex.safeFixedWidthEqual(stored, stored) === true);
  }

  console.log('isPublicAddress (net.BlockList): blocks every internal range, allows the neighbours');
  {
    const mustBlock = [
      '127.0.0.1', '10.0.0.1', '172.16.0.1', '172.31.255.255', '192.168.1.1', '169.254.169.254',
      '0.0.0.0', '100.64.0.1', '100.100.100.200', '198.18.0.1', '224.0.0.1', '255.255.255.255',
      '::', '::1', 'fd00::1', 'fe80::1', 'febf::1', 'fec0::1', 'ff02::1', '64:ff9b::a9fe:a9fe',
      '::ffff:127.0.0.1', '::ffff:7f00:1', '::ffff:169.254.169.254',
    ];
    const mustAllow = [
      '8.8.8.8', '1.1.1.1', '93.184.216.34', '172.32.0.1', '172.15.0.1', '100.63.255.255',
      '100.128.0.1', '2606:4700::1111', '64:ff9b:1::1',
    ];
    for (const ip of mustBlock) check(`blocks ${ip}`, ex.isPublicAddress(ip) === false);
    for (const ip of mustAllow) check(`allows ${ip}`, ex.isPublicAddress(ip) === true);
    check('rejects a non-IP (fails closed)', ex.isPublicAddress('example.com') === false);
  }

  console.log('why the hand-rolled classifier was replaced');
  {
    check('new URL() spells mapped loopback as ::ffff:7f00:1',
      new URL('http://[::ffff:127.0.0.1]/').hostname === '[::ffff:7f00:1]');
    for (const ip of ['::ffff:7f00:1', '::', 'febf::1', '64:ff9b::a9fe:a9fe']) {
      check(`legacy classifier wrongly called ${ip} public`, legacyIsPublicAddress(ip) === true);
    }
  }

  console.log('connect-time enforcement');
  {
    let enforced = true;
    try {
      await ex.assertBlockListEnforced();
    } catch (e) {
      enforced = false;
      check(`startup guard refuses an unenforced blockList (${process.version}): ${e.message}`,
        /blockList (ignored|not enforced)/.test(e.message));
    }
    if (enforced) {
      check(`assertBlockListEnforced resolves on ${process.version}`, true);
      check('fetchPinned refuses a denied address at connect time',
        (await errorCode(ex.fetchPinned('https://127.0.0.1:8443/'))) === 'ERR_IP_BLOCKED');
      check('fetchPinned refuses mapped loopback too',
        (await errorCode(ex.fetchPinned('https://[::ffff:127.0.0.1]:8443/'))) === 'ERR_IP_BLOCKED');
      check('fetchPinned refuses a hostname that resolves to a denied address',
        (await errorCode(ex.fetchPinned('https://localhost:8443/'))) === 'ERR_IP_BLOCKED');
      // Pins the reason PinnedAgent exists: passed straight to https.request, the option is
      // ignored and the connection is attempted (EPERM under a sandbox, ECONNREFUSED in CI).
      const raw = await errorCode(new Promise((resolve, reject) => {
        const r = https.request('https://127.0.0.1:8443/', { blockList: ex.DENY, agent: false }, resolve);
        r.on('error', reject);
        r.end();
      }));
      check(`https.request ignores a raw blockList option (got ${raw})`, raw !== 'ERR_IP_BLOCKED');
    }
    await pinnedAgentServesLegitimateTraffic();
  }

  console.log('global fetch ignores { agent } (why the "Strong" fix cannot be an http.Agent)');
  {
    let fetchLookups = 0;
    const agent = new http.Agent({ lookup: (h, o, cb) => { fetchLookups++; cb(new Error('pinned-lookup')); } });
    try {
      await fetch('http://pinning-probe.invalid/', { agent, signal: AbortSignal.timeout(5000) });
    } catch (_) { /* expected: the request fails either way */ }
    check('fetch never called the agent lookup', fetchLookups === 0);
    let getLookups = 0;
    const agent2 = new http.Agent({ lookup: (h, o, cb) => { getLookups++; cb(new Error('pinned-lookup')); } });
    await new Promise((resolve) => {
      http.get('http://pinning-probe.invalid/', { agent: agent2 }, resolve).on('error', resolve);
    });
    check('http.get did call it', getLookups === 1);
  }

  console.log('prototype pollution');
  {
    const payload = '{"__proto__": {"isAdmin": true}}';
    ex.deepMerge({}, JSON.parse(payload));
    check('BAD deepMerge pollutes Object.prototype', ({}).isAdmin === true);
    delete Object.prototype.isAdmin;

    for (const body of [payload, '{"constructor": {"prototype": {"isAdmin": true}}}']) {
      const merged = ex.safeMerge(Object.create(null), JSON.parse(body));
      check(`safeMerge leaves Object.prototype clean for ${body.slice(0, 18)}…`,
        ({}).isAdmin === undefined && merged.isAdmin === undefined);
    }
    const plain = ex.safeMerge({}, JSON.parse(payload));
    check('safeMerge into a plain {} does not swap its prototype either', plain.isAdmin === undefined);
    const nested = ex.safeMerge(Object.create(null), JSON.parse('{"a": {"b": 1}, "c": [1, 2]}'));
    check('safeMerge still merges ordinary keys', nested.a.b === 1 && nested.c.length === 2);

    const cfg = ex.applySettings({}, JSON.parse('{"theme": "dark", "__proto__": {"isAdmin": true}, "language": 7}'));
    check('applySettings copies only expected, well-typed fields',
      cfg.theme === 'dark' && cfg.language === undefined && cfg.isAdmin === undefined);

    const target = {};
    Object.assign(target, JSON.parse(payload));
    check('Object.assign swaps the TARGET\'s prototype (target.isAdmin === true)', target.isAdmin === true);
    check('…but does not pollute Object.prototype', ({}).isAdmin === undefined);
  }

  console.log('worker_threads can share memory');
  {
    const sab = new SharedArrayBuffer(4);
    const view = new Int32Array(sab);
    await new Promise((resolve, reject) => {
      const w = new Worker('const { workerData } = require("node:worker_threads"); ' +
        'Atomics.store(new Int32Array(workerData), 0, 42);', { eval: true, workerData: sab });
      w.on('exit', resolve);
      w.on('error', reject);
    });
    check('a SharedArrayBuffer write in a worker is visible to the main thread', Atomics.load(view, 0) === 42);
  }
}

main().then(() => {
  if (failures > 0) {
    console.error(`\n${failures} check(s) failed`);
    process.exit(1);
  }
  console.log('\nall node security example checks passed');
}, (err) => {
  console.error(err);
  process.exit(1);
});
