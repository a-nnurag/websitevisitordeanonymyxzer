const express = require('express');
const crypto = require('crypto');
const path = require('path');

const app = express();
const PORT = process.env.PORT || 3000;
const IPINFO_TOKEN = process.env.IPINFO_TOKEN || '';
const DASHBOARD_PASSWORD = process.env.DASHBOARD_PASSWORD || '';
const MAX_VISITS = 1000;

app.set('trust proxy', 1); // Render adds one proxy hop; req.ip is then the real visitor, not a spoofable header entry
app.use(express.json({ limit: '10kb' }));

// Visitor data is personal: the dashboard and API need DASHBOARD_PASSWORD (any username). No password set = closed.
const sha = s => crypto.createHash('sha256').update(String(s)).digest();
function requireAuth(req, res, next) {
  if (!DASHBOARD_PASSWORD) return res.status(503).send('Set DASHBOARD_PASSWORD to enable the dashboard');
  const given = Buffer.from((req.headers.authorization || '').replace(/^Basic /, ''), 'base64').toString().split(':').slice(1).join(':');
  if (crypto.timingSafeEqual(sha(given), sha(DASHBOARD_PASSWORD))) return next();
  res.set('WWW-Authenticate', 'Basic realm="dashboard"').status(401).send('Password required');
}
app.use(['/dashboard.html', '/api/visits'], requireAuth); // before static, so the file is protected too

app.use(express.static(path.join(__dirname, 'public')));
app.get('/', (req, res) => res.redirect('/test-site.html'));

// shortcut: in-memory only, lost on restart and capped at MAX_VISITS. Use Postgres/SQLite for real persistence.
const visits = [];

// shortcut: per-process fixed-window limiter (30 posts/min per IP), fine for one instance, use a shared store to scale out
const hits = new Map();
setInterval(() => hits.clear(), 60000).unref();
const limited = ip => { const n = (hits.get(ip) || 0) + 1; hits.set(ip, n); return n > 30; };

const str = (v, max = 500) => (typeof v === 'string' ? v.slice(0, max) : '');
const num = v => (typeof v === 'number' && Number.isFinite(v) ? v : '');

async function lookupIp(ip) {
  const isPrivate = /^(127\.|10\.|192\.168\.|::1|172\.(1[6-9]|2\d|3[0-1])\.)/.test(ip);
  // shortcut: loopback/LAN IPs have no public org, so local runs substitute a known public IP (Google DNS) to show data end-to-end
  const lookupTarget = isPrivate ? '8.8.8.8' : ip;
  const url = `https://ipinfo.io/${lookupTarget}/json${IPINFO_TOKEN ? `?token=${IPINFO_TOKEN}` : ''}`;

  try {
    const res = await fetch(url);
    if (!res.ok) return { org: 'lookup failed', city: '', region: '', country: '', loc: '', timezone: '', postal: '' };
    const data = await res.json();
    return {
      org: data.org || 'unknown',
      city: data.city || '',
      region: data.region || '',
      country: data.country || '',
      loc: data.loc || '',
      timezone: data.timezone || '',
      postal: data.postal || ''
    };
  } catch {
    return { org: 'lookup error', city: '', region: '', country: '', loc: '', timezone: '', postal: '' };
  }
}

// CORS * is intentional: the snippet runs on other people's websites and posts here.
app.post('/collect', async (req, res) => {
  res.setHeader('Access-Control-Allow-Origin', '*');
  const ip = (req.ip || '').replace('::ffff:', '');
  if (limited(ip)) return res.sendStatus(429);
  const { page, referrer, preciseLat, preciseLng, preciseAccuracy } = req.body || {};
  const geo = await lookupIp(ip);
  visits.unshift({
    time: new Date().toISOString(), ip, page: str(page), referrer: str(referrer), ...geo,
    preciseLat: num(preciseLat), preciseLng: num(preciseLng), preciseAccuracy: num(preciseAccuracy)
  });
  visits.length = Math.min(visits.length, MAX_VISITS);
  res.sendStatus(204);
});

app.options('/collect', (req, res) => {
  res.setHeader('Access-Control-Allow-Origin', '*');
  res.setHeader('Access-Control-Allow-Methods', 'POST');
  res.setHeader('Access-Control-Allow-Headers', 'Content-Type');
  res.sendStatus(204);
});

app.get('/api/visits', (req, res) => res.json(visits));

if (require.main === module) app.listen(PORT, () => console.log(`Server running at http://localhost:${PORT}`));
module.exports = app;
