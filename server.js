const express = require('express');
const crypto = require('crypto');
const net = require('net');
const dns = require('dns').promises;
const path = require('path');

const app = express();
const PORT = process.env.PORT || 3000;
const IPINFO_TOKEN = process.env.IPINFO_TOKEN || '';
const DASHBOARD_PASSWORD = process.env.DASHBOARD_PASSWORD || '';
const MAX_VISITS = 1000;

app.use(express.json({ limit: '10kb' }));

const isPrivate = ip => /^(127\.|10\.|192\.168\.|169\.254\.|172\.(1[6-9]|2\d|3[01])\.|::1$|f[cd])/i.test(ip);

// Render puts several hops in front (its edge plus internal 10.x proxies), so a fixed "trust N hops" lands on a private
// address. Prefer the edge's client-IP headers, then the rightmost public X-Forwarded-For entry (client-added entries are
// on the left). shortcut: trusts those headers; fine on Render where the edge sets them, not for a server exposed directly.
function clientIp(req) {
  const h = req.headers;
  const cands = [h['cf-connecting-ip'], h['true-client-ip'], ...String(h['x-forwarded-for'] || '').split(',').reverse(), req.socket.remoteAddress]
    .map(s => String(s || '').trim().replace('::ffff:', ''))
    .filter(Boolean);
  return cands.find(ip => net.isIP(ip) && !isPrivate(ip)) || cands.find(ip => net.isIP(ip)) || '';
}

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

// Every outbound OSINT lookup goes through this: a bare fetch() with no timeout can hang a whole /collect or /api/whoami
// request if the third party stalls, which Render's own gateway eventually turns into a 502 for the visitor. 4s leaves
// room for 3-4 lookups to run in parallel well inside a typical proxy timeout.
const fetchTimed = (url, opts = {}, ms = 4000) => fetch(url, { ...opts, signal: AbortSignal.timeout(ms) });

// OSM Nominatim (free, no key): turns a lat/lng into a readable place name. Only called for the opt-in precise GPS
// fix (rare compared to page views), and with the descriptive User-Agent Nominatim's usage policy requires.
async function reverseGeocode(lat, lng) {
  try {
    const r = await fetchTimed(`https://nominatim.openstreetmap.org/reverse?lat=${lat}&lon=${lng}&format=json`,
      { headers: { 'User-Agent': 'websitevisitordeanonymyxzer college project (github.com/a-nnurag/websitevisitordeanonymyxzer)' } });
    const d = await r.json();
    return d.display_name || '';
  } catch { return ''; }
}

// Tor Project's own exit-node list (OSINT-RESEARCH.md #2): free, official, no key. Refreshed hourly, reused across requests.
let torExits = null, torFetchedAt = 0;
async function isTorExit(ip) {
  if (Date.now() - torFetchedAt > 36e5) {
    torFetchedAt = Date.now();
    torExits = await fetchTimed('https://check.torproject.org/torbulkexitlist').then(r => r.ok ? r.text() : '').then(t => new Set(t.split('\n'))).catch(() => torExits || new Set());
  }
  return torExits.has(ip);
}

// HackerTarget's free ASN lookup (OSINT-RESEARCH.md #1): no key, used only when ipinfo fails or is rate-limited.
async function asnFallback(ip) {
  try {
    const line = await fetchTimed(`https://api.hackertarget.com/aslookup/?q=${ip}`).then(r => r.text());
    const org = line.match(/"[^"]*","[^"]*","[^"]*","([^"]*)"/); // "ip","asn","prefix","owner"
    return org ? { org: org[1], city: '', region: '', country: '', loc: '', timezone: '', postal: '' } : null;
  } catch { return null; }
}

async function lookupIp(ip) {
  // Local runs only: loopback/LAN IPs have no public org, so substitute a known public IP (Google DNS) to show data end-to-end.
  // Never on Render (it sets RENDER), where a private IP means a header problem and must not be reported as California.
  if (isPrivate(ip) && process.env.RENDER) return { org: 'private address (no lookup)', city: '', region: '', country: '', loc: '', timezone: '', postal: '' };
  const lookupTarget = isPrivate(ip) ? '8.8.8.8' : ip;
  const url = `https://ipinfo.io/${lookupTarget}/json${IPINFO_TOKEN ? `?token=${IPINFO_TOKEN}` : ''}`;

  try {
    const res = await fetchTimed(url);
    if (!res.ok) return (await asnFallback(lookupTarget)) || { org: 'lookup failed', city: '', region: '', country: '', loc: '', timezone: '', postal: '' };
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

const resolver = new dns.Resolver({ timeout: 2000, tries: 1 });
const reverseDns = ip => (isPrivate(ip) ? Promise.resolve('') : resolver.reverse(ip).then(n => n[0] || '', () => ''));

const km = (a, b, c, d) => { // haversine, straight-line distance between two lat/lng points
  const r = Math.PI / 180, h = Math.sin((c - a) * r / 2) ** 2 + Math.cos(a * r) * Math.cos(c * r) * Math.sin((d - b) * r / 2) ** 2;
  return 12742 * Math.asin(Math.sqrt(h));
};

// A second, independent free geolocation source (ip-api.com — HTTP only on its free tier, fine for a server-side call).
// Agreement with ipinfo does NOT prove accuracy: both databases generally anchor an IP to its ISP's registered regional
// hub (e.g. Delhi-NCR for North Indian Airtel/Jio ranges), not the subscriber's actual city — so they often agree *and*
// both be wrong by the same amount. A real example lives in ACCURACY.md. This only flags when two independent guesses
// at least diverge from each other; it can never confirm they're both right.
async function secondOpinion(ip) {
  try {
    const d = await fetchTimed(`http://ip-api.com/json/${ip}?fields=status,lat,lon,city`).then(r => r.json());
    return d.status === 'success' ? { lat: d.lat, lon: d.lon, city: d.city } : null;
  } catch { return null; }
}

// Shodan InternetDB (OSINT-RESEARCH.md): free, no key. Open ports/hostnames/CPEs/vulns from Shodan's own internet-wide
// scanning — legitimate because it's Shodan scanning the public internet, not a breach/leak lookup. 404 = IP never scanned.
async function internetDb(ip) {
  if (isPrivate(ip)) return null;
  try {
    const r = await fetchTimed(`https://internetdb.shodan.io/${ip}`);
    return r.ok ? await r.json() : null;
  } catch { return null; }
}

// IP -> company. Only a network that is neither a consumer ISP nor cloud/VPN says anything about an employer.
// shortcut: keyword match on the ASN owner, misfiles some names; commercial tools use a curated IP-to-company database
async function identify(org, ip) {
  if (await isTorExit(ip)) return { network: 'Tor exit node', company: '' };
  const name = org.replace(/^AS\d+\s+/, '');
  if (!/^AS\d+\s/.test(org)) return { network: 'unknown', company: '' };
  if (/amazon|aws|google|microsoft|azure|digitalocean|ovh|hetzner|linode|akamai|cloudflare|oracle|hosting|data ?cent|vpn|m247/i.test(name)) return { network: 'cloud / VPN', company: '' };
  if (/telecom|telekom|telecommunication|broadband|jio|airtel|bharti|vodafone|bsnl|cable|fib(er|re)|mobile|wireless|internet|network|communication|comcast|verizon|isp\b/i.test(name)) return { network: 'consumer ISP', company: '' };
  return { network: 'organisation', company: name };
}

// MIN_UNCERTAINTY_KM: ISP-hub bias (OSINT-RESEARCH.md / ACCURACY.md) regularly runs 100s of km even when sources agree,
// so the uncertainty shown is never smaller than this, no matter how closely the two sources match each other.
const MIN_UNCERTAINTY_KM = 50;
function locConfidence(geo, second) {
  if (!geo.loc || !second) return { locDisagreementKm: '', locUncertaintyKm: MIN_UNCERTAINTY_KM };
  const [la, lo] = geo.loc.split(',').map(Number);
  const d = Math.round(km(la, lo, second.lat, second.lon));
  return { locDisagreementKm: d, locUncertaintyKm: Math.max(MIN_UNCERTAINTY_KM, d * 2) };
}

// CORS * is intentional: the snippet runs on other people's websites and posts here.
app.post('/collect', async (req, res) => {
  res.setHeader('Access-Control-Allow-Origin', '*');
  const ip = clientIp(req);
  if (limited(ip)) return res.sendStatus(429);
  const { page, referrer, preciseLat, preciseLng, preciseAccuracy, fix, conn } = req.body || {};
  const pLat = num(preciseLat), pLng = num(preciseLng);
  const [geo, rdns, idb, second, preciseName] = await Promise.all([
    lookupIp(ip), reverseDns(ip), internetDb(ip), secondOpinion(isPrivate(ip) ? '8.8.8.8' : ip),
    pLat !== '' ? reverseGeocode(pLat, pLng) : ''
  ]);
  const net = await identify(geo.org, ip);
  const conf = locConfidence(geo, second);
  const ipName = geo.loc ? await reverseGeocode(...geo.loc.split(',').map(Number)) : '';
  const deviceId = str(req.body?.deviceId, 40), fingerprint = str(req.body?.fingerprint, 64), sessionId = str(req.body?.sessionId, 40);
  // Return visitor: the stored ID first; the fingerprint catches cleared storage (identical hardware can collide).
  const byId = visits.filter(v => deviceId && v.deviceId === deviceId);
  const earlier = byId.length ? byId : visits.filter(v => fingerprint && v.fingerprint === fingerprint);
  const sessions = new Set(earlier.map(v => v.sessionId).concat(sessionId)).size;
  visits.unshift({
    time: new Date().toISOString(), ip, page: str(page), referrer: str(referrer), ...geo, ...net, rdns, ...conf, ipLocationName: ipName,
    shodanHostnames: idb?.hostnames?.join(', ') || '', shodanPorts: idb?.ports?.join(', ') || '',
    deviceId, fingerprint, sessionId, sessions, bot: req.body?.bot === true,
    matchedBy: byId.length ? 'device ID' : earlier.length ? 'fingerprint' : '',
    preciseLat: pLat, preciseLng: pLng, preciseAccuracy: num(preciseAccuracy), preciseName,
    fix: str(fix, 100), conn: str(conn, 100)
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

// Public on purpose: it only ever reveals the caller's own ceiling (see OSINT-RESEARCH.md §4), never anyone else's.
app.get('/api/whoami', async (req, res) => {
  const ip = clientIp(req);
  const [geo, rdns, idb, second] = await Promise.all([lookupIp(ip), reverseDns(ip), internetDb(ip), secondOpinion(isPrivate(ip) ? '8.8.8.8' : ip)]);
  const net = await identify(geo.org, ip);
  const ipLocationName = geo.loc ? await reverseGeocode(...geo.loc.split(',').map(Number)) : '';
  res.json({ ip, ...geo, ...net, rdns, ...locConfidence(geo, second), secondOpinionCity: second?.city || '', ipLocationName,
    shodanHostnames: idb?.hostnames || [], shodanPorts: idb?.ports || [] });
});

if (require.main === module) app.listen(PORT, () => console.log(`Server running at http://localhost:${PORT}`));
app._resetTorCacheForTests = () => { torExits = null; torFetchedAt = 0; }; // the 1-hour Tor-list cache otherwise outlives a test
module.exports = app;
