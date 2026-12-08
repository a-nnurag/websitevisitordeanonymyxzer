const express = require('express');
const path = require('path');

const app = express();
const PORT = process.env.PORT || 3000;
const IPINFO_TOKEN = process.env.IPINFO_TOKEN || '';

app.use(express.json());
app.use(express.static(path.join(__dirname, 'public')));
app.get('/', (req, res) => res.redirect('/test-site.html'));

// shortcut: in-memory only, lost on restart — swap for a real DB (Postgres/SQLite) before deploying for real
const visits = [];

function getClientIp(req) {
  const fwd = req.headers['x-forwarded-for'];
  const ip = (fwd ? fwd.split(',')[0].trim() : req.socket.remoteAddress) || '';
  return ip.replace('::ffff:', '');
}

async function lookupIp(ip) {
  const isPrivate = /^(127\.|10\.|192\.168\.|::1|172\.(1[6-9]|2\d|3[0-1])\.)/.test(ip);
  // shortcut: loopback/LAN IPs have no public org, so the local demo substitutes a known public IP
  // (Google DNS) just so you can see real org/geo data flow end-to-end. Remove this once deployed publicly.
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

app.post('/collect', async (req, res) => {
  res.setHeader('Access-Control-Allow-Origin', '*');
  const ip = getClientIp(req);
  const { page, referrer, preciseLat, preciseLng, preciseAccuracy } = req.body || {};
  const geo = await lookupIp(ip);
  visits.unshift({
    time: new Date().toISOString(), ip, page, referrer, ...geo,
    preciseLat: preciseLat ?? '', preciseLng: preciseLng ?? '', preciseAccuracy: preciseAccuracy ?? ''
  });
  res.sendStatus(204);
});

app.options('/collect', (req, res) => {
  res.setHeader('Access-Control-Allow-Origin', '*');
  res.setHeader('Access-Control-Allow-Methods', 'POST');
  res.setHeader('Access-Control-Allow-Headers', 'Content-Type');
  res.sendStatus(204);
});

app.get('/api/visits', (req, res) => res.json(visits));

app.listen(PORT, () => console.log(`Server running at http://localhost:${PORT}`));
