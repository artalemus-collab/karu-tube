"""Karu-tube taste from YouTube watch history (tubetaste.py). Pure functions: no database, no network.

    cd server && ../venv/bin/python test_tube_history.py
"""
import io, json, time, zipfile
import tubetaste

failed = 0
def check(name, ok, detail=""):
    global failed; failed += not ok
    print(("PASS " if ok else "FAIL ") + name + (f"   [{detail}]" if detail and not ok else ""))

# ---- parse_history ----
H = tubetaste.parse_history
j = [{"header": "YouTube", "title": "Watched Japanese joinery basics", "titleUrl": "https://www.youtube.com/watch?v=AAAAAAAAAAA",
      "subtitles": [{"name": "Joinery Co", "url": "https://www.youtube.com/channel/UCaaaaaaaaaaaaaaaaaaaaaa"}], "time": "2025-03-04T10:00:00.000Z"},
     {"header": "YouTube", "title": "Watched an ad", "titleUrl": "https://www.youtube.com/watch?v=BBBBBBBBBBB", "time": "2025-03-04T09:00:00Z", "details": [{"name": "From Google Ads"}]},
     {"header": "YouTube Music", "title": "Watched A song", "titleUrl": "https://www.youtube.com/watch?v=CCCCCCCCCCC", "time": "2025-03-03T09:00:00Z"},
     {"header": "YouTube", "title": "Watched https://www.youtube.com/watch?v=DDDDDDDDDDD", "titleUrl": "https://www.youtube.com/watch?v=DDDDDDDDDDD", "time": "2025-03-02T09:00:00Z"},
     {"header": "YouTube", "title": "Watched a video that has been removed", "time": "2025-03-01T09:00:00Z"}]
jbytes = json.dumps(j).encode()
r = H(jbytes)
check("json: only the real watch is kept", [e["vid"] for e in r] == ["AAAAAAAAAAA"], r)
check("json: 'Watched ' is taken off the title", r[0]["title"] == "Japanese joinery basics")
check("json: channel id and name", r[0]["cid"] == "UCaaaaaaaaaaaaaaaaaaaaaa" and r[0]["channel"] == "Joinery Co")
check("json: time", abs(r[0]["at"] - 1741082400) < 1, r[0]["at"])
check("json: no channel gives empty name and no id",
      H(json.dumps([{"header": "YouTube", "title": "Watched X", "titleUrl": "https://www.youtube.com/watch?v=EEEEEEEEEEE", "time": "2025-03-04T10:00:00Z"}]).encode())[0]["cid"] is None)

def block(vid, title, chan="Joinery Co", cid="UCaaaaaaaaaaaaaaaaaaaaaa", date="Mar 4, 2025, 10:00:00 AM GMT", header="YouTube", ad=False, link=True):
    a = f'<a href="https://www.youtube.com/watch?v={vid}">{title}</a>' if link else title
    ch = f'<br><a href="https://www.youtube.com/channel/{cid}">{chan}</a>' if chan else ""
    cap = ('<b>Details:</b><br>&emsp;From Google Ads<br>' if ad else '') + "<b>Products:</b><br>&emsp;YouTube<br>"
    return ('<div class="outer-cell mdl-cell mdl-cell--12-col mdl-shadow--2dp"><div class="mdl-grid"><div class="header-cell mdl-cell mdl-cell--12-col">'
            f'<p class="mdl-typography--title">{header}<br></p></div><div class="content-cell mdl-cell mdl-cell--6-col mdl-typography--body-1">'
            f'Watched&nbsp;{a}{ch}<br>{date}<br></div><div class="content-cell mdl-cell mdl-cell--6-col mdl-typography--body-1 mdl-typography--text-right"></div>'
            f'<div class="content-cell mdl-cell mdl-cell--12-col mdl-typography--caption">{cap}</div></div></div>')
def page(*blocks): return ("<html><body><div>" + "".join(blocks) + "</div></body></html>").encode()

hp = page(block("AAAAAAAAAAA", "Japanese joinery basics &amp; tools"),
          block("BBBBBBBBBBB", "An ad", ad=True),
          block("CCCCCCCCCCC", "A song", header="YouTube Music"),
          block("DDDDDDDDDDD", "https://www.youtube.com/watch?v=DDDDDDDDDDD", chan=""),
          block("x", "a video that has been removed", chan="", link=False))
r = H(hp)
check("html: English dates, ads, Music, url-titles and removed skipped", [e["vid"] for e in r] == ["AAAAAAAAAAA"], r)
check("html: title unescaped, channel, time", r[0]["title"] == "Japanese joinery basics & tools" and r[0]["channel"] == "Joinery Co"
      and r[0]["cid"] == "UCaaaaaaaaaaaaaaaaaaaaaa" and abs(r[0]["at"] - 1741082400) < 1, r)
r = H(page(block("AAAAAAAAAAA", "T", date="Mar 4, 2025, 1:30:15 PM GMT"), block("FFFFFFFFFFF", "U", date="Mar 4, 2025, 12:05:00 AM GMT")))
check("html: the narrow no-break space before PM is understood", abs(r[0]["at"] - (1741082400 + 12615)) < 1, r)
check("html: 12 AM is midnight, and file order is kept", abs(r[1]["at"] - (1741046400 + 300)) < 1 and [e["vid"] for e in r] == ["AAAAAAAAAAA", "FFFFFFFFFFF"], r)

def jv(i, title, time_=None):
    e = {"header": "YouTube", "title": title, "titleUrl": f"https://www.youtube.com/watch?v={i:011d}"}
    if time_ is not None: e["time"] = time_
    return e
names = ["Menuiserie japonaise", "Soudure à l'arc", "Le pain au levain", "Réparer une montre", "Les oiseaux de nuit"]
fr = [jv(i, f"A regardé {n}", f"2025-03-0{i + 1}T10:00:00Z") for i, n in enumerate(names)]
r = H(json.dumps(fr).encode())
check("translated: the same prefix on 80%+ of titles is taken off", [e["title"] for e in r] == names, [e["title"] for e in r])
fr2 = fr + [jv(8, "Sans préfixe du tout", "2025-02-01T10:00:00Z"), jv(9, "Autre chose entièrement", "2025-02-01T10:00:00Z")]
r = H(json.dumps(fr2).encode())
check("translated: below 80% nothing is taken off", r[0]["title"] == "A regardé Menuiserie japonaise", r[0]["title"])

yr = [jv(i, f"Watched v{i}", "3 mars 2023") for i in range(4)]
r = H(json.dumps(yr).encode()); lo, hi = 1672531200, 1704067200   # 2023-01-01 .. 2024-01-01 UTC
ats = [e["at"] for e in r]
check("translated: a date with only a year in it lands inside that year, file order kept",
      len(r) == 4 and all(lo <= a < hi for a in ats) and ats == sorted(ats, reverse=True) and len(set(ats)) == 4, ats)
nd = [jv(i, f"Watched v{i}") for i in range(5)]
r = H(json.dumps(nd).encode()); ats = [e["at"] for e in r]; now = time.time()
check("no date at all: spread over the last 3 years, newest first",
      len(r) == 5 and ats == sorted(ats, reverse=True) and len(set(ats)) == 5 and ats[0] <= now + 1 and now - ats[-1] <= 3.01 * 365.25 * 86400
      and now - ats[-1] > 2 * 365.25 * 86400, ats)
check("estimated times keep their date text: the year-only one, and '' with no date", [e["raw"] for e in H(json.dumps(yr).encode())] == ["3 mars 2023"] * 4
      and [e["raw"] for e in r] == [""] * 5)
check("an exact time has no date text", H(jbytes)[0]["raw"] is None and H(hp)[0]["raw"] is None)
CUR = time.gmtime().tm_year
cy = H(json.dumps([jv(i, f"Watched c{i}", f"3 janv. {CUR}") for i in range(6)]).encode()); now = time.time()
check("this year's estimated times never lie in the future", len(cy) == 6 and all(e["at"] <= now for e in cy) and all(time.gmtime(e["at"]).tm_year == CUR for e in cy), [e["at"] - now for e in cy])
for d_ in ("4 Mar 2025, 10:00:00 GMT", "4 Mar 2025, 10:00:00 AM GMT", "4 March 2025, 10:00:00 UTC", "04.03.2025, 10:00:00 MEZ",
           "04/03/2025, 10:00:00 CET", "2025-03-04 10:00:00 UTC", "4.3.2025 10:00:00", "Mar 4, 2025, 10:00:00 AM GMT"):
    e_ = H(page(block("AAAAAAAAAAA", "T", date=d_)))
    check(f"html: '{d_}' is an exact date", len(e_) == 1 and abs(e_[0]["at"] - 1741082400) < 1 and e_[0]["raw"] is None, e_)
e_ = H(page(block("AAAAAAAAAAA", "T", date="4 Mar 2025, 10:00:00 PM GMT"), block("BBBBBBBBBBB", "U", date="31.02.2025, 10:00:00")))
check("day-first with PM; an impossible numeric date is only a year", abs(e_[0]["at"] - (1741082400 + 12 * 3600)) < 1 and e_[1]["raw"] == "31.02.2025, 10:00:00"
      and time.gmtime(e_[1]["at"]).tm_year == 2025, e_)

def mkzip(files):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for n, d in files.items(): z.writestr(n, d)
    return b.getvalue()
z = mkzip({"Takeout/YouTube et YouTube Music/abonnements/abonnements.csv": "Channel Id,Channel Url,Channel Title\nUCaaaaaaaaaaaaaaaaaaaaaa,http://www.youtube.com/channel/UCaaaaaaaaaaaaaaaaaaaaaa,Joinery Co\n",
           "Takeout/YouTube et YouTube Music/historique/historique-des-vues.json": jbytes})
check("zip: found by content under translated names", [e["vid"] for e in H(z)] == ["AAAAAAAAAAA"])
z = mkzip({"Takeout/YouTube et YouTube Music/historique/historique-des-vues.html": hp})
check("zip: an HTML history is found too", [e["vid"] for e in H(z)] == ["AAAAAAAAAAA"])
check("zip without history: []", H(mkzip({"Takeout/YouTube/subscriptions/subscriptions.csv": "Channel Id,Channel Url,Channel Title\nUCa,http://x,Y\n"})) == [])
check("search history is not watch history", H(json.dumps([{"header": "YouTube", "title": "Searched for joinery", "titleUrl": "https://www.youtube.com/results?search_query=joinery", "time": "2025-03-04T10:00:00Z"}]).encode()) == [])
bad = json.dumps([jv(i, "Watched padding padding padding", "2025-03-04T10:00:00Z") for i in range(50)]).encode()
b = io.BytesIO()
with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as zf:
    zf.writestr("a/bad.json", bad); zf.writestr("b/good.json", jbytes)
zb = bytearray(b.getvalue()); off = 30 + len("a/bad.json")
for k in range(off + 4, off + 24): zb[k] ^= 0xFF
try: zipfile.ZipFile(io.BytesIO(bytes(zb))).read("a/bad.json"); damaged = False
except Exception: damaged = True
check("zip: a damaged member is skipped, the good one still read", damaged and [e["vid"] for e in H(bytes(zb))] == ["AAAAAAAAAAA"], [e["vid"] for e in H(bytes(zb))])
check("json: a non-string time does not crash", len(H(json.dumps([jv(1, "Watched T", 5), jv(2, "Watched U", {"a": 1})]).encode())) == 2)
check("json: absurdly nested input gives []", H(b"[" * 100000) == [])
check("garbage in, [] out", H(b"not a history") == [] and H(b"") == [] and H(b"PK\x03\x04junk") == [])
check("MAX_VIDEOS", tubetaste.MAX_VIDEOS == 20000)

# ---- weights, nearest-video scoring, grouping ----
import numpy as np
T = tubetaste
now = 1_800_000_000.0
rng = np.random.default_rng(7)
def unit(v): return (v / np.linalg.norm(v, axis=-1, keepdims=True)).astype(np.float32)
fam = unit(rng.normal(size=(4, 768)))
def near(f, n=1, noise=0.15): return unit(fam[f] + noise * rng.normal(size=(n, 768)) / np.sqrt(768) * 5)

check("fade: a year old counts half", abs(T.fade(now - 365*86400, now) - 0.5) < 1e-6)
check("fade: a future time does not exceed 1", T.fade(now + 86400, now) <= 1.0)
check("repeats add up, diminishing", T.history_weight([now]*4, now) == 3.0 and T.history_weight([now], now) == 1.0)
check("history_weight: uses the latest time, empty is 0", abs(T.history_weight([now - 365*86400, now - 800*86400], now) - 0.5 * 2) < 1e-6 and T.history_weight([], now) == 0.0)
M = lambda **k: T.mark_weight({**dict(rating=0, less=0, done=0, pos=0, len=600, watched=0, last=now), **k}, now)
check("finished counts +2", M(done=1, watched=600, pos=600) == 2)
check("past half counts +1", M(pos=400, watched=400) == 1)
check("below half and not stopped early: 0", M(pos=200, watched=200, last=now) == 0)
check("stopped in the first minute of a 10-min video, a day ago: -1", abs(M(watched=60, last=now-86400) + T.fade(now-86400, now)) < 1e-9)
check("stopped an hour ago: not yet counted (they may come back)", M(watched=60, last=now-3600) == 0)
check("stopped early but resumed past half: only +1, faded", abs(M(pos=400, watched=60, last=now-86400) - T.fade(now-86400, now)) < 1e-9)
check("a 3-minute video left early is not a signal", M(len=180, watched=10, last=now-86400) == 0)
check("like +3, not for me -3, less -2", M(rating=1) == 3 and M(rating=-1) == -3 and M(less=1) == -2)
check("marks fade with age", abs(M(rating=1, len=0, last=now-365*86400) - 1.5) < 1e-6)
check("unknown length and no last do not crash", M(len=0, watched=50, last=None) == 0 and M(len=0, rating=1, last=None) == 3)

P = np.vstack([near(0), near(1)]); wp = np.array([2.0, 2.0])
Nn = near(2); wn = np.array([-2.0])
E = np.vstack([near(0), near(3), near(2)])
s, best, bsim = T.near_score(E, P, wp, Nn, wn)
check("near: a candidate next to a liked video scores above one next to nothing", s[0] > s[1], str(s))
check("near: a candidate next to a stopped-early video scores below one next to nothing", s[2] < s[1], str(s))
sN, _, _ = T.near_score(E, P, wp, Nn[:0], wn[:0])
check("near: the negative term lowers the score of a candidate next to it", s[2] < sN[2] - 0.01 and s[1] == sN[1], str((s, sN)))
check("near: best index points at the liked video", best[0] == 0 and abs(bsim[0] - float(E[0] @ P[0])) < 1e-5, str((best, bsim)))
s0, b0, m0 = T.near_score(E, P[:0], wp[:0], Nn, wn)
check("near: no positives: -1, zero far from the negatives, and the negative still pulls down", list(b0) == [-1] * 3 and len(m0) == 3
      and s0[0] == 0 and s0[1] == 0 and s0[2] < -0.1, str(s0))
s0, b0, _ = T.near_score(E, P[:0], wp[:0], Nn[:0], wn[:0])
check("near: no positives and no negatives gives zeros", list(s0) == [0, 0, 0] and list(b0) == [-1] * 3)
Eb = unit(rng.normal(size=(600, 768))); Pb = unit(rng.normal(size=(50, 768)))
sb, bb, _ = T.near_score(Eb, Pb, np.ones(50), Nn[:0], wn[:0])
check("near: chunked over many rows, one score each", len(sb) == 600 and len(bb) == 600 and np.isfinite(sb).all())

check("choose_k: none under 30 videos, 10..20 above", T.choose_k(20) == 0 and T.choose_k(300) == 10 and T.choose_k(100000) == 20)
check("choose_k: never more than n // 8", T.choose_k(30) == 3 and T.choose_k(80) == 10)
X = np.vstack([near(0, 40), near(1, 40), near(2, 40)])
C, labels = T.kmeans(X, np.ones(120), 3)
check("kmeans finds 3 planted groups", sorted(np.bincount(labels)) == [40, 40, 40], str(np.bincount(labels)))
check("kmeans: unit centroids, one label per point", C.shape == (3, 768) and np.allclose(np.linalg.norm(C, axis=1), 1, atol=1e-4) and len(labels) == 120)
C2, l2 = T.kmeans(X, np.ones(120), 3)
check("kmeans: deterministic for a seed", np.array_equal(l2, labels))
Cs, ls = T.kmeans(X[:2], np.ones(2), 5)
check("kmeans: k above n gives each point its own centroid", Cs.shape[0] == 2 and sorted(ls) == [0, 1])
old = np.vstack([fam[0], fam[1]]); new = np.vstack([near(1, 1, 0.05), fam[3], near(0, 1, 0.05)])
check("carry_over keeps a close old group and drops a far one", T.carry_over(old, new) == [1, None, 0], str(T.carry_over(old, new)))
check("carry_over: empty old gives all None", T.carry_over(old[:0], new) == [None] * 3)
check("carry_over: each old used once", T.carry_over(old[:1], np.vstack([near(0, 1, 0.05), near(0, 1, 0.05)])).count(0) == 1)
Cn = np.vstack([fam[0], fam[1]])
mid = unit(fam[0] + fam[1]); En = np.vstack([fam[0], mid])
idx, sim, clear = T.nearest(En, Cn)
check("nearest: clear only with a margin over the second", list(clear) == [True, False] and idx[0] == 0, str((idx, sim, clear)))


# ---- import, learning, forgetting (tube.py: temporary database and users, fake vectors, jobs run inline) ----
import os, tempfile, hashlib, threading
tmp = tempfile.mkdtemp()
import users; users.USERS.update(partner="Robin", home="Home")   # (as inside Karu, the house assistant)
import tube
tube.DB = os.path.join(tmp, "tube.db"); tube._conn = None
tube.users.TOKEN_FILE, tube.users.FILE = os.path.join(tmp, "token"), os.path.join(tmp, "karu_users.json")
tube.users.thread = lambda fn, *a, **k: fn(*a)
from fastapi import FastAPI
from fastapi.testclient import TestClient
calls = []; boom = [None]
def fake_embed(texts, kind="search_document"):
    calls.append(len(texts))
    if boom[0] is not None and len(calls) == boom[0]: raise RuntimeError("ollama down")
    out = np.zeros((len(texts), 768), np.float32)
    for i, t in enumerate(texts):
        for w in t.lower().split(): out[i, int(hashlib.md5(w.encode()).hexdigest(), 16) % 768] += 1
    return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-6)
tube.embed = fake_embed
app = FastAPI(); app.include_router(tube.router)
who = ["owner"]
app.dependency_overrides[tube.member] = lambda: {"id": who[0], "name": who[0].title()}
cl = TestClient(app)
IMP = "/tube/v1/channels/import"
def hist_json(n, start=0, t0=1741082400):
    return json.dumps([{"header": "YouTube", "title": f"Watched video number {start + i}",
        "titleUrl": f"https://www.youtube.com/watch?v={start + i:011d}", "time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t0 - 60 * (start + i))),
        "subtitles": [{"name": "Chan", "url": "https://www.youtube.com/channel/UCaaaaaaaaaaaaaaaaaaaaaa"}]} for i in range(n)]).encode()
subs = "Channel ID,Channel URL,Channel title\nUCaaaaaaaaaaaaaaaaaaaaaa,u,One\nUCbbbbbbbbbbbbbbbbbbbbbb,u,Two\n"
Z = mkzip({"Takeout/YouTube/subscriptions/subscriptions.csv": subs, "Takeout/YouTube/history/watch-history.json": hist_json(5)})
nrows = lambda uid: tube.q("select count(*) n from history where uid=?", (uid,))[0]["n"]
nvec = lambda: tube.q("select count(*) n from hemb")[0]["n"]

check("learning is None before any job", tube.learning("owner") is None)
r = cl.post(IMP, content=Z)
check("import: channels and history both read", r.status_code == 200 and r.json()["found"] == 2 and r.json()["history"]["found"] == 5, r.text)
check("import: result carries added, videos and since", r.json()["added"] == 2 and r.json()["history"]["videos"] == 5 and r.json()["history"]["new"] == 5
      and abs(r.json()["history"]["since"] - (1741082400 - 240)) < 1, r.text)
lj = cl.get("/tube/v1/learning").json()
check("import: learning finished (fake vectors)", lj["stage"] == "ready" and lj["done"] == lj["total"] == 5 and lj["minutes_left"] == 0, lj)
check("import: every video has a vector", nvec() == 5)
check("import: the import's own response shows the learning", r.json()["learning"]["stage"] == "ready")
n0 = len(calls)
r = cl.post(IMP, content=Z)
check("import again: only new entries are added", r.json()["history"]["new"] == 0 and r.json()["history"]["videos"] == 5 and nrows("owner") == 5, r.text)
check("import again: nothing is embedded twice", len(calls) == n0)
before = len(tube.q("select * from follows where uid='owner'"))
r = cl.post(IMP, content=hist_json(3, start=100))
check("a history file on its own is accepted", r.status_code == 200 and r.json()["history"]["found"] == 3 and r.json()["found"] == 0, r.text)
check("a history file on its own follows no channels", len(tube.q("select * from follows where uid='owner'")) == before and r.json()["added"] == 0)
r = cl.post(IMP, content=subs.encode())
check("subscriptions.csv alone still works", r.status_code == 200 and r.json()["found"] == 2 and r.json()["history"] is None, r.text)
r = cl.post(IMP, content=b"nothing useful here")
check("a file with neither: 422 with the Takeout hint", r.status_code == 422 and "choose YouTube" in r.text and "history and subscriptions" in r.text, r.text)
check("a broken zip: 400", cl.post(IMP, content=b"PK\x03\x04junk").status_code == 400)

who[0] = "partner"
r = cl.post(IMP, content=hist_json(5))   # the same 5 videos as Alex's zip (at is the same too)
check("Robin's import doesn't land in Alex's history", nrows("owner") == 8 and nrows("partner") == 5 and r.json()["history"]["new"] == 5, r.text)
check("Robin's videos reuse the vectors Alex's already made", nvec() == 8 and cl.get("/tube/v1/learning").json()["stage"] == "ready")
who[0] = "owner"

# the cap, progress, pausing
who[0] = "big"
calls.clear()
big = hist_json(20050, start=1000)
r = cl.post(IMP, content=big)
check("over 20,000 distinct videos: only the newest 20,000 get vectors",
      nvec() == 8 + 20000 and sum(calls) == 20000 and max(calls) <= 32 and r.json()["history"]["videos"] == 20050, (nvec(), sum(calls)))
have = {r_["vid"] for r_ in tube.q("select vid from hemb")}
check("the 50 oldest are the ones left out", f"{1000 + 20049:011d}" not in have and f"{1000 + 19999:011d}" in have)
lj = cl.get("/tube/v1/learning").json()
check("the cap leaves 'ready', not an endless job", lj["stage"] == "ready" and lj["total"] == 20000, lj)
n0 = len(calls); tube.learn("big")
check("learn again: the left-out ones aren't retried", len(calls) == n0)
tube.forget_history("big")

who[0] = "pau"
calls.clear(); boom[0] = 2; seen = []
real = tube.embed
def spy(texts, kind="search_document"):
    out = real(texts, kind); seen.append(dict(tube.LEARN["pau"])); return out
tube.embed = spy
r = cl.post(IMP, content=hist_json(100, start=50000))
lj = cl.get("/tube/v1/learning").json()
check("embedding fails halfway: stage 'paused' with the first batch done", lj["stage"] == "paused" and lj["done"] == 32 and lj["total"] == 100 and lj["minutes_left"] == 1, lj)
check("a paused import still returns 200 and its learning", r.status_code == 200 and r.json()["learning"]["stage"] == "paused")
check("progress was visible during the job", seen and seen[0]["stage"] == "vectors" and seen[0]["total"] == 100)
boom[0] = None; tube.learn("pau")
lj = cl.get("/tube/v1/learning").json()
check("the rest is done on the next run", lj["stage"] == "ready" and lj["done"] == lj["total"] == 68, lj)
tube.embed = real

lock = tube._learn_lock("pau"); n0 = len(calls)
tube.x("delete from hemb where vid in (select vid from history where uid='pau' limit 1)")
lock.acquire()
try: tube.learn("pau")
finally: lock.release()
check("a second learn() while one runs returns at once", len(calls) == n0)
check("_loop's check sees the missing vector, and a running job", len(tube._missing("pau")) == 1)
tube.learn("pau")
check("learn fills it in when free", len(tube._missing("pau")) == 0)

# forget
who[0] = "owner"
shared = {r_["vid"] for r_ in tube.q("select vid from history where uid='partner'")}
only_alex = {r_["vid"] for r_ in tube.q("select vid from history where uid='owner'")} - shared
n = tube.forget_history("owner")
left = {r_["vid"] for r_ in tube.q("select vid from hemb")}
check("forget: history gone, count returned", n == 8 and nrows("owner") == 0 and nrows("partner") == 5, n)
check("forget: shared vectors kept for Robin, Alex's own dropped", shared <= left and not (only_alex & left))
who[0] = "partner"
check("DELETE /tube/v1/history returns removed", cl.delete("/tube/v1/history").json() == {"removed": 5} and nrows("partner") == 0)
check("Forget clears the learning state too", cl.get("/tube/v1/learning").json() is None)
who[0] = "nobody"
check("GET /tube/v1/learning is null when no job has run", cl.get("/tube/v1/learning").json() is None)


# fix round: the answer at once, Forget during a job, a re-import during a job
who[0] = "late"; jobs = []
tube.users.thread = lambda fn, *a, **k: jobs.append((fn, a))
r = cl.post(IMP, content=hist_json(40, start=70000)).json()
check("import with a job not yet running: stage, total and minutes are already there",
      r["learning"] and r["learning"]["stage"] == "vectors" and r["learning"]["total"] == 40 and r["learning"]["minutes_left"] > 0 and r["learning"]["done"] == 0, r)
entry = tube.LEARN["late"]
tube.users.thread = lambda fn, *a, **k: fn(*a)
for fn, a in jobs: fn(*a)
lj = cl.get("/tube/v1/learning").json()
check("the job then finishes, keeping the route's total (not reset to 0)", lj["stage"] == "ready" and lj["done"] == 40 and lj["total"] == 40 and tube.LEARN["late"] is entry, lj)

who[0] = "busy"
lk = tube._learn_lock("busy"); lk.acquire()
mine = tube.LEARN["busy"] = {"stage": "vectors", "done": 0, "total": 7, "at": time.time()}; jobs.clear()
tube.users.thread = lambda fn, *a, **k: jobs.append((fn, a))
r = cl.post(IMP, content=hist_json(10, start=95000)).json()
check("a running job's entry is left alone by an import, and no second job starts", tube.LEARN["busy"] is mine and not jobs and r["learning"]["total"] == 7, r)
tube.users.thread = lambda fn, *a, **k: fn(*a)
lk.release(); tube.LEARN["busy"] = mine
tube.learn("busy")
check("that job's entry still reaches 'ready' and the new rows have vectors", tube.LEARN["busy"]["stage"] == "ready" and not tube._missing("busy"), tube.LEARN["busy"])

who[0] = "fgt"; fired = []
real = tube.embed
def forgetting(texts, kind="search_document"):
    if not fired: fired.append(1); tube.forget_history("fgt")
    return real(texts, kind)
tube.embed = forgetting
cl.post(IMP, content=hist_json(40, start=80000))
tube.embed = real
orph = tube.q("select count(*) n from hemb where vid not in (select vid from history)")[0]["n"]
check("Forget during a job: no orphan vectors, no stale progress", orph == 0 and nrows("fgt") == 0 and tube.learning("fgt") is None, (orph, tube.learning("fgt")))

who[0] = "again"; fired = []
def adding(texts, kind="search_document"):
    if not fired: fired.append(1); tube.add_history("again", tubetaste.parse_history(hist_json(10, start=90000)))
    return real(texts, kind)
tube.embed = adding
cl.post(IMP, content=hist_json(40, start=85000))
tube.embed = real
lj = tube.learning("again")
check("a re-import during a job is learned by the same job", len(tube._missing("again")) == 0 and nrows("again") == 50 and lj["stage"] == "ready" and lj["total"] == 50, lj)


# fix round 3: a failure never leaves the uid's lock held
who[0] = "leak"; real_missing = tube._missing; once = [1]
def bad_missing(uid):
    if once: once.pop(); raise RuntimeError("sqlite")
    return real_missing(uid)
tube._missing = bad_missing
try: cl.post(IMP, content=hist_json(3, start=97000))
except RuntimeError: pass
tube._missing = real_missing
ok = tube._learn_lock("leak").acquire(False)
if ok: tube._learn_lock("leak").release()
check("the route's lock is freed when computing the estimate fails", ok)
real_x = tube.x; once = [1]
def bad_x(sql, args=()):
    if sql.startswith("delete from hemb") and once: once.pop(); raise RuntimeError("sqlite")
    return real_x(sql, args)
tube.x = bad_x
try: tube.learn("leak")
except RuntimeError: pass
tube.x = real_x
ok = tube._learn_lock("leak").acquire(False)
if ok: tube._learn_lock("leak").release()
check("the job's lock is freed when its cleanup fails", ok)


# ---- interests: grouping, names, levels, often-watched channels ----
import random
FAM = {"wood": "chisel dovetail plane lumber mortise tenon sawdust workbench joinery lathe veneer sanding".split(),
       "rocket": "rocket thrust orbit booster payload launch nozzle propellant staging telemetry capsule apogee".split(),
       "dog": "puppy leash obedience treats recall barking crate clicker fetch heel socialization kennel".split(),
       "cook": "ramen broth skillet whisk simmer sauce noodles garlic".split()}
CH = {f: "UC" + f[0] * 22 for f in FAM}
NAME = {"wood": "Wood Shop", "rocket": "Rocket Lab", "dog": "Good Dogs", "cook": "Noodle Bar"}
NOW = time.time()
def fam_of_title(t):
    c = {f: sum(w in t.lower().split() for w in ws) for f, ws in FAM.items()}
    return max(c, key=c.get)
def plant(uid, fam, n, start=0):
    es = []
    for i in range(start, start + n):
        t = " ".join(random.Random(f"{fam}{i}").sample(FAM[fam], 4))
        es.append({"vid": f"{fam[0]}{i:010d}", "at": NOW - 3600 * (i % 90 + 1) - 86400 * (i % 7), "title": t, "channel": NAME[fam], "cid": CH[fam]})
    return es
named, stages = [], []
def fake_brain(prompt, fmt=None, predict=300, background=False):
    ts = [l[2:] for l in prompt.splitlines() if l.startswith("- ")]
    named.append(ts); stages.append((tube.LEARN.get("owner") or {}).get("stage"))
    if mode[0] == "bad": return "not json at all"
    if mode[0] == "boom": raise RuntimeError("ollama down")
    if mode[0] == "strs": return json.dumps({"name": "Strs", "searches": "one big string"})
    if mode[0] == "long": return json.dumps({"name": "x" * 90, "searches": ["s" * 100, "b", 5]})
    f = fam_of_title(" ".join(ts))
    return json.dumps({"name": {"wood": "Woodworking", "rocket": "Rocketry", "dog": "Dog training", "cook": "Cooking"}[f],
                       "searches": {"wood": ["hand tool woodworking", "japanese joinery"], "rocket": ["model rocket launch"],
                                    "dog": ["puppy recall training"], "cook": ["ramen at home"]}[f]})
mode = ["ok"]; tube._brain = fake_brain
who[0] = "owner"
tube.follow("owner", "UCwwwwwwwwwwwwwwwwwwwwww", "Wood Shop"); tube.follow("owner", "UCrrrrrrrrrrrrrrrrrrrrrr", "Rocket Lab")
tube.follow("owner", "UCdddddddddddddddddddddd", "Good Dogs")
often_cid = CH["cook"]
tube.add_history("owner", plant("owner", "wood", 60) + plant("owner", "rocket", 60) + plant("owner", "dog", 60) + plant("owner", "cook", 7))
tube.learn("owner")
check("learn: grouping and naming stages, then ready", "naming" in stages and tube.learning("owner")["stage"] == "ready", (stages, tube.learning("owner")))
n = tube.build_interests("owner")
ints = tube.interests("owner")
check("planted families never mix in one interest", len(named) > 0 and all(len({fam_of_title(t) for t in ts}) == 1 for ts in named), named[:1])
check("each planted family has an interest, named", n >= 3 and n == len(ints) and {"Woodworking", "Rocketry", "Dog training"} <= {i["name"] for i in ints}, (n, ints))
check("an interest says how many videos and when last", all(i["videos"] >= 8 and i["last"] and i["level"] == "normal" for i in ints), ints)
nm = [i["name"].lower() for i in ints]
check("no two interests share a name", len(nm) == len(set(nm)), nm)
check("a group of 7 is dropped", "Cooking" not in {i["name"] for i in ints})
raw = tube.q("select * from interests where uid='owner' and name='Woodworking'")
check("searches and centroid are kept", json.loads(raw[0]["searches"]) == ["hand tool woodworking", "japanese joinery"] and len(tube._vec(raw[0]["emb"])) == 768
      and abs(float(np.linalg.norm(tube._vec(raw[0]["emb"]))) - 1) < 1e-3)
check("interests_at is recorded", abs(tube.prefs("owner")["interests_at"] - NOW) < 600)
wids = [r_["id"] for r_ in raw]; wid = wids[0]
r = cl.get("/tube/v1/interests").json()
check("GET /interests: list, learning, and that there is history", [i["id"] for i in r["interests"]] == [i["id"] for i in ints] and r["learning"]["stage"] == "ready" and r["history"] == 187, r["history"])
check("setting a level", all(cl.post("/tube/v1/interests", json={"id": w, "level": "off"}).json() == {"ok": True} for w in wids)
      and {i["level"] for i in tube.interests("owner") if i["name"] == "Woodworking"} == {"off"})
check("a bad level is refused", cl.post("/tube/v1/interests", json={"id": wid, "level": "loud"}).status_code == 400)
check("an unknown interest is refused", cl.post("/tube/v1/interests", json={"id": "nope", "level": "more"}).status_code == 404)
tube._ranked["owner"] = (0, [])
cl.post("/tube/v1/interests", json={"id": ints[0]["id"] if ints[0]["name"] != "Woodworking" else ints[-1]["id"], "level": "more"})
check("a level change clears the ranking cache", "owner" not in tube._ranked)
tube.x("update interests set level='normal' where uid='owner' and name!='Woodworking'")
before = {r_["id"] for r_ in tube.q("select id from interests where uid='owner'")}
named.clear()
tube.add_history("owner", plant("owner", "wood", 10, start=100)); tube.learn("owner")
after = tube.q("select id, name, level from interests where uid='owner'")
check("regrouping keeps id, name and the Off", {r_["id"] for r_ in after} == before and not named
      and {r_["level"] for r_ in after if r_["name"] == "Woodworking"} == {"off"}, [dict(r_) for r_ in after])
check("the Woodworking interest still counts its videos", sum(i["videos"] for i in tube.interests("owner") if i["name"] == "Woodworking") >= 60, tube.interests("owner"))
# a slider moved while the model is naming survives
mode[0] = "ok"
tube.x("delete from interests where uid='owner' and name='Rocketry'")
def slow_brain(prompt, **k):
    tube.x("update interests set level='less' where uid='owner' and name='Dog training'"); return fake_brain(prompt, **k)
tube._brain = slow_brain; tube.build_interests("owner"); tube._brain = fake_brain
check("a slider moved during naming isn't lost", {i["level"] for i in tube.interests("owner") if i["name"] == "Dog training"} == {"less"})
check("a family that vanished from the interests is formed again", "Rocketry" in {i["name"] for i in tube.interests("owner")})
nm = [i["name"].lower() for i in tube.interests("owner")]
check("still no two interests with one name after regrouping", len(nm) == len(set(nm)), nm)
for uid, old_ in (("ord1", "dog"), ("ord2", "rocket")):   # the same two families, each fresh in one and a year and a half old in the other
    es = plant(uid, "rocket", 40) + plant(uid, "dog", 40)
    tube.add_history(uid, [dict(e, at=e["at"] - 550 * 86400) if fam_of_title(e["title"]) == old_ else e for e in es]); tube.learn(uid)
check("sorted by weight times freshness: what is fresh comes first",
      [i["name"] for i in tube.interests("ord1")] == ["Rocketry", "Dog training"] and [i["name"] for i in tube.interests("ord2")] == ["Dog training", "Rocketry"],
      (tube.interests("ord1"), tube.interests("ord2")))

# often
oc = [o["cid"] for o in cl.get("/tube/v1/channels").json()["often"]]
check("often: the 7-video channel, not a followed one", oc == [often_cid], oc)
o = cl.get("/tube/v1/channels").json()["often"][0]
check("often: name, videos and when last", o["name"] == "Noodle Bar" and o["videos"] == 7 and o["last"] > 0, o)
check("often: stored in channels so the feed can be fetched", tube.q("select name from channels where cid=?", (often_cid,))[0]["name"] == "Noodle Bar")
got = []; real_rc = tube.refresh_channel; tube.refresh_channel = lambda cid, force_list=False: got.append(cid) or 0
real_sleep = tube.time.sleep; tube.time.sleep = lambda s: None
tube.refresh_due(); tube.refresh_due(uid="owner"); tube.refresh_due(uid="partner")
tube.refresh_channel = real_rc; tube.time.sleep = real_sleep
check("refresh_due covers often channels (all, or the uid's)", got.count(often_cid) == 2, got)
tube.build_often("owner")
check("(the channel is in often before it is blocked)", [o["cid"] for o in cl.get("/tube/v1/channels").json()["often"]] == [often_cid])
tube.save_prefs("owner", dict(tube.prefs("owner"), block_channels=[often_cid]))
check("often: blocked since it was built, it goes too", cl.get("/tube/v1/channels").json()["often"] == [])
check("often: a blocked channel is left out", tube.build_often("owner") == 0 and cl.get("/tube/v1/channels").json()["often"] == [])
tube.save_prefs("owner", dict(tube.prefs("owner"), block_channels=[]))
tube.build_often("owner"); tube.follow("owner", often_cid, "Noodle Bar")
check("often: followed since, it goes", cl.get("/tube/v1/channels").json()["often"] == [])
tube.unfollow("owner", often_cid)
tube.add_history("owner", [dict(e, vid=f"o{i:010d}", at=NOW - 3 * 365 * 86400 - i) for i, e in enumerate(plant("owner", "cook", 6, 500))])
check("often: needs 5 videos inside the last 2 years", tube.build_often("owner") == 1)
check("often: the table holds only this uid's", tube.q("select count(*) n from often where uid='partner'")[0]["n"] == 0)

# the other uid, a small history, the model failing, the limits on what it says
check("Alex's interests aren't Robin's", tube.interests("partner") == [] and tube.build_interests("partner") == 0)
who[0] = "partner"; check("GET /interests for someone with nothing", cl.get("/tube/v1/interests").json() == {"interests": [], "learning": None, "history": 0})
who[0] = "owner"
tube.add_history("tiny", plant("tiny", "dog", 20))
tube.learn("tiny")
check("under 30 videos: no interests", tube.build_interests("tiny") == 0 and tube.interests("tiny") == [])
mode[0] = "bad"; tube.add_history("fb", plant("fb", "dog", 40)); tube.learn("fb")
f = tube.interests("fb")
check("the model's answer is not JSON: the most common channel name, no searches",
      f and {i["name"] for i in f} == {"Good Dogs"} and {r_["searches"] for r_ in tube.q("select searches from interests where uid='fb'")} == {"[]"}, f)
fid = f[0]["id"]; mode[0] = "ok"; tube.build_interests("fb")
check("a carried interest the model failed to name is named again, same id",
      [i["name"] for i in tube.interests("fb") if i["id"] == fid] == ["Dog training"] and "puppy recall training" in tube.q("select searches from interests where uid='fb' and id=?", (fid,))[0]["searches"])
tube.x("delete from interests where uid='fb'"); mode[0] = "boom"; tube.build_interests("fb")
check("the model failing is the same", {i["name"] for i in tube.interests("fb")} == {"Good Dogs"})
tube.x("delete from interests where uid='fb'"); mode[0] = "long"; tube.build_interests("fb")
s_ = tube.q("select name, searches from interests where uid='fb' limit 1")[0]
check("name capped at 40, each search at 60, only strings", len(s_["name"]) == 40 and json.loads(s_["searches"]) == ["s" * 60, "b"], dict(s_))
mode[0] = "strs"; tube.x("delete from interests where uid='fb'"); tube.build_interests("fb")
check("searches that aren't a list are none", {r_["searches"] for r_ in tube.q("select searches from interests where uid='fb'")} == {"[]"})
mode[0] = "ok"

# a split piece rejoins its old interest; a different topic near an Off one doesn't
def centroids_of(uid):   # the new groups of a build, as carry_over sees them
    seen = []; real_co = tube.tubetaste.carry_over
    tube.tubetaste.carry_over = lambda o, n, **k: seen.append(np.array(n)) or real_co(o, n, **k)
    try: tube.build_interests(uid)
    finally: tube.tubetaste.carry_over = real_co
    tube.x("delete from interests where uid=?", (uid,))
    return seen[0]
def put_old(uid, id_, name, emb):
    tube.x("insert into interests(uid, id, name, searches, emb, videos, weight, last, level, kept, made) values(?, ?, ?, '[\"x\"]', ?, 30, 30, ?, 'off', 0, 1)",
           (uid, id_, name, emb.tobytes(), NOW))
mode[0] = "ok"
tube.add_history("pos", plant("pos", "rocket", 80)); tube.add_history("neg", plant("neg", "rocket", 80)); tube.learn("pos"); tube.learn("neg")
tube.x("delete from interests where uid in ('pos', 'neg')")
G = centroids_of("pos")
mix = None   # an old centroid carried (>= 0.87) by one new group and 0.81..0.84 alike to another
for i in range(len(G)):
    for j in range(len(G)):
        o = tube._unit(G[i] * 0.9 + G[j] * 0.2) if i != j else None
        if o is not None and o @ G[i] >= 0.87 and 0.81 <= o @ G[j] < 0.84 and all(o @ G[k] < 0.87 for k in range(len(G)) if k != i): mix = o
check("(a split to test: two new groups, one over 0.85 and one in 0.8..0.85 to the same old centroid)", mix is not None, len(G))
if mix is not None:
    put_old("pos", "poold", "Rocketry", mix); n0 = len(named)
    tube.build_interests("pos")
    rr = [dict(r_) for r_ in tube.q("select id, name, level, videos, kept from interests where uid='pos'")]
    check("a split piece rejoins: one row, the old id and name, still Off", len(rr) == 1 and rr[0]["id"] == "poold" and rr[0]["level"] == "off" and rr[0]["name"] == "Rocketry", rr)
    check("only the pieces under 0.8 were named again: the carried and the joined ones were not", len(named) - n0 == sum(mix @ g < 0.8 for g in G) < len(G) - 1, (len(named) - n0, [round(float(mix @ g), 2) for g in G]))
Gn = centroids_of("neg")
big = max(range(len(Gn)), key=lambda i: 0)   # any group will do: its neighbour is planted at 0.82
dg = tube._unit(fake_embed(["puppy leash obedience treats recall crate"])[0]); dg = tube._unit(dg - (dg @ Gn[big]) * Gn[big])
near_old = tube._unit(0.82 * Gn[big] + 0.572 * dg)
put_old("neg", "offold", "Old topic", near_old)
check("(the planted neighbour is 0.8..0.85 alike to a new group, and none is over 0.85)",
      0.8 <= near_old @ Gn[big] < 0.85 and all(near_old @ g < 0.85 for g in Gn), [round(float(near_old @ g), 3) for g in Gn])
tube.build_interests("neg")
rows_ = {r_["name"]: dict(r_) for r_ in tube.q("select id, name, level, kept from interests where uid='neg'")}
check("a different topic near an Off interest stays its own, level normal; the Off one is kept",
      rows_.get("Rocketry", {}).get("level") == "normal" and rows_["Rocketry"]["id"] != "offold" and rows_.get("Old topic", {}).get("kept") == 1
      and rows_["Old topic"]["level"] == "off", rows_)

# Forget while the model is naming leaves nothing behind
for via in ("learn", "build"):
    uid = "frg" + via; tube.add_history(uid, plant(uid, "dog", 40) + plant(uid, "cook", 6))
    def forgetting_brain(prompt, **k):
        tube.forget_history(uid); return fake_brain(prompt, **k)
    tube._brain = forgetting_brain
    if via == "learn": tube.learn(uid)
    else:
        tube.add_history(uid, []); tube.build_interests(uid); tube.build_often(uid)
    tube._brain = fake_brain
    check(f"forget during naming ({via}): no interests, no often, nothing written back",
          tube.interests(uid) == [] and tube.q("select count(*) n from often where uid=?", (uid,))[0]["n"] == 0 and tube.learning(uid) is None)

# an Off interest that no longer forms a group is kept (and last)
tube.x("delete from history where uid='owner' and vid like 'w%'")
tube.build_interests("owner")
ks = tube.q("select name, level, kept from interests where uid='owner' order by kept")
ii = tube.interests("owner")
check("an Off interest that no longer forms a group is kept, marked, and listed last",
      any(r_["name"] == "Woodworking" and r_["kept"] == 1 and r_["level"] == "off" for r_ in ks) and ii[-1]["name"] == "Woodworking"
      and {"Rocketry", "Dog training"} <= {i["name"] for i in ii}, [dict(r_) for r_ in ks])
tube.x("delete from history where uid='owner' and (vid like 'r%' or vid like 'd%')")
n_ = tube.build_interests("owner")
check("fewer than 30 videos: the others go, the Off one stays", n_ == 0 and {i["name"] for i in tube.interests("owner")} == {"Woodworking"}, (n_, tube.interests("owner")))

# the weekly regroup, at night, for people with history
nightt = 1767225600 + 3600 * 0       # 2025-12-31 00:00 UTC = 04:00 Baku
tube.save_prefs("tiny", dict(tube.prefs("tiny"), interests_at=nightt - 8 * 86400))
check("regroup is due: a week old, at night, with history", tube._regroup_due("tiny", nightt))
check("regroup is not due by day", not tube._regroup_due("tiny", nightt + 12 * 3600))
tube.save_prefs("tiny", dict(tube.prefs("tiny"), interests_at=nightt - 2 * 86400))
check("regroup is not due within the week", not tube._regroup_due("tiny", nightt))
check("regroup is not due with no history", not tube._regroup_due("nobody", nightt))

# forget clears interests and often too
who[0] = "owner"; tube.add_history("owner", plant("owner", "cook", 7, 900)); tube.build_often("owner")
check("(there is something to forget)", tube.q("select count(*) n from often where uid='owner'")[0]["n"] == 1 and len(tube.interests("owner")) >= 1)
tube.x("insert into interests(uid, id, name, searches, emb, videos, weight, last, made) values('partner', 'z', 'Mine', '[]', x'00', 9, 1, 1, 1)")
cl.delete("/tube/v1/history")
check("forget clears interests and often too", tube.interests("owner") == [] and tube.q("select count(*) n from often where uid='owner'")[0]["n"] == 0
      and [i["name"] for i in tube.interests("partner")] == ["Mine"])

# ---- the picks: the past videos each candidate is most like, the interests' sliders, "Because you watch" rows, discovery ----
import datetime
asked_q = []; real_search, real_st = tube.search, tube.shorts_tab
tube.search = lambda query, n=20, uid=None: asked_q.append(query) or []
tube.shorts_tab = lambda cid, n=15: []
brain_asked = []
def picks_brain(prompt, **k):
    if "Suggest" in prompt: brain_asked.append(prompt)
    return fake_brain(prompt, **k)
tube._brain = picks_brain; mode[0] = "ok"
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
U = "pk"; who[0] = U
d0 = datetime.datetime.now(tube.TZ).replace(day=1, hour=1, minute=30, second=0, microsecond=0)   # 01:30 on the 1st in Baku: the day before in UTC
LAT, LONG = d0.timestamp(), "Restoring a rusty old hand plane with chisel and lumber, the slow way, from start to finish"
tube.add_history(U, plant(U, "wood", 60) + plant(U, "rocket", 60) + plant(U, "dog", 60) + plant(U, "cook", 7)
                 + [{"vid": "AAAAAAAAAAA", "at": NOW - 86400, "title": "Japanese joinery basics", "channel": "Joinery Co", "cid": "UCaaaaaaaaaaaaaaaaaaaaaa"}]
                 + [{"vid": "Lplane00001", "at": LAT + 60 * k, "title": LONG, "channel": "Wood Shop", "cid": CH["wood"]} for k in range(4)])
tube.learn(U)
IID = {i["name"]: i["id"] for i in tube.interests(U)}
check("(the picks' profile has its interests and often channels)", {"Woodworking", "Rocketry", "Dog training"} <= set(IID)
      and CH["cook"] in {r_["cid"] for r_ in tube.q("select cid from often where uid=?", (U,))}, (IID, tube.q("select cid from often where uid=?", (U,))))
def cand(vid, title, channel, cid, found=True, published=None, short=0, uid=U):
    e = fake_embed([f"{title}. {channel}"])[0]
    tube.x("""insert or replace into videos(vid, cid, channel, title, descr, published, duration, views, short, live, seen, emb)
              values(?, ?, ?, ?, '', ?, ?, 50000, ?, 0, ?, ?)""", (vid, cid, channel, title, published or NOW - 2 * 86400, 30 if short else 900, short, NOW, e.tobytes()))
    if found: tube.x("insert or replace into found(uid, vid, query, at) values(?, ?, 'q', ?)", (uid, vid, NOW))
    tube._stale(uid)
    return vid
cand("capasta0001", "Pasta at home", "Pasta Place", "UC" + "p" * 22)   # first: a tie would put it on top
FC = {f: [cand(f"c{f[0]}{c}{i:08d}", " ".join(random.Random(f"c{f}{c}{i}").sample(FAM[f], 5)), NAME[f], "UC" + f[0] * 21 + str(c))
          for c in range(3) for i in range(8)] for f in ("wood", "rocket", "dog")}
cand("cjig0000001", "New joinery jig " + plant(U, "wood", 1)[0]["title"], "Wood Shop", "UC" + "w" * 21 + "9")   # much like a video watched
cand("cplane00001", LONG, "Wood Shop", "UC" + "w" * 21 + "8")
cand("AAAAAAAAAAA", "Japanese joinery basics", "Joinery Co", "UCaaaaaaaaaaaaaaaaaaaaaa")
cand("ocook000001", "Kitchen tour of the week", "Noodle Bar", CH["cook"], found=False, published=NOW - 86400)
ids = lambda vs: [v["vid"] for v in vs]
def rank(prefix, vs=None):
    vs = vs if vs is not None else tube.ranked(U)
    return next((i for i, v in enumerate(vs) if v["title"].startswith(prefix)), 10 ** 6)
whys = lambda prefix: [v["why"] for v in tube.ranked(U) if v["title"].startswith(prefix)]
score = lambda: {v["vid"]: v["score"] for v in tube.ranked(U)}

vs = tube.ranked(U)
check("a new woodworking video ranks above a new cooking one", rank("New joinery jig", vs) < rank("Pasta at home", vs), (rank("New joinery jig", vs), rank("Pasta at home", vs)))
check("its why names what it's like", any(w.startswith("Like “") or w.startswith("Because you watch") for w in whys("New joinery jig")), whys("New joinery jig"))
check("a video already watched on YouTube isn't suggested", "AAAAAAAAAAA" not in ids(vs))
want = f"Like “{LONG[:59].rstrip()}…”, watched in {MONTHS[d0.month - 1]} {d0.year}"
check("the why: the past video's title cut at 60, the month it was watched in Baku", whys(LONG[:20]) == [want], (whys(LONG[:20]), want))
check("(the planted woodworking videos are clearly nearest Woodworking, the rockets Rocketry)",
      all(v.get("interest") == IID["Woodworking"] for v in vs if v["vid"] in FC["wood"]) and all(v.get("interest") == IID["Rocketry"] for v in vs if v["vid"] in FC["rocket"])
      and len([v for v in vs if v["vid"] in FC["wood"] + FC["rocket"]]) == 48, [(v["vid"], v.get("interest")) for v in vs if v["vid"] in FC["wood"]][:5])
check("an interest's why: Because you watch", any(v["why"] == "Because you watch Rocketry" for v in vs if v["vid"] in FC["rocket"]), [v["why"] for v in vs if v["vid"] in FC["rocket"]][:5])
o = next((v for v in vs if v["vid"] == "ocook000001"), None)
check("often channel's video is a candidate with its why", o is not None and o["kind"] == "mine" and o["why"] == "You often watch Noodle Bar", o)
fol = dict(o or {}); tube.follow(U, CH["cook"], "Noodle Bar")
o2 = next((v for v in tube.ranked(U) if v["vid"] == "ocook000001"), {})
check("an often channel counts a little less than a followed one", o and abs(o2.get("score", 0) - fol["score"] - 0.03) < 1e-3 and o2["why"].startswith("New from"), (fol.get("score"), o2.get("score")))
tube.unfollow(U, CH["cook"])
cand("kfin0000001", "ramen broth skillet whisk simmer", "Ramen Hut", "UC" + "k" * 22, found=False); tube.mark(U, "kfin0000001", done=1, last=NOW - 3600)
cand("kcand000001", "ramen broth skillet whisk simmer", "Ramen Hut", "UC" + "k" * 21 + "1")
check("a video finished in Karu-tube: 'Like …, which you finished'", whys("ramen broth") == ["Like “ramen broth skillet whisk simmer”, which you finished"], whys("ramen broth"))
cand("klik0000001", "noodles garlic sauce simmer broth", "Ramen Hut", "UC" + "k" * 21 + "2"); tube.mark(U, "klik0000001", rating=1, last=NOW - 3600)
cand("klikcand001", "noodles garlic sauce simmer broth", "Ramen Hut", "UC" + "k" * 21 + "3")
cand("khalf000001", "skillet sauce garlic ramen whisk", "Ramen Hut", "UC" + "k" * 21 + "4", found=False); tube.mark(U, "khalf000001", pos=400, len=600, watched=400, last=NOW - 3600)
cand("khalfcand01", "skillet sauce garlic ramen whisk", "Ramen Hut", "UC" + "k" * 21 + "5")
wv = lambda vid: next((v["why"] for v in tube.ranked(U) if v["vid"] == vid), None)
check("liked in Karu-tube, not finished: 'which you liked'", wv("klikcand001") == "Like “noodles garlic sauce simmer broth”, which you liked", wv("klikcand001"))
check("watched past half in Karu-tube: 'which you watched'", wv("khalfcand01") == "Like “skillet sauce garlic ramen whisk”, which you watched", wv("khalfcand01"))
def without(vid):   # vid's ranked score with its own row taken out of the taste by hand
    T = tube._taste(U); T2 = dict(T)
    for key, cols in (("pi", ("P", "wp", "pt", "pat", "psrc", "pdid")), ("ni", ("N", "wn"))):
        j = T[key].get(vid)
        if j is None: continue
        for c in cols: T2[c] = np.delete(T[c], j, 0) if isinstance(T[c], np.ndarray) else T[c][:j] + T[c][j + 1:]
        T2[key] = {v: k - (k > j) for v, k in T[key].items() if v != vid}
    tube._ranked.pop(U, None); tube._tastes[U] = (time.time(), T2)
    sc = next(v["score"] for v in tube.ranked(U) if v["vid"] == vid)
    tube._stale(U); return sc
sl = next(v["score"] for v in tube.ranked(U) if v["vid"] == "klik0000001")
check("a liked, unfinished candidate isn't like itself: no why naming it, the score it has without its own row",
      "klik0000001" in tube._taste(U)["pi"] and "noodles garlic" not in wv("klik0000001") and abs(sl - without("klik0000001")) < 1e-6, (wv("klik0000001"), sl))

dog0 = cand("cdstop00001", "puppy leash obedience treats recall", "Good Dogs", "UC" + "d" * 21 + "7")
NEAR = [cand(f"cdnear0000{k}", f"puppy leash obedience treats {w} recall", "Good Dogs", "UC" + "d" * 21 + str(k)) for k, w in enumerate(("crate", "kennel", "heel"))]
s0 = score()
tube.mark(U, dog0, len=600, watched=60, pos=60, last=NOW - 86400)
s1 = score()
e0 = tube._vec(tube.q("select emb from videos where vid=?", (dog0,))[0]["emb"])
close = [v for v in FC["dog"] + NEAR if float(tube._vec(tube.q("select emb from videos where vid=?", (v,))[0]["emb"]) @ e0) > 0.6]
check("stopped early on a dog-training video a day ago: other dog-training videos go down",
      set(NEAR) <= set(close) and all(s1[v] < s0[v] - 0.05 for v in close) and all(abs(s1[v] - s0[v]) < 1e-3 for v in FC["dog"] + FC["rocket"] if v not in close),
      [(round(s0[v], 3), round(s1[v], 3)) for v in close])
check("the stopped-early video isn't pulled down by itself", "cdstop00001" in tube._taste(U)["ni"] and abs(s1[dog0] - without(dog0)) < 1e-6, (s1[dog0], without(dog0)))
check("sliders scale only what pulls up", [round(tube._slider(h_, l_), 6) for h_, l_ in ((0.2, "more"), (-0.2, "more"), (0.2, "less"), (-0.2, "less"), (-0.2, "normal"))]
      == [0.4, -0.1, 0.0, -0.3, -0.2])
cl.post("/tube/v1/interests", json={"id": IID["Dog training"], "level": "less"})
s2 = score()
check("dog training Less: its videos go down, and no 'Because you watch' for it",
      all(s2[v] < s1[v] for v in FC["dog"][1:]) and not any(v["why"] == "Because you watch Dog training" for v in tube.ranked(U)))
cl.post("/tube/v1/interests", json={"id": IID["Dog training"], "level": "normal"})

cl.post("/tube/v1/interests", json={"id": IID["Woodworking"], "level": "off"})
vs = tube.ranked(U)
check("woodworking Off: woodworking videos leave", not set(FC["wood"] + ["cjig0000001"]) & set(ids(vs)) and set(FC["rocket"]) <= set(ids(vs)) and "capasta0001" in ids(vs))
r0 = {v: i for i, v in enumerate(ids(vs))}; s0 = score()
cl.post("/tube/v1/interests", json={"id": IID["Rocketry"], "level": "more"})
vs = tube.ranked(U); r1 = {v: i for i, v in enumerate(ids(vs))}; s1 = score()
check("rockets More: rockets videos rise and get the More why",
      all(s1[v] > s0[v] for v in FC["rocket"]) and sum(r1[v] for v in FC["rocket"]) < sum(r0[v] for v in FC["rocket"])
      and all(v["why"] == "More Rocketry, as you asked" for v in vs if v["vid"] in FC["rocket"]), [v["why"] for v in vs if v["vid"] in FC["rocket"]][:4])

# Shorts
SW = [cand(f"sw{i:09d}", "short " + " ".join(random.Random(f"sw{i}").sample(FAM["wood"], 4)), "Wood Shop", "UC" + "w" * 20 + "s" + str(i), short=1) for i in range(6)]
SD = [cand(f"sd{i:09d}", "short " + " ".join(random.Random(f"sd{i}").sample(FAM["dog"], 4)), "Good Dogs", "UC" + "d" * 20 + "s" + str(i), short=1) for i in range(6)]
cand("d0000000001", "short puppy leash obedience treats", "Good Dogs", "UC" + "d" * 21 + "5", short=1)
SX = [cand(f"sa{i:09d}", "short " + " ".join(random.Random(f"sx{i}").sample("gambit rook bishop endgame castling pawn checkmate".split(), 4)), "Board Club", "UC" + "x" * 20 + "s" + str(i), short=1) for i in range(6)]
asked_q.clear(); real_rnd = tube.random.random; tube.random.random = lambda: 0.5   # (no jitter: the order is the score's)
sh = [c["id"] for c in tube.shorts(U, 30)]
tube.random.random = real_rnd
check("Shorts like what they watch come before ones like nothing they watch", max(sh.index(v) for v in SD) < min(sh.index(v) for v in SX), sh)
check("Shorts: an Off interest's Shorts leave", not set(SW) & set(sh) and set(SD) <= set(sh), sh)
check("Shorts: one already watched on YouTube isn't suggested", "d0000000001" not in sh)
check("Shorts discovery searches the leading interests' names, never an Off one",
      {"Rocketry", "Dog training"} <= set(asked_q) and "Woodworking" not in asked_q, asked_q)

# Home (three more interests, so that which ones get a row matters)
MEMBERS = {IID["Rocketry"]: FC["rocket"], IID["Dog training"]: FC["dog"] + NEAR + [dog0]}
for f, ws in {"bird": "sparrow finch heron warbler binoculars nest plumage migration feeder owl", "chess": "gambit rook bishop endgame castling pawn checkmate opening knight blitz",
              "bike": "derailleur saddle cadence sprocket spokes pedal chainring gravel helmet tubeless"}.items():
    ts = [(f"x{f[:2]}{c}{i:07d}", " ".join(random.Random(f"x{f}{c}{i}").sample(ws.split(), 5)), "UC" + f[0] * 20 + "x" + str(c)) for c in range(3) for i in range(6)]
    for vid, t, cid in ts: cand(vid, t, f.title() + " Club", cid)
    tube.x("insert into interests(uid, id, name, searches, emb, videos, weight, last, level, kept, made) values(?, ?, ?, '[]', ?, 20, 5, ?, 'normal', 0, ?)",
           (U, "x" + f, f.title(), tube._unit(fake_embed([f"{t}. {f.title()} Club" for _, t, _ in ts]).sum(axis=0)).tobytes(), NOW, NOW))
    IID[f.title()] = "x" + f; MEMBERS["x" + f] = [v for v, _, _ in ts]
tube._stale(U)
tube.save_prefs(U, dict(tube.prefs(U), shorts_at=time.time()))
h = tube.home(U); sids = [s["id"] for s in h["shelves"]]
irows = [s for s in h["shelves"] if s["id"].startswith("i:")]
fy = {c["id"] for s in h["shelves"] if s["id"] == "foryou" for c in s["videos"]} | {h["hero"]["id"]}
iname = {v: k for k, v in IID.items()}
check("Home: 'Because you watch …' rows, at most 3, none for Off",
      len(irows) == 3 and all(s["title"] == "Because you watch " + iname[s["id"][2:]] for s in irows) and "i:" + IID["Woodworking"] not in sids
      and {s["id"][2:] for s in irows} <= set(MEMBERS), [(s["id"], s["title"], len(s["videos"])) for s in irows])
check("Home rows: 3 to 16 videos of that interest, none already in For you, after Shorts",
      all(3 <= len(s["videos"]) <= 16 and not {c["id"] for c in s["videos"]} & fy for s in irows)
      and all(c["id"] in MEMBERS.get(s["id"][2:], ()) for s in irows for c in s["videos"])
      and irows and "shorts" in sids and sids.index(irows[0]["id"]) == sids.index("shorts") + 1 and max(sids.index(s["id"]) for s in irows) < sids.index("new"), sids)
check("an often-watched channel's video isn't 'New from your channels'", "ocook000001" in {c["id"] for s in h["shelves"] for c in s["videos"]}
      and "ocook000001" not in {c["id"] for s in h["shelves"] if s["id"] == "latest" for c in s["videos"]})
tube._stale(U)
h2 = tube.home(U)
check("Home rows are the same twice in a day", [(s["id"], [c["id"] for c in s["videos"]]) for s in h2["shelves"] if s["id"].startswith("i:")]
      == [(s["id"], [c["id"] for c in s["videos"]]) for s in irows])
# pull to refresh: other picks each pull, the same scores; a plain load keeps its order; a channel check at most every 10 minutes
real_refresh, checks = tube.refresh_due, []
tube.refresh_due = lambda max_n=60, uid=None: checks.append(uid) or 0
tube._shown.pop(U, None); tube._pulled.pop(U, None)
fy_of = lambda h_: [h_["hero"]["id"]] + [c["id"] for s in h_["shelves"] if s["id"] == "foryou" for c in s["videos"]]
p0 = fy_of(tube.home(U)); p0b = fy_of(tube.home(U))
p1 = fy_of(tube.home(U, fresh=True)); p2 = fy_of(tube.home(U, fresh=True))
check("a plain Home load is the same twice", p0 == p0b, (p0[:5], p0b[:5]))
check("a pull to refresh brings a different hero and mostly other For you videos",
      p1[0] != p0[0] and len(set(p1) - set(p0)) >= len(p1) // 2 and p2[0] not in (p0[0], p1[0]), (p0[:4], p1[:4], p2[:4]))
check("a pull starts one channel check, not another within 10 minutes", checks == [U], checks)
tube._shown[U] = (time.time() - tube.SHOWN_S - 1, tube._shown[U][1])
check("after 6 hours Home forgets what it showed", fy_of(tube.home(U)) == p0, fy_of(tube.home(U))[:4])
check("the route takes ?fresh=1", cl.get("/tube/v1/home?fresh=1").status_code == 200)
tube.refresh_due = real_refresh; tube._shown.pop(U, None); tube._stale(U)
real_today, days = tube._today, set()
for d in range(12):
    tube._today = lambda t=None, d=d: f"2030-01-{d + 1:02d}"
    days.add(tuple(s["id"] for s in tube.home(U)["shelves"] if s["id"].startswith("i:")))
tube._today = real_today
check("Home rows rotate among the leading interests from day to day", len({frozenset(r_) for r_ in days}) > 1 and all(len(r_) == 3 for r_ in days), days)
cl.post("/tube/v1/interests", json={"id": IID["Dog training"], "level": "less"}); days = set()
for d in range(12):
    tube._today = lambda t=None, d=d: f"2030-01-{d + 1:02d}"
    days.add(tuple(s["id"] for s in tube.home(U)["shelves"] if s["id"].startswith("i:")))
tube._today = real_today
check("no Home row for a Less interest either", days and not any("i:" + IID["Dog training"] in r_ for r_ in days), days)
cl.post("/tube/v1/interests", json={"id": IID["Dog training"], "level": "normal"})

# discovery
tube.x("update interests set searches=? where uid=? and id=?", (json.dumps([f"rocket search {i}" for i in range(5)]), U, IID["Rocketry"]))
tube.x("update interests set searches=? where uid=? and id=?", (json.dumps([f"dog search {i}" for i in range(5)]), U, IID["Dog training"]))
wd = tube.q("select weight from interests where uid=? and id=?", (U, IID["Dog training"]))[0]["weight"]
tube.x("update interests set weight=? where uid=? and id=?", (0.7 * wd, U, IID["Rocketry"]))   # less watched than dog training, but More
tube.save_prefs(U, dict(tube.prefs(U), adventurous=2, queries_at=0, steer=[{"id": "s1", "text": "more bird songs", "more": ["bird songs"], "less": []}]))
asked_q.clear(); brain_asked.clear()
tube.discover(U)
check("adventurous under 4: only what was asked for, no interest searches, no model", asked_q == ["bird songs"] and not brain_asked, asked_q)
tube.save_prefs(U, dict(tube.prefs(U), adventurous=5))
asked_q.clear(); tube.discover(U)
allowed = set(sum((json.loads(r_["searches"]) for r_ in tube.q("select searches from interests where uid=? and level!='off'", (U,))), []))
offs = set(sum((json.loads(r_["searches"]) for r_ in tube.q("select searches from interests where uid=? and level='off'", (U,))), []))
check("discovery searches come from the interests (a of them), Off ones never", "bird songs" in asked_q and set(asked_q) - {"bird songs"} <= allowed
      and not offs & set(asked_q) and len(asked_q) == 1 + 5 and not brain_asked, asked_q)
nr, nd = sum(s.startswith("rocket") for s in asked_q), sum(s.startswith("dog") for s in asked_q)
check("shared out by weight and slider: More gets more", nr > nd >= 1, (nr, nd))
pos_ = set()
for _ in range(8):
    asked_q.clear(); tube.discover(U); pos_.add(asked_q.index("bird songs"))
check("what was asked for is shuffled in with them, as before", len(pos_) > 1, pos_)
tube.save_prefs(U, dict(tube.prefs(U), steer=[{"id": "s2", "text": "more a b c", "more": ["topic a", "topic b", "topic c"], "less": []}]))
asked_q.clear(); tube.discover_shorts(U)
check("Shorts discovery: at most 5 topics", len(asked_q) == 5 and {"topic a", "topic b", "topic c"} <= set(asked_q), asked_q)
tube.save_prefs(U, dict(tube.prefs(U), steer=[]))
V = "plain2"
for i, v in enumerate(FC["rocket"][:3]): tube.mark(V, v, done=1, last=NOW - i)
tube.save_prefs(V, dict(tube.prefs(V), adventurous=5)); asked_q.clear(); brain_asked.clear()
tube.discover(V)
check("without interests, discovery is as before (the model's searches)", brain_asked and "model rocket launch" in asked_q, asked_q)

# an empty profile, and another profile's history
E0 = "plain"
check("an empty profile: nothing to rank, Home and Shorts still work", tube.ranked(E0) == [] and [x["kind"] for x in tube.home(E0)["shelves"]] == ["music-setup"] and tube.shorts(E0) == [])
for v in FC["rocket"][:4] + FC["wood"][:4]: tube.x("insert or replace into found(uid, vid, query, at) values(?, ?, 'q', ?)", (E0, v, NOW))
ve = tube.ranked(E0)
check("no history, no marks: the found videos come up as something new, no interests",
      len(ve) == 8 and all(v["why"] == "Something new: q" and "interest" not in v for v in ve) and not [s for s in tube.home(E0)["shelves"] if s["id"].startswith("i:")], [v["why"] for v in ve])
check("Alex's Off doesn't reach another profile", set(FC["wood"][:4]) <= set(ids(ve)))

# ---- final review fixes ----
tube.users.thread = lambda fn, *a, **k: fn(*a)
# 1. estimated dates: a re-import of a non-English HTML adds only what is new; no time in the future; the why says the year
who[0] = "fr"; CUR = time.gmtime().tm_year
FR = [block(f"F{i:010d}", f"Vidéo française numéro {i} gambit", date=f"{1 + i % 28} mars 2023, 10:00:00 CET") for i in range(100)]
NOWY = [block(f"N{i:010d}", f"Nouvelle vidéo {i}", date=f"{1 + i % 5} janv. {CUR}, 08:00:00 CET") for i in range(5)]   # this year
NEWER = [block(f"M{i:010d}", f"Vidéo d'avril {i}", date=f"{2 + i % 20} avril 2023, 09:00:00 CEST") for i in range(10)]   # the same year as the rest
r1 = cl.post(IMP, content=page(*NOWY, *FR)).json()
r2 = cl.post(IMP, content=page(*NOWY, *NEWER, *FR)).json()
check("re-import of a non-English HTML with 10 newer entries (same year) adds exactly 10", r1["history"]["new"] == 105 and r2["history"]["new"] == 10 and nrows("fr") == 115, (r1["history"], r2["history"]))
r3 = cl.post(IMP, content=page(*NOWY, *NEWER, *FR)).json()
check("the same file again adds nothing", r3["history"]["new"] == 0 and nrows("fr") == 115, r3["history"])
check("no watch time in the future", tube.q("select max(at) m from history where uid='fr'")[0]["m"] <= time.time())
Tf = tube._taste("fr")
like_of = lambda T_, vid: tube._like(T_, T_["pi"][vid])
check("the why for an estimated positive names only the year", like_of(Tf, f"F{5:010d}") == "Like “Vidéo française numéro 5 gambit”, watched in 2023"
      and like_of(Tf, f"N{0:010d}") == f"Like “Nouvelle vidéo 0”, watched in {CUR}", (like_of(Tf, f"F{5:010d}"), like_of(Tf, f"N{0:010d}")))
tube.add_history("fr", tubetaste.parse_history(json.dumps([jv(77, "Watched Sans date du tout")]).encode())); tube.learn("fr"); tube._stale("fr")
Tf = tube._taste("fr")
check("…and for one with no date at all, no time", like_of(Tf, f"{77:011d}") == "Like “Sans date du tout”, which you watched on YouTube", like_of(Tf, f"{77:011d}"))
tube.add_history("fr", [{"vid": f"F{5:010d}", "at": NOW - 86400, "title": "Vidéo française numéro 5 gambit", "channel": "Joinery Co", "cid": None, "raw": None}]); tube._stale("fr")
check("…but a later exact watch of it says its month", like_of(tube._taste("fr"), f"F{5:010d}").endswith(datetime.datetime.fromtimestamp(NOW - 86400, tube.TZ).strftime(" %Y"))
      and "2023" not in like_of(tube._taste("fr"), f"F{5:010d}"), like_of(tube._taste("fr"), f"F{5:010d}"))
cols = [r_["name"] for r_ in tube.q("pragma table_info(history)")]
idx = [dict(r_) for r_ in tube.q("pragma index_list(history)")]
check("history has a raw column and a partial unique index on (uid, vid, raw)", "raw" in cols and any(i_["name"] == "history_raw" and i_["unique"] and i_["partial"] for i_ in idx), (cols, idx))

# 2. Forget during the vectors stage, then a re-import while the old job still runs
def hjson(es):
    return json.dumps([{"header": "YouTube", "title": "Watched " + e["title"], "titleUrl": "https://www.youtube.com/watch?v=" + e["vid"],
                        "time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(e["at"])),
                        "subtitles": [{"name": e["channel"], "url": "https://www.youtube.com/channel/" + e["cid"]}]} for e in es]).encode()
F2 = "fmj"; who[0] = F2; tube._brain = fake_brain; mode[0] = "ok"
tube.add_history(F2, plant(F2, "dog", 40, 3000) + plant(F2, "rocket", 40, 3000)); tube.learn(F2)
check("(the profile has interests and interests_at before)", tube.interests(F2) and "interests_at" in tube.prefs(F2))
tube.add_history(F2, plant(F2, "wood", 40, 3000))
real = tube.embed; real_bi = tube.build_interests; seen_ = {}; built = []
def forget_then_import(texts, kind="search_document"):
    if not seen_:
        seen_["old"] = tube.LEARN[F2]
        tube.forget_history(F2); seen_["at"] = "interests_at" in tube.prefs(F2)
        seen_["resp"] = cl.post(IMP, content=hjson(plant(F2, "dog", 40, 3000) + plant(F2, "rocket", 40, 3000))).json()
    return real(texts, kind)
tube.embed = forget_then_import
tube.build_interests = lambda uid, st=None: built.append(st) or real_bi(uid, st)
tube.learn(F2)
tube.embed, tube.build_interests = real, real_bi
lj = tube.learning(F2)
check("Forget drops interests_at", seen_.get("at") is False)
check("(the re-import came while the old job held the lock: no learning in its answer)", seen_["resp"]["learning"] is None and seen_["resp"]["history"]["new"] == 80, seen_["resp"])
check("the forgotten job stopped after its batch, and never grouped", seen_["old"]["done"] == 32 and seen_["old"]["stage"] == "vectors"
      and len(built) == 1 and built[0] is tube.LEARN[F2] and built[0] is not seen_["old"], (seen_["old"], len(built)))
check("the re-import gets its own job: ready, with interests", lj and lj["stage"] == "ready" and lj["total"] == 80 and lj["done"] == 80
      and {"Dog training", "Rocketry"} <= {i["name"] for i in tube.interests(F2)} and not tube._missing(F2), (lj, tube.interests(F2)))
check("no vectors left for the forgotten videos", tube.q("select count(*) n from hemb where vid not in (select vid from history)")[0]["n"] == 0)

# 3. a new group named like an old Off interest is that interest, still Off
OP = "offn"; who[0] = OP
tube.add_history(OP, plant(OP, "rocket", 80))
tube.x("insert into interests(uid, id, name, searches, emb, videos, weight, last, level, kept, made) values(?, 'offpol', 'Politics', '[\"news\"]', ?, 30, 30, ?, 'off', 1, 1)",
       (OP, unit(rng.normal(size=768)).tobytes(), NOW))
pol_brain = lambda prompt, **k: json.dumps({"name": "politics", "searches": ["election news"]})
tube._brain = pol_brain; tube.learn(OP); tube._brain = picks_brain
rows_ = [dict(r_) for r_ in tube.q("select id, name, level, kept, videos from interests where uid=?", (OP,))]
check("one 'Politics' row: the old id and name, still Off, not kept twice", len([r_ for r_ in rows_ if r_["name"].lower() == "politics"]) == 1
      and rows_[0]["id"] == "offpol" and rows_[0]["name"] == "Politics" and rows_[0]["level"] == "off" and rows_[0]["videos"] >= 8, rows_)
cand("cpol0000001", "rocket thrust orbit booster payload", "Rocket Lab", "UC" + "r" * 21 + "x", uid=OP)
cand("cpasta00002", "Pasta at home", "Pasta Place", "UC" + "p" * 21 + "x", uid=OP)
vo = tube.ranked(OP)
check("a candidate of that interest is dropped from the picks", "cpol0000001" not in ids(vo) and "cpasta00002" in ids(vo), ids(vo))
tube.x("update interests set level='normal' where uid=? and id='offpol'", (OP,)); tube._stale(OP)
check("(with it Normal, the candidate comes up)", "cpol0000001" in ids(tube.ranked(OP)))

# 7. a candidate whose own row was its only positive is still pulled down by its neighbours stopped early
NP = "negonly"; who[0] = NP
for k_, vid_ in enumerate(("ngA00000001", "ngB00000001")):
    cand(vid_, "puppy leash obedience treats recall crate", "Good Dogs", "UC" + "d" * 21 + "n", found=k_ == 1, uid=NP)
tube.mark(NP, "ngA00000001", len=600, watched=60, pos=60, last=NOW - 86400)
tube.mark(NP, "ngB00000001", rating=1, last=NOW - 3600)
tube.x("update marks set rating=0 where uid=? and vid='ngB00000001'", (NP,)); tube.x("update marks set pos=400, len=600, watched=400 where uid=? and vid='ngB00000001'", (NP,)); tube._stale(NP)
Tn = tube._taste(NP)
h_ = tube._history(Tn, [tube._vec(tube.q("select emb from videos where vid='ngB00000001'")[0]["emb"])], ["ngB00000001"])[0]
check("its only positive is itself, and the stopped-early neighbour pulls it down", list(Tn["pi"]) == ["ngB00000001"] and h_[0] < -0.1 and h_[1] == -1, (h_, Tn["pi"]))

# 9. an embed answer shorter than asked pauses the job (no endless re-check)
SH = "shortans"; tube.add_history(SH, plant(SH, "dog", 5, 4000))
tube.embed = lambda texts, kind="search_document": real(texts, kind)[:-1]
tube.learn(SH); tube.embed = real
check("a short embed answer: paused, nothing stored, lock free", tube.learning(SH)["stage"] == "paused" and len(tube._missing(SH)) == 5
      and not tube._learn_lock(SH).locked(), tube.learning(SH))

# 8. the night loop: one profile's discovery failing doesn't stop the others' (one loop pass)
night_ran = []; real_disc, real_night, real_wait, real_users = tube.discover, tube._night, tube._kick.wait, tube.users.USERS
tube.users.USERS = {"a1": {}, "a2": {}}
tube._night = lambda uid: True
def disc(uid, **k):
    night_ran.append(uid)
    if uid == "a1": raise RuntimeError("search down")
tube.discover = disc
real_ss = tube._shorts_safe; tube._shorts_safe = lambda uid: night_ran.append("s" + uid)
real_sleep = tube.time.sleep; tube.time.sleep = lambda s_: None
class Stop(Exception): pass
def stop(t): raise Stop
tube._kick.wait = stop
real_rd = tube.refresh_due; tube.refresh_due = lambda *a, **k: 0
real_rg = tube._regroup_due; tube._regroup_due = lambda uid, now=None: False
try: tube._loop()
except Stop: pass
tube.discover, tube._night, tube._kick.wait, tube.users.USERS, tube._shorts_safe, tube.time.sleep, tube.refresh_due, tube._regroup_due = \
    real_disc, real_night, real_wait, real_users, real_ss, real_sleep, real_rd, real_rg
check("night: a1's discovery failing doesn't stop a2's", night_ran == ["a1", "a2", "sa2"], night_ran)

# speed with a big history, and the cap
S = "speed"; rs = np.random.default_rng(3)
HV, CV = unit(rs.normal(size=(8500, 768))), unit(rs.normal(size=(2000, 768)))
with tube._db_lock:
    tube.db().executemany("insert into history(uid, vid, at, title, channel, cid) values(?, ?, ?, ?, 'c', null)",
                          [(S, f"s{i:010d}", NOW - 86400 * (i % 900), f"t{i}") for i in range(8500)])
    tube.db().executemany("insert or replace into hemb(vid, emb) values(?, ?)", [(f"s{i:010d}", HV[i].tobytes()) for i in range(8500)])
    tube.db().executemany("insert or replace into videos(vid, cid, channel, title, descr, published, duration, views, short, live, seen, emb) values(?, ?, 'ch', ?, '', ?, 900, 50000, 0, 0, ?, ?)",
                          [(f"z{i:010d}", "UC" + "z" * 21 + str(i % 10), f"cand {i}", NOW - 86400, NOW, CV[i].tobytes()) for i in range(2000)])
    tube.db().executemany("insert or replace into found(uid, vid, query, at) values(?, ?, 'q', ?)", [(S, f"z{i:010d}", NOW) for i in range(2000)])
    tube.db().executemany("insert into interests(uid, id, name, searches, emb, videos, weight, last, level, kept, made) values(?, ?, ?, '[]', ?, 100, 10, ?, 'normal', 0, ?)",
                          [(S, f"i{k}", f"I{k}", unit(rs.normal(size=768)).tobytes(), NOW, NOW) for k in range(15)])
tube._stale(S)
t0 = time.perf_counter(); vz = tube.ranked(S); dt = time.perf_counter() - t0
check(f"ranked() with 8,000 positives and 2,000 candidates takes under 3 s ({dt:.2f} s)", dt < 3 and len(vz) == 2000, (dt, len(vz)))
T5 = tube._taste(S); wall = np.sort(tube.signals(S)["w"])[::-1]
check("positives capped at the 8,000 heaviest", len(T5["P"]) == 8000 and abs(float(np.min(T5["wp"])) / float(wall[7999]) - 1) < 1e-6 and float(np.min(T5["wp"])) >= float(wall[8000]) * (1 - 1e-6), len(T5["P"]))
tube.search, tube.shorts_tab, tube._brain = real_search, real_st, fake_brain

# ---- Music: its own taste, its own shelf, apart from the videos ----
MU = "mus"
tube.x("delete from prefs where uid=?", (MU,))
tube.understand = (lambda real: lambda text, prompt=None: ({"more": ["jazz piano music"], "less": ["metal music"], "block_words": ["remix"], "max_min": 0, "min_min": 0, "short": "Jazz piano"}
                   if prompt is tube.MUSIC_PROMPT else real(text, prompt)))(tube.understand)
music_vids = {"JJJJJJJJJJ1": "jazz piano music live", "JJJJJJJJJJ2": "jazz piano music trio", "JJJJJJJJJJ3": "jazz piano music remix",
              "JJJJJJJJJJ4": "metal music heavy", "JJJJJJJJJJ5": "jazz piano music solo"}
def fake_msearch(qy, n=20, uid=None):
    for i, (vid, t) in enumerate(music_vids.items()):
        tube._upsert({"vid": vid, "cid": f"UCmusic{i:017d}", "channel": f"M{i}", "title": t, "duration": 240, "views": 10000})
    return list(music_vids)
real_s = tube.search; tube.search = fake_msearch
r = cl.post("/tube/v1/music/steer", json={"text": "jazz piano, no metal or remixes"}) if (who.__setitem__(0, MU) or True) else None
check("music steer: saved apart from the video sentences", r.status_code == 200 and tube.prefs(MU)["music_steer"] and not tube.prefs(MU)["steer"], r.text)
tube.embed_missing()
check("music discovery: into mfound, not found", tube.q("select count(*) n from mfound where uid=?", (MU,))[0]["n"] == 5 and tube.q("select count(*) n from found where uid=?", (MU,))[0]["n"] == 0)
mv = [v["id"] for v in tube.music(MU)]
check("music shelf: the remix (blocked word) and metal (less) stay out", "JJJJJJJJJJ3" not in mv and "JJJJJJJJJJ4" not in mv and len(mv) == 3, str(mv))
check("music cards say kind music and why", all(v["kind"] == "music" and v["why"] for v in tube.music(MU)))
hs = tube.home(MU)["shelves"]
check("Home: a Music shelf", any(s["id"] == "music" and s["kind"] == "music" and len(s["videos"]) == 3 for s in hs), str([s["id"] for s in hs]))
check("music stays out of the video picks", not any(v["vid"] in music_vids for v in tube.ranked(MU)))
tube.watched(MU, "JJJJJJJJJJ1", 240, 240, 60, ended=True)
check("a song played to the end doesn't teach the video taste", "JJJJJJJJJJ1" not in tube.signals(MU)["vids"])
check("music: a finished song can come back", "JJJJJJJJJJ1" in [v["id"] for v in tube.music(MU)])
tube.set_prefs(MU, {"music_shelf": False})
check("Music section off: no shelf", not any(s["id"] == "music" for s in tube.home(MU)["shelves"]))
sid = tube.prefs(MU)["music_steer"][0]["id"]
check("music steer removed", cl.delete("/tube/v1/music/steer/" + sid).status_code == 200 and tube.prefs(MU)["music_steer"] == [])
check("prefs hide music_at", "music_at" not in cl.get("/tube/v1/prefs").json())
tube.search = real_s

tube._conn.close()
import shutil; shutil.rmtree(tmp, ignore_errors=True)   # (each run's database is ~80 MB, and /tmp is in memory)
print("\nFAILED" if failed else "\nall passed"); raise SystemExit(failed)
