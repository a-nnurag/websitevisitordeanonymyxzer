// Run: npm test  (ipinfo lookups are stubbed, no network needed)
process.env.DASHBOARD_PASSWORD = 's3cret';
const { test, before, after } = require('node:test');
const assert = require('node:assert');

const realFetch = global.fetch;
let base, server;
before(async () => {
  const app = require('./server');
  server = app.listen(0);
  base = `http://127.0.0.1:${server.address().port}`;
  global.fetch = (url, opts) => (String(url).startsWith(base) ? realFetch(url, opts) : Promise.resolve({ ok: true, json: async () => ({ org: 'AS1 TestISP', city: 'Lucknow' }) }));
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

test('collect is rate limited', async () => {
  let last;
  for (let i = 0; i < 35; i++) last = (await post({ page: 'p' }, { 'X-Forwarded-For': '203.0.113.50' })).status;
  assert.strictEqual(last, 429);
});
