'use strict';
// Plain Node test runner — no dependencies, exits non-zero on failure.
// Run: node security_examples.test.js

const childProcess = require('node:child_process');
const crypto = require('node:crypto');
const dnsPromises = require('node:dns').promises;
const http = require('node:http');
const https = require('node:https');
const net = require('node:net');
const { duplexPair } = require('node:stream');
const tls = require('node:tls');
const { Worker } = require('node:worker_threads');
const ex = require('./security_examples');

// A check awaiting something only an unref'd timer can settle (AbortSignal.timeout is one)
// lets the process exit with code 0 mid-run. Exit 0 is reserved for a run that reached the end.
let finished = false;
process.on('exit', (code) => {
  if (code === 0 && !finished) {
    console.error('FAIL the run ended before every check executed');
    process.exitCode = 1;
  }
});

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

// A self-signed certificate for localhost, or null when openssl is missing (the caller
// reports a SKIP — a check that could not run must not read as a pass).
function selfSignedCert() {
  const fs = require('node:fs');
  const os = require('node:os');
  const path = require('node:path');
  const dir = fs.mkdtempSync(path.join(process.env.TMPDIR || os.tmpdir(), 'cert-'));
  try {
    childProcess.execFileSync('openssl', ['req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '1',
      '-subj', '/CN=localhost', '-addext', 'subjectAltName=DNS:localhost',
      '-keyout', path.join(dir, 'k.pem'), '-out', path.join(dir, 'c.pem')], { stdio: 'ignore' });
  } catch (e) {
    return { skip: `openssl unavailable (${e.code || e.message})` };
  }
  return { key: fs.readFileSync(path.join(dir, 'k.pem')), cert: fs.readFileSync(path.join(dir, 'c.pem')) };
}

// The deny tests above prove PinnedAgent refuses; this proves it still WORKS — certificate
// validation and SNI survive handing a pre-connected socket to tls.connect. Needs openssl
// and a local listen; either missing is reported, not hidden.
async function pinnedAgentServesLegitimateTraffic() {
  const { key, cert, skip } = selfSignedCert();
  if (skip) {
    console.log(`  SKIP PinnedAgent success path: ${skip}`);
    return;
  }
  const server = https.createServer({ key, cert }, (req, res) => res.end('pinned-ok'));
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

// A TLS handshake over an in-memory stream pair — no socket, no listen. The client end goes
// through the agent's own createConnection with the agent's options, as https.request would.
function handshakeThrough(agent, key, cert, extra = {}) {
  const [clientEnd, serverEnd] = duplexPair();
  const server = new tls.TLSSocket(serverEnd, { isServer: true, key, cert });
  server.on('error', () => {});
  return new Promise((resolve) => {
    const client = agent.createConnection({ ...agent.options, ...extra, socket: clientEnd, servername: 'localhost' });
    client.once('secureConnect', () => {
      resolve(client.authorized ? 'authorized' : `accepted unverified (${client.authorizationError})`);
      client.destroy();
      server.destroy();
    });
    client.once('error', (e) => {
      resolve(e.code || e.message);
      server.destroy();
    });
  });
}

// The handler under test is mounted on this instead of Express. Express 4 calls a handler and
// drops what it returns; Express 5 (router 2) attaches `.then(noop, next)` to it. Both shapes
// are reproduced below rather than installing either.
function mount(mountFn) {
  const app = { routes: [], get(path, handler) { this.routes.push(handler); } };
  mountFn(app);
  return app.routes[0];
}

// Calls the handler, waits for it to settle and to respond, and reports both. `outcome` is
// 'resolved' or the rejection: a rejection is what Express 4 turns into a process exit.
async function invoke(handler, query) {
  let sent;
  const responded = new Promise((resolve) => { sent = resolve; });
  const res = {
    statusCode: 200,
    sends: 0,
    status(code) { this.statusCode = code; return this; },
    send(body) { this.body = body; this.sends++; sent(); return this; },
  };
  const outcome = await Promise.resolve(handler({ query }, res)).then(() => 'resolved', (e) => e);
  if (outcome === 'resolved') {
    let timer;
    await Promise.race([responded, new Promise((r) => { timer = setTimeout(r, 15_000); })]);
    clearTimeout(timer);
  }
  return { res, outcome };
}

// The network, under Node's real fetch: undici's `dispatcher` option routes the request here,
// so redirect handling, aborts and body errors all run through fetch's own code with no
// socket. `seen` records every request fetch actually made.
function fakeUpstream(replies) {
  const seen = [];
  const dispatcher = {
    dispatch(opts, handler) {
      const url = `${opts.origin}${opts.path}`;
      seen.push(url);
      const reply = replies[url] || { status: 404, body: 'no such fake route' };
      setImmediate(() => {
        let giveUp;
        handler.onConnect(() => clearTimeout(giveUp)); // fetch calls this when it aborts
        if (reply.hang) {
          giveUp = setTimeout(() => handler.onError(new Error('fake upstream gave up')), 5000);
          return;
        }
        const headers = [];
        for (const [k, v] of Object.entries(reply.headers || {})) headers.push(Buffer.from(k), Buffer.from(v));
        handler.onHeaders(reply.status, headers, () => {}, '');
        setImmediate(() => {
          if (reply.body) handler.onData(Buffer.from(reply.body));
          setImmediate(() => (reply.cutOff
            ? handler.onError(Object.assign(new Error('other side closed'), { code: 'UND_ERR_SOCKET' }))
            : handler.onComplete([])));
        });
      });
      return true;
    },
  };
  return { dispatcher, seen };
}

// Installs the fake network (and optionally a dns.lookup stub and a shortened AbortSignal
// timeout) for the duration of fn, then restores the real ones.
async function withNetwork({ replies = {}, lookup, timeoutMs } = {}, fn) {
  const upstream = fakeUpstream(replies);
  const realFetch = globalThis.fetch;
  const realLookup = dnsPromises.lookup;
  const realTimeout = AbortSignal.timeout;
  const requestedTimeouts = [];
  globalThis.fetch = (input, init = {}) => realFetch(input, { ...init, dispatcher: upstream.dispatcher });
  if (lookup) dnsPromises.lookup = lookup;
  if (timeoutMs !== undefined) {
    AbortSignal.timeout = (ms) => {
      requestedTimeouts.push(ms);
      return realTimeout.call(AbortSignal, timeoutMs);
    };
  }
  try {
    return await fn({ seen: upstream.seen, requestedTimeouts, realFetch });
  } finally {
    globalThis.fetch = realFetch;
    dnsPromises.lookup = realLookup;
    AbortSignal.timeout = realTimeout;
  }
}

const METADATA = 'http://169.254.169.254/latest/meta-data/';
const publicLookup = async () => [{ address: '93.184.216.34', family: 4 }];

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
    let bound;
    try {
      ex.rawTimingSafeEqual('short', 's3cr3t-token');
    } catch (e) {
      bound = e;
    }
    check('the ALSO BAD block throws on an attacker-chosen length (RangeError, documented message)',
      bound instanceof RangeError && bound.message === 'Input buffers must have the same byte length');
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
        // Runs the documented call site with this token, then uses the returned helper.
        got = ex.tokenComparison(provided, stored).safeTokenEqual(provided, stored);
      } catch (e) {
        got = `threw ${e.constructor.name}`;
      }
      check(`safeTokenEqual(${label}) === ${want}`, got === want);
    }
    const { safeTokenEqual, safeFixedWidthEqual } = ex.tokenComparison(null, stored);
    check('safeTokenEqual(null) === false (no throw)', safeTokenEqual(null, stored) === false);
    check('safeFixedWidthEqual(shorter) === false (no throw)', safeFixedWidthEqual('s3', stored) === false);
    check('safeFixedWidthEqual(exact) === true', safeFixedWidthEqual(stored, stored) === true);
  }

  console.log('TLS agents: the BAD agent accepts an attacker certificate, the GOOD one refuses it');
  {
    const { key, cert, skip } = selfSignedCert();
    if (skip) {
      console.log(`  SKIP TLS agent handshakes: ${skip}`);
    } else {
      const bad = await handshakeThrough(ex.tlsAgentBad(), key, cert);
      check(`rejectUnauthorized: false completes a handshake with an untrusted cert (${bad})`,
        bad.startsWith('accepted unverified'));
      const good = ex.tlsAgentGood();
      check('GOOD agent pins minVersion TLSv1.2', good.options.minVersion === 'TLSv1.2');
      const refused = await handshakeThrough(good, key, cert);
      check(`GOOD agent refuses the same untrusted cert (${refused})`, refused === 'DEPTH_ZERO_SELF_SIGNED_CERT');
      // Anti-vacuity: the refusal is about trust, not a broken harness.
      const trusted = await handshakeThrough(good, key, cert, { ca: cert });
      check(`GOOD agent accepts the cert once it is trusted (${trusted})`, trusted === 'authorized');
    }
  }

  console.log('command injection');
  {
    const { res } = await invoke(mount(ex.mountCommandInjectionBad), { host: ';echo INJECTED' });
    check(`BAD exec runs the injected command (stdout ${JSON.stringify(res.body)})`,
      typeof res.body === 'string' && res.body.includes('INJECTED'));

    // execFile is destructured when the handler is mounted, so a recorder installed for the
    // mount call is what the handler later calls.
    const calls = [];
    const realExecFile = childProcess.execFile;
    childProcess.execFile = (file, args, cb) => {
      calls.push([file, args]);
      setImmediate(() => cb(null, 'PING OK'));
    };
    let good;
    try {
      good = mount(ex.mountCommandInjectionGood);
    } finally {
      childProcess.execFile = realExecFile;
    }
    for (const host of [';echo INJECTED', '127.0.0.1;id', '$(id)', '`id`', 'a b', '-h', '--help', '']) {
      const r = await invoke(good, { host });
      check(`GOOD rejects ${JSON.stringify(host)} with 400`, r.res.statusCode === 400);
    }
    for (const [label, query] of [['a missing host', {}], ['an array host (?host[]=x)', { host: ['example.com'] }]]) {
      const r = await invoke(good, query);
      check(`GOOD rejects ${label} with 400`, r.res.statusCode === 400);
    }
    check('…and never reached execFile for any of them', calls.length === 0);
    const ok = await invoke(good, { host: 'example.com' });
    check('GOOD passes a valid host as one argv element, no shell',
      ok.res.body === 'PING OK' && JSON.stringify(calls) === JSON.stringify([['ping', ['-c', '4', 'example.com']]]));
  }

  console.log('SSRF: BAD and ALSO BAD handlers');
  {
    await withNetwork({ replies: { [METADATA]: { status: 200, body: 'iam-role-secret' } } }, async ({ seen }) => {
      const { res } = await invoke(mount(ex.mountSsrfBad), { url: METADATA });
      check('BAD fetches whatever URL it is given (cloud metadata returned)',
        res.body === 'iam-role-secret' && seen.includes(METADATA));
    });

    const allowlistOnly = mount(ex.mountSsrfAllowlistOnly);
    await withNetwork({
      replies: {
        'https://api.example.com/x': { status: 302, headers: { location: METADATA } },
        [METADATA]: { status: 200, body: 'iam-role-secret' },
      },
    }, async ({ seen }) => {
      const { res } = await invoke(allowlistOnly, { url: 'https://api.example.com/x' });
      check('ALSO BAD: an allowlisted host 302s to metadata and fetch follows it',
        res.body === 'iam-role-secret' && JSON.stringify(seen) === JSON.stringify(['https://api.example.com/x', METADATA]));
    });

    const { outcome } = await invoke(allowlistOnly, { url: 'not a url' });
    check('ALSO BAD: a malformed url REJECTS the handler promise (Express 5 → next(err) → 500)',
      outcome instanceof TypeError && outcome.code === 'ERR_INVALID_URL');

    // Express 4.22.3 Layer#handle_request: `try { fn(req, res, next) } catch (err) { next(err) }`.
    // The returned promise is dropped; replay that in a child so its exit can be observed.
    const child = childProcess.spawnSync(process.execPath, ['-e', `
      const ex = require(${JSON.stringify(require.resolve('./security_examples'))});
      const app = { get(path, handler) { this.handler = handler; } };
      ex.mountSsrfAllowlistOnly(app);
      const res = { status() { return this; }, send() { return this; } };
      const next = (err) => console.log('next(err) reached');
      try { app.handler({ query: { url: 'not a url' } }, res, next); } catch (err) { next(err); }
      setTimeout(() => console.log('process survived'), 200);
    `], { encoding: 'utf8', timeout: 30_000 });
    check(`ALSO BAD under Express 4 dispatch: one request exits the process (exit ${child.status})`,
      child.status === 1 && /ERR_INVALID_URL/.test(child.stderr) && !/survived|next\(err\)/.test(child.stdout));
  }

  console.log('SSRF: MINIMUM DEFENSE answers every failure instead of rejecting');
  {
    const minimum = mount(ex.mountSsrfMinimum);
    const API = 'https://api.example.com/data';
    const expectAnswer = (label, r, status, body) => check(
      `${label} → ${status}${body ? ` ${JSON.stringify(body)}` : ''} (got ${r.res.statusCode} ${JSON.stringify(r.res.body)}, ${r.outcome})`,
      r.outcome === 'resolved' && r.res.sends === 1 && r.res.statusCode === status && (!body || r.res.body === body));

    await withNetwork({ lookup: publicLookup }, async ({ seen }) => {
      expectAnswer('malformed url', await invoke(minimum, { url: 'not a url' }), 400);
      expectAnswer('missing url', await invoke(minimum, {}), 400);
      expectAnswer('http: scheme', await invoke(minimum, { url: 'http://api.example.com/' }), 403);
      expectAnswer('host off the allowlist', await invoke(minimum, { url: 'https://evil.example/' }), 403);
      check('…none of them reached the network', seen.length === 0);
    });

    for (const [label, answer] of [
      ['allowlisted name resolving to metadata', [{ address: '169.254.169.254', family: 4 }]],
      ['one public and one private record', [{ address: '93.184.216.34', family: 4 }, { address: '10.0.0.5', family: 4 }]],
    ]) {
      await withNetwork({ lookup: async () => answer }, async ({ seen }) => {
        expectAnswer(label, await invoke(minimum, { url: API }), 403, 'blocked address');
        check(`…${label}: fetch never called`, seen.length === 0);
      });
    }

    const enotfound = async (host) => {
      throw Object.assign(new Error(`getaddrinfo ENOTFOUND ${host}`), { code: 'ENOTFOUND' });
    };
    await withNetwork({ lookup: enotfound }, async () => {
      check('(stub check) the stubbed dns.lookup rejects',
        (await errorCode(dnsPromises.lookup('api.example.com', { all: true }))) === 'ENOTFOUND');
      expectAnswer('lookup fails', await invoke(minimum, { url: API }), 502);
    });

    await withNetwork({ lookup: publicLookup, replies: { [API]: { status: 302, headers: { location: METADATA } } } },
      async ({ seen }) => {
        expectAnswer('upstream redirects to metadata', await invoke(minimum, { url: API }), 502, 'redirect refused');
        check('…the redirect was not followed (Node fetch returns the 302 itself under redirect: manual)',
          JSON.stringify(seen) === JSON.stringify([API]));
      });

    await withNetwork({ lookup: publicLookup, timeoutMs: 20, replies: { [API]: { hang: true } } },
      async ({ requestedTimeouts, realFetch }) => {
        check('(stub check) a hung upstream rejects fetch once the shortened timeout fires',
          (await realFetch(API, { dispatcher: fakeUpstream({ [API]: { hang: true } }).dispatcher,
            signal: AbortSignal.timeout(1) }).then(() => 'resolved', (e) => e.name)) === 'TimeoutError');
        requestedTimeouts.length = 0;
        expectAnswer('upstream hangs until the timeout fires', await invoke(minimum, { url: API }), 502);
        check(`…the handler asked for a 10 s timeout (${requestedTimeouts})`,
          JSON.stringify(requestedTimeouts) === '[10000]');
      });

    await withNetwork({ lookup: publicLookup, replies: { [API]: { status: 200, body: 'part', cutOff: true } } },
      async () => {
        const resp = await fetch(API);
        check('(stub check) a body cut off mid-read rejects resp.text()',
          (await resp.text().then(() => 'resolved', (e) => e.message)) === 'terminated');
        expectAnswer('body cut off mid-read', await invoke(minimum, { url: API }), 502);
      });

    await withNetwork({ lookup: publicLookup, replies: { [API]: { status: 200, body: 'hello' } } }, async () => {
      expectAnswer('healthy upstream', await invoke(minimum, { url: API }), 200, 'hello');
    });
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
  finished = true;
  if (failures > 0) {
    console.error(`\n${failures} check(s) failed`);
    process.exit(1);
  }
  console.log('\nall node security example checks passed');
}, (err) => {
  console.error(err);
  process.exit(1);
});
