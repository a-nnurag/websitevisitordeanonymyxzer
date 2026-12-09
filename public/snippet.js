(function () {
  var thisScript = document.currentScript;
  var endpoint = thisScript ? thisScript.src.replace(/snippet\.js.*$/, 'collect') : '/collect';
  var KEY = 'vid-consent-v2'; // bumped: device ID and fingerprint need a fresh Allow

  // Same techniques seen in Snitcher Radar: a first-party device ID kept 1 year, a 30-minute session window,
  // a SHA-256 of canvas/GPU/screen traits, and an automation flag.
  function randomId() { return Date.now().toString(36) + Math.random().toString(36).slice(2, 10); }

  function ids() {
    var now = Date.now(), store = {};
    try { store = JSON.parse(localStorage.getItem('vid-ids')) || {}; } catch (e) {}
    if (!store.deviceId || now - store.created > 31536e6) store = { deviceId: randomId(), created: now };
    if (!store.sessionId || now - store.last > 18e5) store.sessionId = randomId();
    store.last = now;
    try { localStorage.setItem('vid-ids', JSON.stringify(store)); } catch (e) {}
    return { deviceId: store.deviceId, sessionId: store.sessionId };
  }

  async function fingerprint() {
    try {
      var c = document.createElement('canvas');
      c.width = 240; c.height = 60;
      var x = c.getContext('2d');
      x.font = '16px Arial'; x.fillStyle = '#0a0'; x.fillText('fingerprint 😎 12345', 2, 20);
      x.globalCompositeOperation = 'multiply'; x.fillStyle = '#ff0'; x.beginPath(); x.arc(120, 30, 20, 0, 2 * Math.PI); x.fill();
      var gl = document.createElement('canvas').getContext('webgl');
      var dbg = gl && gl.getExtension('WEBGL_debug_renderer_info');
      var traits = [c.toDataURL(), dbg ? gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL) : '', screen.width, screen.height,
        screen.colorDepth, Intl.DateTimeFormat().resolvedOptions().timeZone, navigator.language,
        navigator.hardwareConcurrency, navigator.deviceMemory, navigator.platform];
      var hash = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(JSON.stringify(traits)));
      return Array.from(new Uint8Array(hash), function (b) { return b.toString(16).padStart(2, '0'); }).join('');
    } catch (e) { return ''; } // blocked canvas, or no crypto.subtle on plain http
  }

  // Snitcher Radar (commercial company-level identification) for comparison with our own tracker.
  // Loaded only after the visitor allows tracking, and told so via giveCookieConsent (queued until the library loads).
  function loadSnitcher() {
    if (window.Snitcher) return;
    var cfg = { apiEndpoint: 'https://radar.snitcher.com', cdn: 'https://cdn.snitcher.com', namespace: 'Snitcher', profileId: 'ssNkHw9APk' };
    window.Snitcher = [['giveCookieConsent']];
    var s = document.createElement('script');
    s.async = true;
    s.id = '__radar__';
    s.setAttribute('data-settings', JSON.stringify(cfg));
    s.src = cfg.cdn + '/releases/latest/radar.min.js';
    document.head.appendChild(s);
  }

  async function send() {
    loadSnitcher();
    var who = ids();
    who.fingerprint = await fingerprint();
    who.bot = !!navigator.webdriver;
    window.vid = who; // lets the page's own opt-in posts be linked to this visitor
    fetch(endpoint, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(Object.assign({ page: location.href, referrer: document.referrer }, who)),
      keepalive: true
    }).catch(function () {});
  }

  function choose(answer) {
    try { localStorage.setItem(KEY, answer); } catch (e) {}
    if (answer === 'yes') send();
  }

  // Consent first: nothing is sent until the visitor clicks Allow (the choice is remembered).
  var saved = null;
  try { saved = localStorage.getItem(KEY); } catch (e) {}
  if (saved === 'yes') return send();
  if (saved === 'no') return;

  document.addEventListener('DOMContentLoaded', function () {
    var bar = document.createElement('div');
    bar.style.cssText = 'position:fixed;left:0;right:0;bottom:0;padding:12px 16px;background:#222;color:#fff;font:14px sans-serif;z-index:99999';
    bar.textContent = 'This demo records your IP address, approximate location, company/network, pages visited, and a device ID and browser fingerprint to recognise return visits. It also loads Snitcher, a third-party tracker. Allow? ';
    ['yes', 'no'].forEach(function (answer) {
      var b = document.createElement('button');
      b.textContent = answer === 'yes' ? 'Allow' : 'Decline';
      b.style.marginLeft = '8px';
      b.onclick = function () { choose(answer); bar.remove(); };
      bar.appendChild(b);
    });
    document.body.appendChild(bar);
  });
})();
