(function () {
  var thisScript = document.currentScript;
  var endpoint = thisScript ? thisScript.src.replace(/snippet\.js.*$/, 'collect') : '/collect';
  var KEY = 'vid-consent';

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

  function send() {
    loadSnitcher();
    fetch(endpoint, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ page: location.href, referrer: document.referrer }),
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
    bar.textContent = 'This demo site records your IP address, approximate location and the page you visited. Allow? ';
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
