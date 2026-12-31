// Visitor Insights: which companies visit this website?
//
//   <script src="https://OUR-SERVER/t.js" data-key="pk_..." defer></script>
//
// Nothing is stored or sent until the visitor clicks Accept. Then: this page's path, the website they came from (name only),
// the company a signed link was made for (?c=...), if there is one,
// and a random ID in a cookie of this website, which cannot follow anyone to another website.
//
// Two optional attributes:
//   data-server="https://OUR-SERVER"   when the website serves its own copy of this file, so the question appears at once
//   data-consent="given"               when the visitor already agreed somewhere else, such as testers who joined an experiment.
//                                      Then there is no question. Our server refuses it, except for our own team's websites.
//
// For the website's own code:
//   visitorInsights.email("priya@acme.in")   after someone gives a work email in a form; only "acme.in" is sent
//   visitorInsights.location()               after a click on "Share my location"; the browser asks too. -> metres of accuracy, or null
//   visitorInsights.forget()                 delete this browser's data; put it behind a "Forget me" link. -> true when it is gone
(() => {
  const script = document.currentScript, key = script.dataset.key, server = script.dataset.server || new URL(script.src).origin;
  const COOKIE = "visitor_insights", DAYS = 90;  // holds the random ID, or "no"

  const read = () => (document.cookie.match(`(?:^|; )${COOKIE}=([^;]*)`) || [])[1];
  const write = (value, days) => {
    const secure = location.protocol === "https:" ? "; Secure" : "";
    document.cookie = `${COOKIE}=${value}; Max-Age=${days * 86400}; Path=/; SameSite=Lax${secure}`;
  };
  const agreed = () => (/^[\w-]{22}$/.test(read() || "") ? read() : null);
  const leaving = () => (/^no\.[\w-]{22}$/.test(read() || "") ? read().slice(3) : null);  // asked to be forgotten, but our server did not answer yet

  function newId() {  // 16 random bytes as 22 URL-safe characters
    const bytes = crypto.getRandomValues(new Uint8Array(16));
    return btoa(String.fromCharCode(...bytes)).replaceAll("+", "-").replaceAll("/", "_").replaceAll("=", "");
  }

  // One after the other, so a company never arrives before its visit. A free server may be asleep: try three times.
  let queue = Promise.resolve();
  function send(what, extra) {
    const body = JSON.stringify({ key, id: agreed(), page: location.pathname, ...extra });
    const post = async (tries) => {
      const answer = await fetch(`${server}/t/${what}`, { method: "POST", body, keepalive: true, credentials: "omit" }).catch(() => null);
      if (answer?.ok || tries === 1) return answer?.ok ? answer : null;
      await new Promise(done => setTimeout(done, 8000));
      return post(tries - 1);
    };
    return (queue = queue.then(() => post(3)));
  }

  function visit() {
    let referrer = "";
    try { referrer = new URL(document.referrer).hostname; } catch { /* opened directly */ }
    if (referrer === location.hostname) referrer = "";
    return send("visit", { referrer, link: new URLSearchParams(location.search).get("c") || undefined,
      invited: script.dataset.consent === "given" || undefined });  // of the ?query only our own signed company link: the rest can hold personal data
  }

  // The first answer is often rough, so listen for up to 10 seconds and keep the best. Stops there: never in the background.
  function bestFix() {
    return new Promise(done => {
      if (!navigator.geolocation) return done(null);
      let best = null, watch, timer;
      const stop = () => { navigator.geolocation.clearWatch(watch); clearTimeout(timer); done(best); };
      watch = navigator.geolocation.watchPosition(({ coords }) => {
        timer ||= setTimeout(stop, 10000);  // counts from the first answer, not while the person reads the question
        if (!best || coords.accuracy < best.accuracy) best = { lat: coords.latitude, lon: coords.longitude, accuracy: coords.accuracy };
        if (best.accuracy < 30) stop();
      }, stop, { enableHighAccuracy: true, timeout: 20000, maximumAge: 0 });
    });
  }

  function ask() {
    const bar = document.createElement("div");
    bar.setAttribute("role", "dialog");
    bar.setAttribute("aria-label", "Visitor statistics");
    bar.style.cssText = "position:fixed;left:16px;right:16px;bottom:16px;max-width:560px;margin:auto;padding:16px;z-index:2147483647;"
      + "background:#fff;color:#1d2330;border:1px solid #c5cbd6;border-radius:8px;font:15px/1.5 system-ui,sans-serif";
    const text = document.createElement("p"), more = document.createElement("a");
    text.style.margin = "0 0 12px";
    text.textContent = `May this website record your IP address, the pages you view here and the link or website you came from, to see which company visitors come from? It is deleted after ${DAYS} days. `;
    more.href = `${server}/privacy`;
    more.target = "_blank";
    more.rel = "noopener";
    more.textContent = "Details";
    text.append(more);
    bar.append(text);
    const choice = (label, action) => {  // both choices look the same, so neither is pushed
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = label;
      button.style.cssText = "font:inherit;padding:8px 16px;margin-right:8px;border:1px solid #2457d6;border-radius:6px;background:#fff;color:#2457d6;cursor:pointer";
      button.onclick = () => { bar.remove(); action(); };
      bar.append(button);
    };
    choice("Accept", () => { write(newId(), DAYS); visit(); });
    choice("No thanks", () => write("no", DAYS));
    document.body.append(bar);
  }

  window.visitorInsights = {
    email(address) {
      const domain = String(address).split("@")[1];
      return agreed() && domain ? send("company", { company: domain.trim() }) : Promise.resolve(null);
    },
    async location() {
      const place = agreed() && await bestFix();
      const saved = place && await send("location", { location: place, zone: Intl.DateTimeFormat().resolvedOptions().timeZone });
      return saved ? Math.round(place.accuracy) : null;
    },
    async forget() {
      const id = agreed() || leaving();
      if (!id) { write("no", DAYS); return true; }
      write(`no.${id}`, DAYS);  // stops recording at once, and tries again on the next page if this fails
      const gone = await send("forget", { id });
      if (gone) write("no", DAYS);
      return Boolean(gone);
    },
  };

  if (!key) console.warn("Visitor Insights: data-key is missing");
  else if (leaving()) window.visitorInsights.forget();
  else if (script.dataset.consent === "given") { if (!agreed()) write(newId(), DAYS); visit(); }
  else if (agreed()) visit();
  else if (!read() && !navigator.globalPrivacyControl) ask();  // a browser that says "do not track me" is not even asked
})();
