"""Could two fingerprints be the same browser after an update? The rule-based variant of FP-STALKER (Vastel et al., 2018).

Used only when the visitor has no cookie, and shown as "possibly": identical phones can share a fingerprint.
Differences from the paper: we don't collect local storage or HTTP encoding; CPU, memory and touch points must match too,
because hardware doesn't change with an update; fonts come from width detection, not Flash.
"""
import re
from difflib import SequenceMatcher

FIXED = ("platform", "cookies", "doNotTrack", "canvas", "cpuCores", "memoryGB", "touchPoints")  # rules 1 and 3
SIMILAR = ("userAgent", "webgl", "languages")                                                   # rule 5
FREE = ("screen", "timezone")                                                                   # rule 6
BROWSERS = (("Edge", r"Edg(?:e|A|iOS)?/([\d.]{1,40})"), ("Opera", r"OPR/([\d.]{1,40})"), ("Samsung", r"SamsungBrowser/([\d.]{1,40})"),
            ("Firefox", r"(?:Firefox|FxiOS)/([\d.]{1,40})"), ("Chrome", r"(?:Chrome|CriOS)/([\d.]{1,40})"), ("Safari", r"Version/([\d.]{1,40})"))
SYSTEMS = ("Windows", "Android", "iPhone", "iPad", "Mac OS X", "CrOS", "Linux")


def browser(ua):
    """User-Agent -> (operating system, browser family, version tuple)."""
    system = next((s for s in SYSTEMS if s in ua), None)
    for family, pattern in BROWSERS:
        m = re.search(pattern, ua)
        if m:
            return system, family, tuple(int(x) for x in m[1].split(".") if x)[:4]
    return system, None, ()


def differences(old, new):
    """Number of allowed changes from old to new, or None if they can't be the same browser."""
    if not all(isinstance(f.get(k), str) and f[k] for f in (old, new) for k in ("userAgent", "canvas")):
        return None
    (os1, family1, v1), (os2, family2, v2) = browser(old["userAgent"]), browser(new["userAgent"])
    if not family1 or (os1, family1) != (os2, family2) or v2 < v1:  # rules 1 and 2
        return None
    if any(old.get(k) != new.get(k) for k in FIXED):
        return None
    a, b = (set(str(f.get("fonts") or "").split(",")) for f in (old, new))
    if not (a <= b or b <= a):  # rule 4: fonts added or removed, not both
        return None
    changed = [k for k in SIMILAR if old.get(k) != new.get(k)]
    if any(SequenceMatcher(None, str(old.get(k)), str(new.get(k))).ratio() <= 0.75 for k in changed):
        return None
    total = len(changed) + sum(old.get(k) != new.get(k) for k in FREE)
    return total if total < 2 else None  # rule 7 (which also covers the limits in rules 5 and 6)


def find(new, known):
    """known: {visitor id: [its latest fingerprints]} -> (id, changes); None if nothing fits or several browsers do."""
    exact, close = set(), set()
    for visitor, fingerprints in known.items():
        for old in fingerprints:
            n = differences(old, new)
            if n is not None:
                (close if n else exact).add(visitor)
    for ids, n in ((exact, 0), (close, 1)):
        if ids:
            return (ids.pop(), n) if len(ids) == 1 else None
    return None
