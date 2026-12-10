# websitevisitordeanonymyxzer

A college research project on visitor de-anonymization and its defenses. It reproduces, and explains, the techniques used by real commercial trackers (modeled on Snitcher Radar — see `ANALYSIS.md`), then documents and demonstrates how to detect and defeat each one — see `COUNTERMEASURES.md` and `public/privacy-check.html`.

It shows what a website can learn from a visitor's IP address (organisation, approximate location) and, with explicit permission, their precise browser location.

- `public/snippet.js`: the one-line script a site pastes in its `<head>`. It shows a consent banner and sends the visit only after the visitor clicks **Allow**.
- `public/test-site.html`: a fake customer site that loads the snippet and has an opt-in precise-location button.
- `public/dashboard.html`: table of visits (password protected).

## Run

```
npm install
DASHBOARD_PASSWORD=choose-a-strong-one npm start
npm test
```

On Render set `DASHBOARD_PASSWORD` (Environment tab). Without it the dashboard and `/api/visits` stay closed (503). Open `/dashboard.html` over HTTPS and log in with any username and that password. Optional: `IPINFO_TOKEN` for higher ipinfo.io limits.

## Notes

- Visitor IPs and locations are personal data. Only collect from people who agreed, and restart or redeploy to wipe the in-memory list after the demo.
- Visits live in memory only (last 1000), so they are lost on restart. `/collect` is rate limited to 30 posts per minute per IP and accepts bodies up to 10 KB.
