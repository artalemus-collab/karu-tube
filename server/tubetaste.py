"""Karu-tube taste from a person's YouTube watch history (Google Takeout). Pure functions: no database, no network."""
import calendar, collections, html, io, json, math, re, time, zipfile, zlib
import numpy as np
from datetime import datetime, timezone

MAX_VIDEOS = 20000
_MAX_MEMBER = 200 * 1024 * 1024
_VID = re.compile(r"watch\?v=([\w-]{11})")
_EN_DATE = re.compile(r"([A-Z][a-z]{2})[a-z]*\.? (\d{1,2}), (\d{4}), (\d{1,2}):(\d{2}):(\d{2})\s*([AP]M)")
_EN_DAY_FIRST = re.compile(r"(?<!\d)(\d{1,2}) ([A-Z][a-z]{2})[a-z]*\.? (\d{4}),? (\d{1,2}):(\d{2}):(\d{2})(?:\s*([AP]M))?")
_NUM_DATE = re.compile(r"(?<!\d)(\d{1,2})[./](\d{1,2})[./](\d{4}),? (\d{1,2}):(\d{2}):(\d{2})(?:\s*([AP]M))?")
_ISO_DATE = re.compile(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})[ T](\d{1,2}):(\d{2}):(\d{2})")
_YEAR = re.compile(r"(?<!\d)(19[9]\d|20\d\d)(?!\d)")
_MONTHS = {m: i for i, m in enumerate(["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], 1)}
_YEAR_SECS = 365.25 * 86400


def _text(s):
    return html.unescape(re.sub(r"<[^>]*>", "", s)).replace(" ", " ").replace("\xa0", " ").strip()


def _json_list(raw):
    try:
        d = json.loads(raw.decode("utf-8-sig", "replace"))
    except (ValueError, RecursionError):
        return None
    return d if isinstance(d, list) and any(isinstance(e, dict) and "watch?v=" in str(e.get("titleUrl", "")) for e in d) else None


def _looks_html(raw):
    return b"outer-cell" in raw and b"watch?v=" in raw


def _utc(y, mo, d, h, mi, sec, ampm=None):
    """Unix seconds (UTC) for a date's parts, or None if they aren't a real date and time."""
    if ampm:
        if not 1 <= h <= 12: return None
        h = h % 12 + (12 if ampm == "PM" else 0)
    if not (1 <= mo <= 12 and 1 <= d <= calendar.monthrange(y, mo)[1] and h < 24 and mi < 60 and sec < 62): return None
    return calendar.timegm((y, mo, d, h, mi, sec))


def _when(s):
    """(unix seconds | None, year | None) from a date string. Exact (taken as UTC): "Mar 4, 2025, 10:00:00 AM",
    "4 Mar 2025, 10:00:00" (AM/PM or not), "04.03.2025, 10:00:00", "04/03/2025, 10:00:00" (day first), "2025-03-04 10:00:00"
    and ISO; any other date gives only its year."""
    s = str(s or "").replace("\u202f", " ").replace("\xa0", " ")
    try:
        d = datetime.fromisoformat(s.strip().replace("Z", "+00:00"))
        if d.tzinfo is None: d = d.replace(tzinfo=timezone.utc)
        return d.timestamp(), d.year
    except ValueError:
        pass
    for rx, order in ((_EN_DATE, "mdy"), (_EN_DAY_FIRST, "dmy"), (_NUM_DATE, "dmy#"), (_ISO_DATE, "ymd")):
        m = rx.search(s)
        if not m: continue
        g = m.groups()
        if order == "ymd": y, mo, d = int(g[0]), int(g[1]), int(g[2])
        elif order == "mdy": y, mo, d = int(g[2]), _MONTHS.get(g[0], 0), int(g[1])
        elif order == "dmy": y, mo, d = int(g[2]), _MONTHS.get(g[1], 0), int(g[0])
        else:
            y, d, mo = int(g[2]), int(g[0]), int(g[1])
            if mo > 12 >= d: d, mo = mo, d   # month first after all
        at = _utc(y, mo, d, int(g[3]), int(g[4]), int(g[5]), g[6] if len(g) > 6 else None)
        if at is not None: return at, y
    y = _YEAR.search(s)
    return None, int(y[1]) if y else None


def _raw(s):
    return str(s if s is not None else "").replace("\u202f", " ").replace("\xa0", " ").strip()


def _from_json(items):
    out = []
    for e in items:
        if not isinstance(e, dict): continue
        m = _VID.search(str(e.get("titleUrl", "")))
        if not m or e.get("header") == "YouTube Music": continue
        if any("Google Ads" in str(d.get("name", "")) for d in e.get("details") or [] if isinstance(d, dict)): continue
        sub = next((x for x in e.get("subtitles") or [] if isinstance(x, dict)), {})
        c = re.search(r"/channel/(UC[\w-]+)", str(sub.get("url", "")))
        out.append({"vid": m[1], "title": str(e.get("title", "")), "channel": str(sub.get("name", "")),
                    "cid": c[1] if c else None, "when": _when(e.get("time")), "raw": _raw(e.get("time"))})
    return out


def _from_html(page):
    out = []
    for b in page.split('class="outer-cell')[1:]:
        if "Google Ads" in b: continue
        h = re.search(r'class="header-cell[^"]*">\s*<p[^>]*>(.*?)</p>', b, re.S)
        if h and _text(h[1]) == "YouTube Music": continue
        a = re.search(r'<a href="[^"]*?watch\?v=([\w-]{11})[^"]*"[^>]*>(.*?)</a>', b, re.S)
        if not a: continue
        title = _text(a[2])
        if "watch?v=" in title: continue
        c = re.search(r'<a href="[^"]*/channel/(UC[\w-]+)[^"]*"[^>]*>(.*?)</a>', b, re.S)
        cell = re.search(r'class="content-cell[^"]*">(.*?)</div>', b, re.S)
        parts = [_text(p) for p in re.split(r"<br\s*/?>", cell[1])] if cell else []
        date = next((p for p in reversed(parts) if p), "")
        out.append({"vid": a[1], "title": title, "channel": _text(c[2]) if c else "", "cid": c[1] if c else None,
                    "when": _when(date), "raw": _raw(date)})
    return out


def _strip_prefix(entries):
    """JSON titles carry 'Watched ' in English, a translation elsewhere: take off a prefix most titles share."""
    titles = [e["title"] for e in entries]
    if not titles: return
    n = 0
    if sum(t.startswith("Watched ") for t in titles) >= 0.8 * len(titles): n = -1
    elif len(titles) >= 3:
        for k in (3, 2, 1):
            top = collections.Counter(tuple(t.split()[:k]) for t in titles if len(t.split()) > k).most_common(1)
            if top and top[0][1] >= 0.8 * len(titles): n = k; break
    for e in entries:
        t = e["title"]
        if n == -1: e["title"] = t[8:] if t.startswith("Watched ") else t
        elif n and tuple(t.split()[:n]) == top[0][0] and len(t.split()) > n: e["title"] = " ".join(t.split()[n:])


def _place(entries):
    """Give every entry an 'at': its date, else spread through its year, else through the last 3 years (file order, newest
    first), never later than now. An estimated 'at' keeps the date text it came from in 'raw' ("" with no year in it), for
    telling a repeat import apart from a new watch; an exact one has raw None."""
    by_year = collections.defaultdict(list)
    now = time.time()
    for e in entries:
        at, year = e.pop("when")
        e["at"] = at
        if at is None:
            by_year[year].append(e)
            if year is None: e["raw"] = ""
        else: e["raw"] = None
    for year, es in by_year.items():
        if year is None:
            top, span = now, 3 * _YEAR_SECS
        else:
            start = calendar.timegm((year, 1, 1, 0, 0, 0))
            top = min(calendar.timegm((year + 1, 1, 1, 0, 0, 0)), now); span = max(0.0, top - start)
        for i, e in enumerate(es): e["at"] = top - (i + 0.5) / len(es) * span


def parse_history(raw: bytes) -> list:
    """Watch history from a Takeout .zip, a history .json or a history .html: newest first, file order. [] if there is none."""
    found = []   # (is_json, payload)
    if raw[:2] == b"PK":
        try:
            z = zipfile.ZipFile(io.BytesIO(raw))
            for i in z.infolist():
                if i.is_dir() or i.file_size > _MAX_MEMBER: continue
                try:
                    data = z.read(i)
                except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, RuntimeError, OSError):
                    continue   # one damaged member must not lose the rest
                items = _json_list(data) if data.lstrip()[:1] in (b"[", b"\xef") else None
                if items is not None: found.append((0, items))
                elif _looks_html(data): found.append((1, data.decode("utf-8", "replace")))
        except (zipfile.BadZipFile, NotImplementedError, RuntimeError, OSError):
            return []
    else:
        items = _json_list(raw)
        if items is not None: found.append((0, items))
        elif _looks_html(raw): found.append((1, raw.decode("utf-8", "replace")))
    for is_html, payload in sorted(found, key=lambda f: f[0]):
        entries = _from_html(payload) if is_html else _from_json(payload)
        if not is_html:
            _strip_prefix(entries)
            entries = [e for e in entries if e["title"] and "watch?v=" not in e["title"]]
        if entries:
            _place(entries)
            return entries
    return []


# ---- weights: how much each past video says about taste ----
HALF_LIFE_D = 365


def fade(at: float, now: float) -> float:
    """1 now, 0.5 a year ago, and so on; a time in the future counts as now."""
    return 0.5 ** (max(0.0, now - at) / 86400 / HALF_LIFE_D)


def history_weight(times: list, now: float) -> float:
    """A watch-history video: the latest watch fades, repeat watches add up with diminishing returns."""
    if not times: return 0.0
    return fade(max(times), now) * (1 + math.log2(len(times)))


def mark_weight(m: dict, now: float) -> float:
    """What a marks row (rating, less, done, pos, len, watched, last) says: + liked / finished / watched past half, - stopped early, not for me."""
    n = float(m.get("len") or 0)
    last = m.get("last")
    last = now if last is None else last
    pos, watched = m.get("pos") or 0, m.get("watched") or 0
    w = 0.0
    if m.get("done"): w += 2
    elif n > 0 and max(pos, watched) / n >= 0.5: w += 1
    if not m.get("done") and n > 300 and watched < min(120, 0.2 * n) and pos < 0.2 * n and now - last > 6 * 3600: w -= 1
    if m.get("rating") == 1: w += 3
    elif m.get("rating") == -1: w -= 3
    if m.get("less"): w -= 2
    return w * fade(last, now)


# ---- nearest-video scoring ----
def near_score(E, P, wp, N, wn, k: int = 5):
    """Per candidate row of E: (score, index into P of the closest positive or -1, its similarity).
    score = mean over its k nearest positives of (sim - 0.5) * min(1, w/2), minus the strongest pull of a negative
    (with no positives at all, only the negative part)."""
    n = len(E)
    score, best, bsim = np.zeros(n, np.float32), np.full(n, -1, int), np.zeros(n, np.float32)
    if n == 0 or (len(P) == 0 and len(N) == 0): return score, best, bsim
    kk = min(k, len(P))
    wpc = np.minimum(1.0, np.abs(np.asarray(wp, np.float32)) / 2)
    wnc = np.minimum(1.0, np.abs(np.asarray(wn, np.float32)) / 2)
    for a in range(0, n, 256):
        sc = np.zeros(len(E[a:a + 256]), np.float32)
        if kk:
            S = E[a:a + 256] @ P.T
            rows = np.arange(len(S))[:, None]
            top = np.argpartition(S, -kk, axis=1)[:, -kk:] if kk < S.shape[1] else np.tile(np.arange(S.shape[1]), (len(S), 1))
            st = S[rows, top]
            sc = ((st - 0.5) * wpc[top]).mean(axis=1)
            j = top[rows[:, 0], st.argmax(axis=1)]
            best[a:a + 256], bsim[a:a + 256] = j, S[rows[:, 0], j]
        if len(N):
            neg = (2 * np.maximum(0, E[a:a + 256] @ N.T - 0.6) * wnc).max(axis=1)
            sc = sc - neg
        score[a:a + 256] = sc
    return score, best, bsim


# ---- interest groups ----
def choose_k(n: int) -> int:
    if n < 30: return 0
    return min(max(10, min(20, round(math.sqrt(n / 3)))), n // 8)


def kmeans(X, w, k: int, seed: int = 0, iters: int = 25):
    """Spherical k-means (cosine), k-means++ start, weighted centroids. -> (unit centroids [k,d], labels [n])."""
    X = np.asarray(X, np.float32); w = np.abs(np.asarray(w, np.float64)) + 1e-9
    n = len(X); k = min(k, n)
    if k <= 0: return X[:0], np.zeros(n, int)
    rng = np.random.default_rng(seed)
    C = [X[rng.choice(n, p=w / w.sum())]]
    d = np.maximum(0, 1 - X @ C[0])
    for _ in range(1, k):
        p = w * d ** 2
        i = rng.choice(n, p=p / p.sum()) if p.sum() > 0 else int(rng.integers(n))
        C.append(X[i]); d = np.minimum(d, np.maximum(0, 1 - X @ X[i]))
    C = np.array(C, np.float32)
    labels = np.full(n, -1)
    for _ in range(iters):
        S = X @ C.T
        new = S.argmax(axis=1)
        cnt = np.bincount(new, minlength=k)
        for c in range(k):   # an emptied group takes the worst-fitting point of a group with company
            if cnt[c] == 0:
                fit = np.where(cnt[new] > 1, S.max(axis=1), np.inf)
                i = int(fit.argmin())
                cnt[new[i]] -= 1; new[i] = c; cnt[c] = 1; S[i, :] = 1
        if (new == labels).all(): break
        labels = new
        for c in range(k):
            v = (X[labels == c] * w[labels == c, None]).sum(axis=0)
            C[c] = v / (np.linalg.norm(v) or 1)
    else:
        labels = (X @ C.T).argmax(axis=1)   # labels match the last centroid update
    return C, labels


def carry_over(old, new, min_sim: float = 0.85) -> list:
    """For each new centroid the old one it inherits (closest first, similarity >= min_sim, each old used once), else None."""
    out = [None] * len(new)
    if len(old) == 0 or len(new) == 0: return out
    S = np.asarray(new) @ np.asarray(old).T
    used = set()
    for f in np.argsort(-S, axis=None):
        i, j = divmod(int(f), S.shape[1])
        if S[i, j] < min_sim: break
        if out[i] is None and j not in used: out[i] = j; used.add(j)
    return out


def nearest(E, C):
    """Closest centroid per row: (index, similarity, clear) - clear when sim > 0.6 and 0.03 above the runner-up."""
    S = np.asarray(E) @ np.asarray(C).T
    idx = S.argmax(axis=1); r = np.arange(len(S))
    sim = S[r, idx]
    if S.shape[1] > 1:
        S2 = S.copy(); S2[r, idx] = -np.inf; second = S2.max(axis=1)
    else:
        second = np.full(len(S), -np.inf)
    return idx, sim, (sim > 0.6) & (sim - second > 0.03)
