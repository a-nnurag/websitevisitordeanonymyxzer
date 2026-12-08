(function () {
  var thisScript = document.currentScript;
  var endpoint = thisScript ? thisScript.src.replace(/snippet\.js.*$/, 'collect') : '/collect';

  fetch(endpoint, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ page: location.href, referrer: document.referrer }),
    keepalive: true
  }).catch(function () {});
})();
