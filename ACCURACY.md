# Why IP-based location is biased toward the ISP's hub, not the device

Raised directly by testing: a device physically in Lucknow, on Airtel, showed up on the dashboard near Delhi-NCR. That's not a bug in this project — it's how IP geolocation databases generally work, and it's worth understanding rather than just working around.

## The real example (tested live, not simulated)

IP `122.161.52.2xx` (an Airtel broadband line, home connection):

| Source | Reported city | Lat, Lng |
|---|---|---|
| ipinfo.io | Ghaziabad | 28.6850, 77.3526 |
| ip-api.com (independent second source) | Noida | 28.5759, 77.3345 |
| **Actual device location** | **Lucknow** | ~26.8467, 80.9462 |

The two sources agree with **each other** within 12.3 km — which would normally look like strong confidence. Both are **~408 km wrong** versus the device's actual city. Agreement between sources proves the sources share a method, not that the method is accurate.

## Why this happens
IP geolocation databases (MaxMind, ipinfo, ip-api, and the free/paid tools everyone in this space uses) generally derive an IP block's coordinates from:
- where the **ISP registered** that block (often a regional head office or NOC — for a lot of North Indian Airtel/Jio ranges, that's Delhi-NCR, regardless of which city the actual subscribers sit in),
- or the **CGNAT gateway** the traffic physically or logically routes through, which can serve a wide geographic radius from one point.

A single IP, especially on a large ISP, can be assigned to subscribers spread across an entire state. The database isn't tracking the device — it's reporting where the network operator's infrastructure (or registration paperwork) is anchored. Static business IPs with a company's own PTR/WHOIS entry are more accurate; large consumer ISP pools are the worst case, and are exactly the kind of traffic a public website gets the most of.

## What this project does about it (`server.js`)
- **A second opinion:** every lookup now also queries `ip-api.com` (free, independent of ipinfo) and computes the distance between the two.
- **An uncertainty radius, not a dot:** the dashboard map draws a circle, not a point — at least 50 km, and at least **2× the distance the two sources disagree by**, whichever is larger. The circle is deliberately imprecise because the real location often is.
- **What this can't fix:** the 50 km floor is a guess calibrated to this one real example, not a general bound — some ISP/region combinations are biased by much more (hundreds of km, as shown above), others by less. Agreement between the two sources is shown but explicitly **not** used to shrink the circle below the floor, because the Lucknow example shows agreement without accuracy.

## What would actually fix it
Nothing free or legal, from the network side alone:
- **A paid, more granular geolocation database** might narrow the error somewhat, but the underlying method (inferring from routing/registration, not the device) doesn't change — the bias can shrink, not disappear.
- **The only accurate fix is what this project already has**: the visitor's own device reporting its location via the opt-in browser Geolocation API (GPS/Wi-Fi), shown in green on the map. That's the entire reason `test-site.html`'s "Enable precise location" button exists — it's not a nicety alongside the IP-based guess, it's the only one of the two that can actually be correct.

**For your report:** this is a second concrete, numbers-backed example (alongside `OSINT-RESEARCH.md` §4) of a limit that isn't a missing feature — it's a structural property of how IP geolocation works, worth stating plainly rather than papering over with a "more precise" claim no free tool can actually back up.
