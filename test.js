// Run: npm test  (ipinfo lookups are stubbed, no network needed)
process.env.DASHBOARD_PASSWORD = 's3cret';
const { test, before, after } = require('node:test');
const assert = require('node:assert');

require('dns').promises.Resolver.prototype.reverse = async () => ['gw.acme.example'];
const realFetch = global.fetch;
let base, server;
before(async () => {
  const app = require('./server');
  server = app.listen(0);
  base = `http://127.0.0.1:${server.address().port}`;
  global.fetch = (url, opts) => (String(url).startsWith(base) ? realFetch(url, opts) : Promise.resolve({ ok: true, json: async () => ({ org: 'AS1 TestISP', city: 'Lucknow' }), text: async () => '' }));
});
after(() => { server.close(); global.fetch = realFetch; });

const auth = p => ({ Authorization: 'Basic ' + Buffer.from('x:' + p).toString('base64') });
const post = (body, headers = {}) => fetch(base + '/collect', { method: 'POST', headers: { 'Content-Type': 'application/json', ...headers }, body: JSON.stringify(body) });

test('dashboard and api need the password', async () => {
  for (const p of ['/dashboard.html', '/api/visits']) {
    assert.strictEqual((await fetch(base + p)).status, 401);
    assert.strictEqual((await fetch(base + p, { headers: auth('wrong') })).status, 401);
    assert.strictEqual((await fetch(base + p, { headers: auth('s3cret') })).status, 200);
  }
});

test('collect stores a sanitized visit and uses the proxy-added IP', async () => {
  assert.strictEqual((await post({ page: 'http://x/<b>', preciseLat: 'evil', preciseLng: 1.5 }, { 'X-Forwarded-For': '198.51.100.9' })).status, 204);
  const v = (await (await fetch(base + '/api/visits', { headers: auth('s3cret') })).json())[0];
  assert.strictEqual(v.ip, '198.51.100.9');
  assert.strictEqual(v.org, 'AS1 TestISP');
  assert.strictEqual(v.preciseLat, ''); // non-numbers are dropped
  assert.strictEqual(v.preciseLng, 1.5);
  await post({ page: 'p', fix: 'high-accuracy, likely GPS', conn: 4 }, { 'X-Forwarded-For': '198.51.100.9' });
  const w = (await (await fetch(base + '/api/visits', { headers: auth('s3cret') })).json())[0];
  assert.strictEqual(w.fix, 'high-accuracy, likely GPS');
  assert.strictEqual(w.conn, ''); // non-strings are dropped
});

test('client IP skips private proxy hops (Render sends a 10.x address last)', async () => {
  const ipOf = async headers => {
    await post({ page: 'p' }, headers);
    return (await (await fetch(base + '/api/visits', { headers: auth('s3cret') })).json())[0].ip;
  };
  assert.strictEqual(await ipOf({ 'X-Forwarded-For': '198.51.100.7, 10.29.200.54' }), '198.51.100.7');
  assert.strictEqual(await ipOf({ 'X-Forwarded-For': '203.0.113.200, 198.51.100.8, 10.1.2.3' }), '198.51.100.8'); // client-added left entry ignored
  assert.strictEqual(await ipOf({ 'True-Client-IP': '198.51.100.77', 'X-Forwarded-For': '172.71.1.1, 10.0.0.9' }), '198.51.100.77');
});

test('recognises return visitors and only names real organisations', async () => {
  const visit = async (body, org = 'AS64500 Acme Corp') => {
    const stub = global.fetch;
    global.fetch = (url, opts) => (String(url).startsWith(base) ? realFetch(url, opts) : Promise.resolve({ ok: true, json: async () => ({ org }), text: async () => '' }));
    await post(body, { 'X-Forwarded-For': '198.51.100.20' });
    global.fetch = stub;
    return (await (await fetch(base + '/api/visits', { headers: auth('s3cret') })).json())[0];
  };
  let v = await visit({ deviceId: 'd1', sessionId: 's1', fingerprint: 'f1' });
  assert.deepStrictEqual([v.company, v.network, v.matchedBy, v.sessions, v.rdns], ['Acme Corp', 'organisation', '', 1, 'gw.acme.example']);
  v = await visit({ deviceId: 'd1', sessionId: 's2', fingerprint: 'f1' }, 'AS55836 Reliance Jio Infocomm Limited');
  assert.deepStrictEqual([v.company, v.network, v.matchedBy, v.sessions], ['', 'consumer ISP', 'device ID', 2]);
  v = await visit({ deviceId: 'd2', sessionId: 's3', fingerprint: 'f1' }, 'AS15169 Google LLC'); // storage cleared
  assert.deepStrictEqual([v.network, v.matchedBy, v.sessions], ['cloud / VPN', 'fingerprint', 3]);
});

test('flags a Tor exit node ahead of ASN guessing, and falls back to HackerTarget when ipinfo is down', async () => {
  require('./server')._resetTorCacheForTests();
  const stub = global.fetch;
  global.fetch = (url, opts) => {
    if (String(url).startsWith(base)) return realFetch(url, opts);
    if (String(url).includes('torbulkexitlist')) return Promise.resolve({ ok: true, text: async () => '198.51.100.30\nother\n' });
    if (String(url).includes('ipinfo')) return Promise.resolve({ ok: false, json: async () => ({}), text: async () => '' });
    if (String(url).includes('hackertarget')) return Promise.resolve({ ok: true, text: async () => '"198.51.100.30","64500","198.51.100.0/24","FALLBACK-NET"' });
    return Promise.resolve({ ok: true, json: async () => ({}), text: async () => '' });
  };
  await post({ page: 'p' }, { 'X-Forwarded-For': '198.51.100.30' });
  const v = (await (await fetch(base + '/api/visits', { headers: auth('s3cret') })).json())[0];
  global.fetch = stub;
  assert.strictEqual(v.network, 'Tor exit node');
  assert.strictEqual(v.org, 'FALLBACK-NET'); // ipinfo failed, HackerTarget supplied the org anyway
});

test('snippet sends IDs only after consent', async () => {
  const code = require('fs').readFileSync(__dirname + '/public/snippet.js', 'utf8');
  const run = async saved => {
    const sent = [], scripts = [], store = { 'vid-consent-v2': saved };
    const ctx = {
      document: { currentScript: { src: 'https://h/snippet.js' }, referrer: '', head: { appendChild: s => scripts.push(s) }, createElement: () => ({ setAttribute() {} }), addEventListener() {} },
      location: { href: 'http://x' }, navigator: {}, fetch: async (u, o) => sent.push(JSON.parse(o.body)),
      localStorage: { getItem: k => store[k] ?? null, setItem: (k, val) => { store[k] = val; } }
    };
    ctx.window = ctx;
    require('vm').runInNewContext(code, ctx);
    await new Promise(r => setTimeout(r, 20));
    return { sent, scripts, store };
  };
  const yes = await run('yes');
  assert.ok(yes.sent[0].deviceId && yes.sent[0].sessionId);
  assert.strictEqual(yes.scripts.length, 1);
  for (const saved of ['no', null]) {
    const r = await run(saved);
    assert.deepStrictEqual([r.sent.length, r.scripts.length, r.store['vid-ids']], [0, 0, undefined]);
  }
});

test('reverse-geocodes the precise GPS fix to a place name, only when one was sent', async () => {
  const stub = global.fetch;
  global.fetch = (url, opts) => (String(url).startsWith(base) ? realFetch(url, opts) :
    String(url).includes('nominatim.openstreetmap.org') ? Promise.resolve({ ok: true, json: async () => ({ display_name: 'Sector 135, Noida, India' }) }) :
    Promise.resolve({ ok: true, json: async () => ({}), text: async () => '' }));
  await post({ page: 'p', preciseLat: 28.4961, preciseLng: 77.4003 }, { 'X-Forwarded-For': '198.51.100.70' });
  let v = (await (await fetch(base + '/api/visits', { headers: auth('s3cret') })).json())[0];
  assert.strictEqual(v.preciseName, 'Sector 135, Noida, India');

  await post({ page: 'p' }, { 'X-Forwarded-For': '198.51.100.71' }); // no precise fix: no geocode attempted, no crash
  global.fetch = stub;
  v = (await (await fetch(base + '/api/visits', { headers: auth('s3cret') })).json())[0];
  assert.strictEqual(v.preciseName, '');
});

test('reverse-geocodes the IP-based location too, shown in /api/whoami and every visit', async () => {
  const stub = global.fetch;
  global.fetch = (url, opts) => {
    if (String(url).startsWith(base)) return realFetch(url, opts);
    if (String(url).includes('nominatim.openstreetmap.org')) return Promise.resolve({ ok: true, json: async () => ({ display_name: 'Sector 135, Noida, India' }) });
    if (String(url).includes('ipinfo')) return Promise.resolve({ ok: true, json: async () => ({ org: 'AS24560 Bharti Airtel', loc: '28.6850,77.3526' }) });
    return Promise.resolve({ ok: true, json: async () => ({}), text: async () => '' });
  };
  await post({ page: 'p' }, { 'X-Forwarded-For': '198.51.100.80' });
  const v = (await (await fetch(base + '/api/visits', { headers: auth('s3cret') })).json())[0];
  const who = await (await fetch(base + '/api/whoami', { headers: { 'X-Forwarded-For': '198.51.100.80' } })).json();
  global.fetch = stub;
  assert.strictEqual(v.ipLocationName, 'Sector 135, Noida, India');
  assert.strictEqual(who.ipLocationName, 'Sector 135, Noida, India');
});

test('a third party that never responds does not hang the request past the fetch timeout', async () => {
  const stub = global.fetch;
  global.fetch = (url, opts) => (String(url).startsWith(base) ? realFetch(url, opts) :
    new Promise((_, reject) => opts?.signal?.addEventListener('abort', () => reject(new Error('aborted')))));
  const start = Date.now();
  const r = await post({ page: 'p' }, { 'X-Forwarded-For': '198.51.100.60' });
  global.fetch = stub;
  assert.strictEqual(r.status, 204); // still responds, doesn't hang forever
  assert.ok(Date.now() - start < 10000); // bounded by fetchTimed's timeout, not by the stalled "server"
});

test('a second geolocation source flags disagreement, and uncertainty never drops below the floor', async () => {
  const stub = global.fetch;
  global.fetch = (url, opts) => {
    if (String(url).startsWith(base)) return realFetch(url, opts);
    if (String(url).includes('ip-api.com')) return Promise.resolve({ ok: true, json: async () => ({ status: 'success', lat: 28.5759, lon: 77.3345, city: 'Noida' }) });
    if (String(url).includes('ipinfo')) return Promise.resolve({ ok: true, json: async () => ({ org: 'AS24560 Bharti Airtel', city: 'Ghaziabad', loc: '28.6850,77.3526' }) });
    return Promise.resolve({ ok: true, json: async () => ({}), text: async () => '' });
  };
  await post({ page: 'p' }, { 'X-Forwarded-For': '122.161.52.245' });
  let v = (await (await fetch(base + '/api/visits', { headers: auth('s3cret') })).json())[0];
  global.fetch = stub;
  assert.ok(v.locDisagreementKm > 10 && v.locDisagreementKm < 15); // ~12.3km, matches the real-world example in ACCURACY.md
  assert.ok(v.locUncertaintyKm >= 50); // floor holds even though the two sources are close to each other

  global.fetch = (url, opts) => (String(url).startsWith(base) ? realFetch(url, opts) : Promise.resolve({ ok: false }));
  await post({ page: 'p' }, { 'X-Forwarded-For': '203.0.113.90' });
  v = (await (await fetch(base + '/api/visits', { headers: auth('s3cret') })).json())[0];
  assert.strictEqual(v.locUncertaintyKm, 50); // no second opinion available: still the floor, not a crash or 0
});

test('Shodan InternetDB enriches a visit, and a 404 (never scanned) is handled, not crashed', async () => {
  const stub = global.fetch;
  global.fetch = (url, opts) => {
    if (String(url).startsWith(base)) return realFetch(url, opts);
    if (String(url).includes('internetdb.shodan.io')) return Promise.resolve({ ok: true, json: async () => ({ hostnames: ['gw.acme.example'], ports: [22, 443] }) });
    return Promise.resolve({ ok: true, json: async () => ({ org: 'AS64500 Acme Corp' }), text: async () => '' });
  };
  await post({ page: 'p', deviceId: 'idb1' }, { 'X-Forwarded-For': '198.51.100.40' });
  let v = (await (await fetch(base + '/api/visits', { headers: auth('s3cret') })).json())[0];
  assert.deepStrictEqual([v.shodanHostnames, v.shodanPorts], ['gw.acme.example', '22, 443']);

  global.fetch = (url, opts) => (String(url).startsWith(base) ? realFetch(url, opts) :
    String(url).includes('internetdb.shodan.io') ? Promise.resolve({ ok: false, status: 404 }) : Promise.resolve({ ok: true, json: async () => ({}), text: async () => '' }));
  await post({ page: 'p', deviceId: 'idb2' }, { 'X-Forwarded-For': '198.51.100.41' });
  v = (await (await fetch(base + '/api/visits', { headers: auth('s3cret') })).json())[0];
  assert.deepStrictEqual([v.shodanHostnames, v.shodanPorts], ['', '']);
  global.fetch = stub;
});

test('whoami is public (no password) and never exceeds the company-level ceiling', async () => {
  const r = await fetch(base + '/api/whoami', { headers: { 'X-Forwarded-For': '198.51.100.20' } });
  assert.strictEqual(r.status, 200);
  const v = await r.json();
  assert.strictEqual(v.ip, '198.51.100.20');
  assert.ok('company' in v && 'network' in v && !('name' in v) && !('person' in v));
});

test('collect is rate limited', async () => {
  let last;
  for (let i = 0; i < 35; i++) last = (await post({ page: 'p' }, { 'X-Forwarded-For': '203.0.113.50' })).status;
  assert.strictEqual(last, 429);
});
