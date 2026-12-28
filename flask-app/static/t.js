// Visitor Insights: which companies visit this website?
//
//   <script src="https://OUR-SERVER/t.js" data-key="pk_..." defer></script>
//
// Nothing is stored or sent until the visitor clicks Accept. Then: this page's path, the website they came from (name only),
// and a random ID in a cookie of this website, which cannot follow anyone to another website.
//
// For the website's own code:
//   visitorInsights.email("priya@acme.in")   after someone gives a work email in a form; only "acme.in" is sent
//   visitorInsights.forget()                 delete this browser's data; put it behind a "Forget me" link
(() => {
  const script = document.currentScript, key = script.dataset.key, server = new URL(script.src).origin;
  const COOKIE = "visitor_insights", DAYS = 90;  // holds the random ID, or "no"

  const read = () => (document.cookie.match(`(?:^|; )${COOKIE}=([^;]*)`) || [])[1];
  const write = (value, days) => {
    const secure = location.protocol === "https:" ? "; Secure" : "";
    document.cookie = `${COOKIE}=${value}; Max-Age=${days * 86400}; Path=/; SameSite=Lax${secure}`;
  };
  const agreed = () => (read() && read() !== "no" ? read() : null);

  function newId() {  // 16 random bytes as 22 URL-safe characters
    const bytes = crypto.getRandomValues(new Uint8Array(16));
    return btoa(String.fromCharCode(...bytes)).replaceAll("+", "-").replaceAll("/", "_").replaceAll("=", "");
  }

  function send(what, extra) {
    const body = JSON.stringify({ key, id: agreed(), ...extra });
    return fetch(`${server}/t/${what}`, { method: "POST", body, keepalive: true, credentials: "omit" }).catch(() => null);
  }

  function visit() {
    let referrer = "";
    try { referrer = new URL(document.referrer).hostname; } catch { /* opened directly */ }
    if (referrer === location.hostname) referrer = "";
    return send("visit", { page: location.pathname, referrer });  // no ?query: it can hold personal data
  }

  function ask() {
    const bar = document.createElement("div");
    bar.setAttribute("role", "dialog");
    bar.setAttribute("aria-label", "Visitor statistics");
    bar.style.cssText = "position:fixed;left:16px;right:16px;bottom:16px;max-width:560px;margin:auto;padding:16px;z-index:2147483647;"
      + "background:#fff;color:#1d2330;border:1px solid #c5cbd6;border-radius:8px;font:15px/1.5 system-ui,sans-serif";
    const text = document.createElement("p"), more = document.createElement("a");
    text.style.margin = "0 0 12px";
    text.textContent = `May this website record your IP address and the pages you view here, to see which company visitors come from? It is deleted after ${DAYS} days. `;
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
    async forget() {
      if (agreed()) await send("forget");
      write("no", DAYS);
    },
  };

  if (!key) console.warn("Visitor Insights: data-key is missing");
  else if (agreed()) visit();
  else if (!read() && !navigator.globalPrivacyControl) ask();  // a browser that says "do not track me" is not even asked
})();
