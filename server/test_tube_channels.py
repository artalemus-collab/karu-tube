"""Karu-tube channels: newest uploads first, upload dates from listings, a channel page's Latest + From earlier, a few older on Home.

    cd server && ../venv/bin/python -W error test_tube_channels.py
"""
import os, tempfile, shutil, time, hashlib
import numpy as np

failed = 0
def check(name, ok, detail=""):
    global failed; failed += not ok
    print(("PASS " if ok else "FAIL ") + name + (f"   [{detail}]" if detail and not ok else ""))

tmp = tempfile.mkdtemp()
import users; users.USERS.update(partner="Robin", home="Home")   # (as inside Karu, the house assistant)
import tube
tube.DB = os.path.join(tmp, "tube.db"); tube._conn = None
tube.users.TOKEN_FILE, tube.users.FILE = os.path.join(tmp, "token"), os.path.join(tmp, "karu_users.json")
tube.users.thread = lambda fn, *a, **k: None   # (no background work in these tests)
def fake_embed(texts, kind="search_document"):
    out = np.zeros((len(texts), 768), np.float32)
    for i, t in enumerate(texts):
        for w in t.lower().split(): out[i, int(hashlib.md5(w.encode()).hexdigest(), 16) % 768] += 1
    return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-6)
tube.embed = fake_embed
from fastapi import FastAPI
from fastapi.testclient import TestClient
app = FastAPI(); app.include_router(tube.router)
app.dependency_overrides[tube.member] = lambda: {"id": "owner", "name": "Alex"}
cl = TestClient(app)
tube.db()
import atexit; atexit.register(lambda: tube._conn and tube._conn.close())
NOW, DAY = time.time(), 86400

def vid(cid, i, published, views=1000, title=None):
    v = f"{cid[2:6]}{i:07d}"
    tube.x("""insert or replace into videos(vid, cid, channel, title, descr, published, duration, views, short, live, seen, emb)
              values(?, ?, ?, ?, '', ?, 900, ?, 0, 0, ?, ?)""", (v, cid, "Ch " + cid[2:4], title or f"video {i} of {cid[2:4]}", published, views, NOW - i,
                                                             fake_embed([title or f"video {i}"])[0].tobytes()))
    return v
def follow(cid, name):
    tube.x("insert or replace into channels(cid, name, checked, listed) values(?, ?, ?, ?)", (cid, name, NOW, NOW))
    tube.x("insert or replace into follows(uid, cid, added, source) values('owner', ?, ?, 'test')", (cid, NOW))

A, B, C, D = "UC" + "a" * 22, "UC" + "b" * 22, "UC" + "c" * 22, "UC" + "d" * 22
for cid, name in ((A, "Alpha"), (B, "Bravo"), (C, "Charlie"), (D, "Delta")): follow(cid, name)
vid(A, 0, NOW - 20 * DAY); vid(B, 0, NOW - 1 * DAY); vid(C, 0, NOW - 5 * DAY)   # Delta: nothing yet

# ---- the Channels tab: newest upload first, then the ones with none, by name
names = [c["name"] for c in cl.get("/tube/v1/channels").json()["channels"]]
check("channels: newest upload first, none last", names == ["Bravo", "Charlie", "Alpha", "Delta"], names)

# ---- listings give a rough date; an exact one (the feed's) is never replaced
ex = vid(A, 1, NOW - 3 * DAY); nodate = vid(A, 2, None)
tube._keep_listed(A, "Alpha", [{"vid": ex, "title": "t", "duration": 900, "views": 5, "live": 0, "about": NOW - 7 * DAY},
                               {"vid": nodate, "title": "t2", "duration": 900, "views": 5, "live": 0, "about": NOW - 60 * DAY},
                               {"vid": "zzzzzzzzzzz", "title": "new one", "duration": 600, "views": 5, "live": 0, "about": NOW - 2 * DAY}])
got = {r["vid"]: r["published"] for r in tube.q("select vid, published from videos where vid in (?, ?, ?)", (ex, nodate, "zzzzzzzzzzz"))}
check("listing: the exact date stays", abs(got[ex] - (NOW - 3 * DAY)) < 1, got)
check("listing: a video without one gets the rough date", abs(got[nodate] - (NOW - 60 * DAY)) < 1, got)
check("listing: a new video gets it too", abs(got["zzzzzzzzzzz"] - (NOW - 2 * DAY)) < 1, got)
seen = []
real_rc = tube.refresh_channel
tube.refresh_channel = lambda cid, force_list=False: seen.append((cid, force_list))
tube._dates_backfill()
tube.refresh_channel = real_rc
check("backfill: only channels with undated videos are listed again", seen == [] , seen)   # (all dated now)
tube.x("update videos set published=null where vid=?", (nodate,)); seen.clear()
tube.refresh_channel = lambda cid, force_list=False: seen.append((cid, force_list))
tube._dates_backfill(); tube.refresh_channel = real_rc
check("backfill: a channel with an undated video is listed again", seen == [(A, True)], seen)

# ---- a channel page: the 24 newest, and up to 12 older most-watched ones, shuffled, newest of them first
E = "UC" + "e" * 22
for i in range(80): vid(E, i, NOW - (i * 7 + 1) * DAY, views=(80 - i) * 100 if i % 2 else 10)
latest, earlier = tube.channel_videos("owner", E)
lp = [c["published"] for c in latest]; ep = [c["published"] for c in earlier]
check("channel page: 24 latest, newest first", len(latest) == 24 and lp == sorted(lp, reverse=True), len(latest))
check("channel page: 12 from earlier, all older than the latest, newest of them first",
      len(earlier) == 12 and max(ep) < min(lp) and ep == sorted(ep, reverse=True), ep[:3])
check("channel page: earlier ones are among its most watched", all(c["views"] >= 1000 for c in earlier), [c["views"] for c in earlier])
check("channel page: the earlier pick changes from visit to visit", len({tuple(c["id"] for c in tube.channel_videos("owner", E)[1]) for _ in range(8)}) > 1)
r = cl.get("/tube/v1/channel/" + E).json()
check("route: videos (latest) and earlier", len(r["videos"]) == 24 and len(r["earlier"]) == 12)
F = "UC" + "f" * 22
for i in range(10): vid(F, i, NOW - i * DAY)
check("a small channel: all in Latest, nothing from earlier", [len(x_) for x_ in tube.channel_videos("owner", F)] == [10, 0])

# ---- Home: a few older videos from followed channels among the new ones
follow(E, "Echo")
tube._stale("owner"); tube.save_prefs("owner", dict(tube.prefs("owner"), adventurous=0, shorts_shelf=False))
vs = tube.ranked("owner")
old = [v for v in vs if v.get("old")]
check("ranked: older followed videos (up to 2 years) are candidates, marked old", old and all(NOW - v["published"] > 45 * DAY for v in old)
      and not [v for v in vs if v["published"] and NOW - v["published"] > 730 * DAY], len(old))
check("ranked: their why says so", all(v["why"].startswith("From earlier on ") for v in old), {v["why"] for v in old})
h = tube.home("owner")
fy = [h["hero"]] + [c for s in h["shelves"] if s["id"] == "foryou" for c in s["videos"]]
n_old = sum(1 for c in fy if c["published"] and NOW - c["published"] > 45 * DAY)
check("Home For you: a few older ones (1 to 4 of 24), the rest new", 1 <= n_old <= 4 and len(fy) > n_old, (n_old, len(fy)))
lat = [c for s in h["shelves"] if s["id"] == "latest" for c in s["videos"]]
check("'New from your channels' has no older ones", lat and all(c["published"] and NOW - c["published"] <= 45 * DAY for c in lat))

# ---- a channel without a Videos tab (only Shorts or streams): listed as empty, not tried again every refresh
NOTAB = "UCnotab0000000000000000"
real = tube.rss, tube.listing, tube._is_short
tries = []
def no_tab(cid, n=30):
    tries.append(cid); raise Exception(f"ERROR: [youtube:tab] {cid}: This channel does not have a videos tab")
tube.rss = lambda cid: ("Only Shorts", [{"vid": "notabshort1", "cid": cid, "channel": "Only Shorts", "title": "a short", "published": NOW - DAY},
                                        {"vid": "notablive01", "cid": cid, "channel": "Only Shorts", "title": "a stream", "published": NOW - DAY}])
tube.listing, tube._is_short = no_tab, (lambda v: v == "notabshort1")
tube.refresh_channel(NOTAB); tube.refresh_channel(NOTAB)
tube.rss, tube.listing, tube._is_short = real
row = dict(tube.q("select listed, name from channels where cid=?", (NOTAB,))[0])
check("no Videos tab: listed once, not on the next refresh", len(tries) == 1, tries)
check("no Videos tab: counts as listed (looked at again in LIST_S)", row["listed"] and NOW - 60 < row["listed"], row)
kind = {r["vid"]: (r["short"], r["live"]) for r in tube.q("select vid, short, live from videos where cid=?", (NOTAB,))}
check("no Videos tab: its feed's videos are sorted into Shorts and streams", kind == {"notabshort1": (1, 0), "notablive01": (0, 1)}, kind)
check("no Videos tab: the feed's channel name is kept", row["name"] == "Only Shorts", row)

shutil.rmtree(tmp, ignore_errors=True)
print("\nFAILED" if failed else "\nall passed"); raise SystemExit(failed)
