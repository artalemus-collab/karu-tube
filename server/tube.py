"""Karu-tube: YouTube, with Karu choosing what comes up -- for the owner, the partner and Home (the living-room screen), each their own.

Where the videos come from (no API key, no quota):
  - the channels a profile follows: each channel's public RSS feed (the 15 newest, with dates and descriptions), every
    REFRESH_S; their lengths, and which ones are Shorts, from yt-dlp's flat listing of the channel's Videos tab
    (metadata only, never the video itself). Followed by pasting a link or a name, or by importing Google Takeout's
    subscriptions.csv (or the whole Takeout .zip).
  - something new: at night (NIGHT_HOURS, the home time zone) a few YouTube searches per profile, on the topics they asked for
    and on their interests' own searches (without interests, and more adventurous: topics Karu draws from what they
    finished). How many follows the "adventurous" slider (0-10).

How it picks: every video gets a meaning vector (nomic-embed-text, already used by classify.py). A profile's sentences
("more woodworking, less news, nothing over 30 min") become topics and rules through the brain's local model; videos
near the "more" topics, near the past videos they watched (their YouTube history too), liked or finished, from channels
they finish or often watch, and new, come up; videos near the "less" topics or what they disliked or left early go down,
and their interests' sliders (Off / Less / Normal / More) apply; the rules (blocked channels and words, lengths, no Shorts) are
hard. Each video says why it came up.

History and interests: importing Google Takeout (the same button) also reads watch-history; "learn" runs in the background
and groups the past videos into 10-20 interests the local model names. Each interest has Off / Less / Normal / More, and
Home gets "Because you watch ..." rows. A watch counts less as it ages (fading over a year), and a video stopped early counts
only after 6 hours; "Forget" deletes the imported history.

While watching: the official YouTube player (youtube-nocookie embed) on the page; sponsor segments come from SponsorBlock
(proxied here, by a 4-character hash prefix, so the page talks to nothing but this server and YouTube's player);
"Summary" reads the video's subtitles (yt-dlp, text only) and the brain's model writes a few lines. Time watched counts
toward the daily limit (Settings), per day in the home time zone.

    The page:   GET /tube/  (karutube.html + karutube.js; asks for a Karu key if this browser has none)
    The app (any user's token, each sees their own): /tube/v1/home (?fresh=1: a pull to refresh, other picks), /search, /video/{id}, /video/{id}/summary,
        /sponsor/{id}, /watch, /mark, /channels (+ /find, /import), /channel/{cid}, /prefs, /steer, /you, /refresh,
        /interests (GET, POST), /learning, /history (DELETE), /music (+ /music/steer: the music taste, kept apart)
"""
import os, re, io, csv, collections, json, time, math, random, secrets, sqlite3, zipfile, hashlib, threading, logging, datetime
import config
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo
import numpy as np
import httpx
from fastapi import APIRouter, HTTPException, Depends, Request, Header
from starlette.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, RedirectResponse
import address, users
import tubetaste

router = APIRouter()    # api.py: any user's token
public = APIRouter()    # the page itself (it asks for a key)
log = logging.getLogger("uvicorn.error")

TZ = config.TZ
DB = config.data("tube.db")
HERE = os.path.dirname(os.path.abspath(__file__))
OLLAMA = config.service("ollama")
MODEL = "gemma4:e2b"   # understands "more of this, less of that", writes the summaries
EMBED_MODEL = "nomic-embed-text"
REFRESH_S = 1800          # a followed channel's feed, at most this often
LIST_S = 7 * 86400        # its Videos tab (lengths), at least this often, and whenever the feed has a new video
FRESH_DAYS = 45           # followed channels' videos this recent are candidates
OLD_DAYS = 730            # older ones (up to this) too, a few on Home: "a mix of new and a little older"
FOUND_DAYS = 90           # found ones, this long after they were found
NIGHT_HOURS = (3, 6)      # discovery runs then (the home time zone)
VID = re.compile(r"^[\w-]{11}$")
CID = re.compile(r"^UC[\w-]{22}$")
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64; rv:140.0) Gecko/20100101 Firefox/140.0", "Accept-Language": "en-US,en;q=0.8"}

# ================================================================ storage
_db_lock = threading.RLock()
_conn = None

def db():
    global _conn
    with _db_lock:
        if _conn is None:
            c = sqlite3.connect(DB, check_same_thread=False, isolation_level=None)
            c.row_factory = sqlite3.Row
            c.execute("pragma journal_mode=wal")
            c.executescript("""
            create table if not exists channels(cid text primary key, name text, thumb text, subs int, checked real default 0,
                listed real default 0, error text);
            create table if not exists follows(uid text, cid text, added real, source text, primary key(uid, cid));
            create table if not exists videos(vid text primary key, cid text, channel text, title text, descr text,
                published real, duration int, views int, short int default 0, live int default 0, seen real, emb blob);
            create index if not exists videos_cid on videos(cid, published);
            create table if not exists found(uid text, vid text, query text, at real, primary key(uid, vid));
            create table if not exists marks(uid text, vid text, rating int default 0, later real, hidden int default 0,
                less int default 0, pos real default 0, len real default 0, watched real default 0, last real, done int default 0,
                primary key(uid, vid));
            create table if not exists watchlog(uid text, day text, secs real default 0, primary key(uid, day));
            create table if not exists prefs(uid text primary key, data text);
            create table if not exists summaries(vid text primary key, text text, source text, at real);
            create table if not exists topics(text text primary key, emb blob);
            create table if not exists history(uid text, vid text, at real, title text, channel text, cid text, primary key(uid, vid, at));
            create index if not exists history_vid on history(vid);
            create table if not exists hemb(vid text primary key, emb blob);
            create table if not exists interests(uid text, id text, name text, searches text default '[]', emb blob, videos int, weight real,
                last real, level text default 'normal', kept int default 0, made real, primary key(uid, id));
            create table if not exists often(uid text, cid text, name text, videos int, last real, primary key(uid, cid));
            create table if not exists appkeys(id text primary key, hash text unique, uid text, name text, made real, last real);
            create table if not exists mfound(uid text, vid text, query text, at real, primary key(uid, vid));
            """)
            try: c.execute("alter table watchlog add column shorts real default 0")   # Shorts' share of the day (since Shorts came)
            except sqlite3.OperationalError: pass
            try: c.execute("alter table history add column raw text")   # an estimated time's date text (None: the time is exact)
            except sqlite3.OperationalError: pass
            c.execute("create unique index if not exists history_raw on history(uid, vid, raw) where raw is not null")
            _conn = c
        return _conn

def q(sql, args=()):
    with _db_lock: return db().execute(sql, args).fetchall()

def x(sql, args=()):
    with _db_lock: return db().execute(sql, args)

def _today(t=None): return datetime.datetime.fromtimestamp(t or time.time(), TZ).strftime("%Y-%m-%d")

# ================================================================ preferences
DEFAULT = {"adventurous": 5, "steer": [], "block_channels": [], "block_words": [], "max_min": 0, "min_min": 0,
           "shorts": False, "daily_min": 0, "bedtime": "", "wake": "07:00", "autoplay": True, "sponsor": True,
           "queries": [], "queries_at": 0, "found_at": 0,
           "shorts_shelf": True, "shorts_min": 0, "shorts_at": 0,
           "music_steer": [], "music_shelf": True, "music_at": 0}
BOOLS = ("shorts", "autoplay", "sponsor", "shorts_shelf", "music_shelf")
TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")

def prefs(uid):
    r = q("select data from prefs where uid=?", (uid,))
    d = dict(DEFAULT)
    if r:
        try: d.update(json.loads(r[0]["data"]))
        except ValueError: pass
    return d

def save_prefs(uid, d):
    x("insert into prefs(uid, data) values(?, ?) on conflict(uid) do update set data=excluded.data", (uid, json.dumps(d)))
    _stale(uid)

def set_prefs(uid, body):
    """The settings the page may change, checked."""
    d = prefs(uid)
    for k, v in (body or {}).items():
        if k in BOOLS: d[k] = bool(v)
        elif k == "adventurous": d[k] = max(0, min(10, int(v)))
        elif k in ("max_min", "min_min", "daily_min", "shorts_min"): d[k] = max(0, min(600, int(v or 0)))
        elif k in ("bedtime", "wake"):
            v = str(v or "").strip()
            if v and not TIME.match(v): raise HTTPException(400, "a time like 22:30")
            d[k] = v
        elif k == "block_words": d[k] = _words(v)
        elif k == "block_channels": d[k] = [c for c in (v or []) if isinstance(c, str) and CID.match(c)][:500]
    save_prefs(uid, d)
    return d

def _words(v):
    out = []
    for w in (v or []):
        w = str(w).strip().lower()[:40]
        if w and w not in out: out.append(w)
    return out[:100]

def rules(p):
    """The hard rules: the settings plus what the sentences asked for."""
    words = set(p["block_words"])
    mx, mn = p["max_min"], p["min_min"]
    for s in p["steer"]:
        words.update(s.get("block_words") or [])
        if s.get("max_min"): mx = min(mx, s["max_min"]) if mx else s["max_min"]
        if s.get("min_min"): mn = max(mn, s["min_min"])
    return {"words": sorted(words), "max_s": mx * 60, "min_s": mn * 60, "channels": set(p["block_channels"]), "shorts": p["shorts"]}

def _blocked(v, r):
    if v["cid"] in r["channels"]: return True
    t = (v["title"] or "").lower()
    if any(re.search(r"(?<!\w)" + re.escape(w) + r"(?!\w)", t) for w in r["words"]): return True
    d = v["duration"]
    if not r["shorts"] and (v["short"] or (d and d <= 60)): return True
    if r["max_s"] and d and d > r["max_s"]: return True
    if r["min_s"] and d and d < r["min_s"]: return True
    return False

# ================================================================ YouTube: feeds, listings, search (metadata only)
_yt_lock = threading.Lock()
_yt_last = [0.0]
YT_GAP = 2.0    # between yt-dlp calls, all of Karu-tube's together

def _ytdlp(url, **extra):
    import yt_dlp
    with _yt_lock:
        wait = YT_GAP - (time.time() - _yt_last[0])
        if wait > 0: time.sleep(wait)
        try:
            opts = {"quiet": True, "no_warnings": True, "skip_download": True, "extract_flat": "in_playlist", "socket_timeout": 20,
                    "logger": _Quiet(), **extra}   # (errors still raise; they're just not printed into Karu's log)
            with yt_dlp.YoutubeDL(opts) as y: return y.extract_info(url, download=False)
        finally:
            _yt_last[0] = time.time()

class _Quiet:
    def debug(self, m): pass
    def info(self, m): pass
    def warning(self, m): pass
    def error(self, m): pass

NS = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015", "m": "http://search.yahoo.com/mrss/"}

def _iso(s):
    try: return datetime.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except (ValueError, AttributeError): return None

def rss(cid):
    """The channel's 15 newest videos (Shorts and streams too) from its public feed -> (name, [video dicts])."""
    r = httpx.get(f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}", timeout=15, headers=UA)
    if r.status_code == 404: raise LookupError("channel not found")
    r.raise_for_status()
    root = ET.fromstring(r.content)
    name = (root.findtext("a:title", "", NS) or "").strip()
    out = []
    for e in root.findall("a:entry", NS):
        vid = e.findtext("yt:videoId", "", NS)
        if not VID.match(vid or ""): continue
        g = e.find("m:group", NS)
        st = g.find("m:community/m:statistics", NS) if g is not None else None
        out.append({"vid": vid, "cid": cid, "channel": name, "title": (e.findtext("a:title", "", NS) or "").strip(),
                    "descr": (g.findtext("m:description", "", NS) if g is not None else "") or "",
                    "published": _iso(e.findtext("a:published", "", NS)),
                    "views": int(st.get("views")) if st is not None and (st.get("views") or "").isdigit() else None})
    return name, out

def _avatar(info):
    best = None
    for t in info.get("thumbnails") or []:
        if "avatar" in str(t.get("id", "")) and t.get("url"): return t["url"]
        if t.get("width") and t.get("width") == t.get("height") and t.get("url"): best = t["url"]
    return best

def listing(cid, n=30):
    """The channel's Videos tab (the n newest long videos, no Shorts) -> (info, [{vid, title, duration, views, about}]).
    about: roughly when it came out, from YouTube's "3 weeks ago" (the feed's exact date wins when there is one)."""
    info = _ytdlp(f"https://www.youtube.com/channel/{cid}/videos", playlistend=n, extractor_args={"youtubetab": {"approximate_date": [""]}})
    out = []
    for e in info.get("entries") or []:
        if VID.match(e.get("id") or ""):
            out.append({"vid": e["id"], "title": e.get("title") or "", "duration": int(e["duration"]) if e.get("duration") else None,
                        "views": e.get("view_count"), "live": 1 if e.get("live_status") in ("is_live", "is_upcoming") else 0,
                        "about": e.get("timestamp")})
    return {"name": info.get("channel") or info.get("uploader") or "", "thumb": _avatar(info), "subs": info.get("channel_follower_count")}, out

def _is_short(vid):
    """youtube.com/shorts/<id> answers 200 for a Short and redirects to /watch for anything else."""
    try:
        r = httpx.head(f"https://www.youtube.com/shorts/{vid}", timeout=10, headers=UA, follow_redirects=False)
        return r.status_code == 200
    except httpx.HTTPError:
        return None

def _upsert(v):
    """A video's details, keeping what's known already (the feed has dates, the listing lengths; live only from who knows it,
    or every feed read would reset a stream to "length unknown" and list its channel again)."""
    x("""insert into videos(vid, cid, channel, title, descr, published, duration, views, short, live, seen)
         values(:vid, :cid, :channel, :title, :descr, :published, :duration, :views, :short, coalesce(:live, 0), :seen)
         on conflict(vid) do update set
           cid=coalesce(excluded.cid, cid), channel=coalesce(nullif(excluded.channel, ''), channel),
           title=coalesce(nullif(excluded.title, ''), title), descr=coalesce(nullif(excluded.descr, ''), descr),
           published=coalesce(excluded.published, published), duration=coalesce(excluded.duration, duration),
           views=coalesce(excluded.views, views), short=max(short, excluded.short), live=coalesce(:live, live)""",
      {"vid": v["vid"], "cid": v.get("cid"), "channel": v.get("channel") or "", "title": v.get("title") or "", "descr": v.get("descr") or "",
       "published": v.get("published"), "duration": v.get("duration"), "views": v.get("views"), "short": 1 if v.get("short") else 0,
       "live": (1 if v["live"] else 0) if "live" in v else None, "seen": time.time()})

def _keep_listed(cid, name, listed):
    for v in listed:
        _upsert({**v, "cid": cid, "channel": name})
        if v.get("about"): x("update videos set published=? where vid=? and published is null", (v["about"], v["vid"]))

def _dates_backfill():
    """Once: channels whose listed videos came without a date (before listings had them) are listed again."""
    rows = q("""select distinct v.cid from videos v where v.published is null and v.short=0 and v.live=0
                and v.cid in (select cid from follows union select cid from often)""")
    for r in rows:
        try: refresh_channel(r["cid"], force_list=True)
        except Exception as e: log.info("karu-tube: dates for %s: %s", r["cid"], str(e)[:160])
    if rows: log.info("karu-tube: upload dates filled in for %d channels", len(rows))

_deep = {}   # cid -> when its Videos tab was read further back (for a channel page's "From earlier")
DEEP_N, DEEP_S = 150, 7 * 86400

def _deep_list(cid):
    _deep[cid] = time.time()
    try:
        info, listed = listing(cid, DEEP_N)
        _keep_listed(cid, info["name"], listed)
        embed_missing()
    except Exception as e:
        log.info("karu-tube: deep listing %s failed: %s", cid, str(e)[:160])

def channel_videos(uid, cid, now=None):
    """A channel page: its newest videos, and a few older ones, the most watched of them in a shuffled pick."""
    now = now or time.time()
    rows = [dict(r) for r in q("select vid, published, views from videos where cid=? and live=0 and short=0 order by coalesce(published, seen) desc", (cid,))]
    latest = rows[:24]
    rest = [r for r in rows[24:] if r["published"] and now - r["published"] > 30 * 86400]
    pool = sorted(rest, key=lambda r: -(r["views"] or 0))[:max(12, min(36, len(rest) // 3))]   # its better-watched third
    earlier = sorted(random.sample(pool, min(12, len(pool))), key=lambda r: -r["published"])
    return _cards(uid, [r["vid"] for r in latest]), _cards(uid, [r["vid"] for r in earlier])

def refresh_channel(cid, force_list=False):
    """Its feed; its Videos tab too if the feed has a video whose length isn't known (or it's been a week)."""
    ch = q("select * from channels where cid=?", (cid,))
    ch = dict(ch[0]) if ch else {"cid": cid, "name": "", "listed": 0}
    try:
        name, items = rss(cid)
    except Exception as e:
        x("insert into channels(cid, checked, error) values(?, ?, ?) on conflict(cid) do update set checked=excluded.checked, error=excluded.error",
          (cid, time.time(), str(e)[:200]))
        return 0
    for v in items: _upsert(v)
    known = {r["vid"]: r for r in q(f"select vid, duration, short, live from videos where vid in ({','.join('?' * len(items))})", [v["vid"] for v in items])} if items else {}
    unknown = [v for v in items if known.get(v["vid"]) and known[v["vid"]]["duration"] is None and not known[v["vid"]]["short"] and not known[v["vid"]]["live"]]
    info = None
    if force_list or unknown or time.time() - (ch.get("listed") or 0) > LIST_S:
        try:
            try:
                info, listed = listing(cid)
            except Exception as e:
                if "does not have a videos tab" not in str(e): raise
                info, listed = {"name": "", "thumb": None, "subs": None}, []   # only Shorts or streams: an empty tab, not a failure
            ids = set()
            for v in listed: ids.add(v["vid"])
            _keep_listed(cid, info["name"] or name, listed)
            for v in unknown:   # in the feed, not on the Videos tab: a Short, or a stream
                if v["vid"] not in ids:
                    s = _is_short(v["vid"])
                    if s: x("update videos set short=1 where vid=?", (v["vid"],))
                    elif s is False: x("update videos set live=1 where vid=?", (v["vid"],))
        except Exception as e:
            log.info("karu-tube: listing %s failed: %s", cid, str(e)[:160])
    x("""insert into channels(cid, name, thumb, subs, checked, listed, error) values(?, ?, ?, ?, ?, ?, null)
         on conflict(cid) do update set name=coalesce(nullif(excluded.name, ''), name), thumb=coalesce(excluded.thumb, thumb),
           subs=coalesce(excluded.subs, subs), checked=excluded.checked, listed=max(listed, excluded.listed), error=null""",
      (cid, (info or {}).get("name") or name, (info or {}).get("thumb"), (info or {}).get("subs"), time.time(), time.time() if info else 0))
    return len(items)

def search(query, n=20, uid=None):
    """YouTube's search, flat (no Shorts unless the profile wants them): [video dicts], saved for later."""
    info = _ytdlp(f"ytsearch{n}:{query}")
    out = []
    for e in info.get("entries") or []:
        if not VID.match(e.get("id") or "") or not CID.match(e.get("channel_id") or ""): continue
        if e.get("live_status") in ("is_live", "is_upcoming"): continue
        v = {"vid": e["id"], "cid": e["channel_id"], "channel": e.get("channel") or e.get("uploader") or "", "title": e.get("title") or "",
             "descr": e.get("description") or "", "duration": int(e["duration"]) if e.get("duration") else None, "views": e.get("view_count"),
             "short": 1 if "/shorts/" in (e.get("url") or "") else 0, "live": 0}
        _upsert(v); out.append(v["vid"])
    return out

def find_channels(text):
    """A link, a @handle or a name -> up to 6 channels [{cid, name, thumb, subs}]."""
    text = (text or "").strip()
    m = re.search(r"(UC[\w-]{22})", text)
    url = None
    if m: url = f"https://www.youtube.com/channel/{m.group(1)}"
    elif re.search(r"youtube\.com/(@[\w.-]+|c/[\w.-]+|user/[\w.-]+)", text):
        url = "https://www.youtube.com/" + re.search(r"youtube\.com/(@[\w.-]+|c/[\w.-]+|user/[\w.-]+)", text).group(1)
    elif re.match(r"^@[\w.-]+$", text): url = "https://www.youtube.com/" + text
    elif re.search(r"(?:v=|youtu\.be/|shorts/)([\w-]{11})", text):
        vid = re.search(r"(?:v=|youtu\.be/|shorts/)([\w-]{11})", text).group(1)
        r = httpx.get("https://www.youtube.com/oembed", params={"url": f"https://www.youtube.com/watch?v={vid}", "format": "json"}, timeout=10)
        if r.status_code == 200 and r.json().get("author_url"): url = r.json()["author_url"]
    if url:
        info = _ytdlp(url.rstrip("/") + "/videos", playlistend=1)
        cid = info.get("channel_id") or ""
        if not CID.match(cid): return []
        return [{"cid": cid, "name": info.get("channel") or info.get("uploader") or "", "thumb": _avatar(info), "subs": info.get("channel_follower_count")}]
    from urllib.parse import quote
    info = _ytdlp(f"https://www.youtube.com/results?search_query={quote(text)}&sp=EgIQAg%253D%253D", playlistend=6)
    out = []
    for e in info.get("entries") or []:
        cid = e.get("channel_id") or e.get("id") or ""
        if CID.match(cid) and cid not in [o["cid"] for o in out]:
            thumbs = [t.get("url") for t in e.get("thumbnails") or [] if t.get("url")]
            th = thumbs[-1] if thumbs else None
            if th and th.startswith("//"): th = "https:" + th
            out.append({"cid": cid, "name": e.get("channel") or e.get("title") or "", "thumb": th, "subs": e.get("channel_follower_count")})
    return out[:6]

# ================================================================ following
def follow(uid, cid, name="", thumb=None, source="added"):
    if not CID.match(cid or ""): raise HTTPException(400, "not a channel")
    x("insert into channels(cid, name, thumb) values(?, ?, ?) on conflict(cid) do update set name=coalesce(nullif(excluded.name, ''), name), thumb=coalesce(excluded.thumb, thumb)",
      (cid, name or "", thumb))
    new = not q("select 1 from follows where uid=? and cid=?", (uid, cid))
    x("insert or ignore into follows(uid, cid, added, source) values(?, ?, ?, ?)", (uid, cid, time.time(), source))
    _stale(uid)
    return new

def unfollow(uid, cid):
    x("delete from follows where uid=? and cid=?", (uid, cid)); _stale(uid)

def parse_takeout(raw):
    """Google Takeout's subscriptions.csv (any language: the columns are id, url, title), or the Takeout .zip with it
    inside -> [(cid, title)]."""
    texts = []
    if raw[:2] == b"PK":
        try: z = zipfile.ZipFile(io.BytesIO(raw))
        except zipfile.BadZipFile: raise HTTPException(400, "That .zip can't be opened.")
        for n in z.namelist():
            if n.lower().endswith(".csv") and z.getinfo(n).file_size < 5_000_000:
                t = z.read(n).decode("utf-8-sig", "replace")
                if re.search(r"UC[\w-]{22}", t): texts.append(t)
    else:
        texts.append(raw.decode("utf-8-sig", "replace"))
    out, seen = [], set()
    for t in texts:
        for row in csv.reader(io.StringIO(t)):
            cid = next((m.group(0) for c in row for m in [re.search(r"UC[\w-]{22}", c)] if m), None)
            if not cid or cid in seen: continue
            seen.add(cid)
            title = row[2].strip() if len(row) > 2 else ""
            out.append((cid, title[:120]))
    return out

# ================================================================ meaning vectors
def _clean_descr(s):
    s = re.sub(r"https?://\S+", " ", s or "")
    s = re.sub(r"[#@]\w+", " ", s)
    lines = [l.strip() for l in s.splitlines() if len(l.strip()) > 25]
    return " ".join(lines)[:400]

def _vtext(v): return f"{v['title']}. {v['channel']}. {_clean_descr(v['descr'])}".strip()

def embed(texts, kind="search_document"):
    """nomic-embed-text vectors (unit length) for texts; waits while the owner is talking to Karu."""
    try:
        import live; live.wait(max_s=20)
    except Exception: pass
    r = httpx.post(OLLAMA + "/api/embed", timeout=180, json={"model": EMBED_MODEL, "input": [f"{kind}: {t}" for t in texts], "keep_alive": "10m"})
    r.raise_for_status()
    a = np.array(r.json()["embeddings"], dtype=np.float32)
    return a / np.maximum(np.linalg.norm(a, axis=1, keepdims=True), 1e-6)

def embed_missing(limit=400):
    rows = q("select vid, title, channel, descr from videos where emb is null and title != '' order by seen desc limit ?", (limit,))
    for i in range(0, len(rows), 32):
        part = rows[i:i + 32]
        vs = embed([_vtext(dict(r)) for r in part])
        for r, v in zip(part, vs): x("update videos set emb=? where vid=?", (v.tobytes(), r["vid"]))
    return len(rows)

# ================================================================ watch history: import, then learn it (vectors) in the background
LEARN = {}   # uid -> {"stage": vectors|grouping|naming|ready|paused, "done", "total", "at"}
_learn_locks, _learn_guard = {}, threading.Lock()
LEARN_PER_MIN = 15 * 60   # vectors per minute, for the page's "about N min left"

def _learn_lock(uid):
    with _learn_guard: return _learn_locks.setdefault(uid, threading.Lock())

def add_history(uid, entries):
    """Entries from tubetaste.parse_history -> {"found", "new", "videos", "since"}; a repeat of a (video, time) is not added twice,
    nor, for a time estimated from a date without one, of a (video, date text) - its estimate moves with the file's length."""
    n0 = q("select count(*) n from history where uid=?", (uid,))[0]["n"]
    with _db_lock:
        x("begin")
        try:
            db().executemany("insert or ignore into history(uid, vid, at, title, channel, cid, raw) values(?,?,?,?,?,?,?)",
                             [(uid, e["vid"], e["at"], e["title"], e["channel"], e["cid"], e.get("raw")) for e in entries])
            x("commit")
        except Exception: x("rollback"); raise
    r = q("select count(*) n, count(distinct vid) v, min(at) s from history where uid=?", (uid,))[0]
    return {"found": len(entries), "new": r["n"] - n0, "videos": r["v"], "since": r["s"]}

def _missing(uid):
    """The uid's newest MAX_VIDEOS distinct videos (latest watch first) that have no vector yet."""
    rows = q("""select h.vid, h.title, h.channel from history h join (select vid, max(at) m from history where uid=? group by vid
                order by m desc limit ?) t on h.vid=t.vid and h.at=t.m left join hemb e on e.vid=h.vid where h.uid=? and e.vid is null
                group by h.vid order by t.m desc""", (uid, tubetaste.MAX_VIDEOS, uid))
    return rows

LEVELS = ("off", "less", "normal", "more")
INTEREST_PROMPT = """These are YouTube videos one person watches, all about the same thing:

{titles}

Answer with JSON only: {{"name": "1-3 English words naming what they have in common", "searches": ["2-3 YouTube searches that would find more of this"]}}"""

def signals(uid, now=None):
    """One row per video that says something about taste: history (repeats count, older fades) plus what Karu-tube saw
    (finished, liked, stopped early...), summed; vectors from hemb, else videos.emb; no vector, no row. est: whether the
    latest time is only estimated ("year": from a date without a time, "none": no date at all; None: exact)."""
    now = now or time.time()
    when, title, chan, src, est = {}, {}, {}, {}, {}
    for r in q("select vid, at, title, channel, raw from history where uid=?", (uid,)):
        v = r["vid"]
        if r["at"] >= max(when.get(v) or [-math.inf]): est[v] = None if r["raw"] is None else "none" if r["raw"] == "" else "year"
        when.setdefault(v, []).append(r["at"]); title[v] = r["title"]; chan[v] = r["channel"]; src[v] = "yt"
    w = {v: tubetaste.history_weight(t, now) for v, t in when.items()}
    at = {v: max(t) for v, t in when.items()}
    vec = {r["vid"]: r["emb"] for r in q("select vid, emb from hemb where vid in (select vid from history where uid=?)", (uid,))}
    for r in q("""select m.*, v.title t, v.channel ch, v.emb e from marks m left join videos v on v.vid=m.vid where m.uid=?
                  and m.vid not in (select vid from mfound where uid=?)""", (uid, uid)):   # (music has its own taste)
        mw = tubetaste.mark_weight(dict(r), now)
        if not mw: continue
        vid = r["vid"]
        w[vid] = w.get(vid, 0) + mw
        if (r["last"] or now) > at.get(vid, 0): at[vid] = r["last"] or now; est[vid] = None
        if vid not in src: src[vid], title[vid], chan[vid] = "kt", r["t"] or "", r["ch"] or ""
        if vid not in vec and r["e"]: vec[vid] = r["e"]
    vids = [v for v in w if w[v] and vec.get(v)]
    return {"vids": vids, "vecs": np.array([_vec(vec[v]) for v in vids], np.float32).reshape(len(vids), 768),
            "w": np.array([w[v] for v in vids], np.float64), "title": [title[v] for v in vids], "at": [at[v] for v in vids],
            "src": [src[v] for v in vids], "channel": [chan[v] for v in vids], "est": [est.get(v) for v in vids]}

def _unit(v): return (v / (np.linalg.norm(v) or 1)).astype(np.float32)

def _name(titles, channel):
    """The local model names a group from its titles; if it fails, the group's commonest channel (and no searches)."""
    try:
        d = json.loads(_brain(INTEREST_PROMPT.format(titles="\n".join("- " + t for t in titles)), fmt="json", predict=120, background=True))
        name = str(d["name"]).strip()[:40]
        ss = d.get("searches")
        searches = [t.strip()[:60] for t in ss if isinstance(t, str) and t.strip()][:3] if isinstance(ss, list) else []
    except Exception: name, searches = "", []
    if not name:
        name = (collections.Counter(c for c in channel if c).most_common(1) or [("Videos", 0)])[0][0][:40]
    return name, searches

def build_interests(uid, st=None):
    """Group what the uid watches into interests (k-means over the positive videos), name the new ones, keep the old ones'
    id, name, searches and level, and never let an Off disappear: a new group named like an old Off interest (kept or not)
    is that interest, still Off. st: the learning entry, to say "naming"."""
    now = time.time()
    s = signals(uid, now)
    pos = np.nonzero(s["w"] > 0)[0]
    X, w = s["vecs"][pos], s["w"][pos]
    groups = []   # (unit centroid, member indexes into pos)
    k = tubetaste.choose_k(len(pos))
    if k:
        C, lab = tubetaste.kmeans(X, w, k)
        mem = [list(np.nonzero(lab == c)[0]) for c in range(len(C))]
        while len(mem) > 1:   # groups over 0.92 alike are one
            S = np.array([_unit((X[m] * w[m, None]).sum(axis=0)) for m in mem]); sim = S @ S.T - 2 * np.eye(len(mem))
            i, j = np.unravel_index(sim.argmax(), sim.shape)
            if sim[i, j] <= 0.92: break
            mem[i] += mem[j]; del mem[j]
        tot = w.sum()
        for m in mem:
            if len(m) >= 8 and w[m].sum() >= 0.015 * tot: groups.append((_unit((X[m] * w[m, None]).sum(axis=0)), m))
    old = [dict(r) for r in q("select * from interests where uid=?", (uid,))]
    carry = tubetaste.carry_over(np.array([_vec(o["emb"]) for o in old], np.float32).reshape(len(old), 768),
                                 np.array([g[0] for g in groups], np.float32).reshape(len(groups), 768))
    if old:   # a piece of an old interest that split in regrouping (0.8 alike) rejoins it, when another piece was carried at 0.85
        base = set(j for j in carry if j is not None)
        sim = np.array([g[0] for g in groups], np.float32).reshape(len(groups), 768) @ np.array([_vec(o["emb"]) for o in old], np.float32).T
        for i, j in enumerate(carry):
            if j is None and base:
                b_ = max(base, key=lambda c: sim[i, c])
                if sim[i, b_] >= 0.8: carry[i] = b_
    if st is not None and None in carry: st.update(stage="naming", at=time.time())
    gs = []
    for (c, m), j in zip(groups, carry):
        g = {"c": c, "n": len(m), "w": float(w[m].sum()), "last": max(s["at"][pos[i]] for i in m)}
        if j is not None: g.update(name=old[j]["name"], searches=json.loads(old[j]["searches"] or "[]"), id=old[j]["id"], level=old[j]["level"])
        if j is None or not g["searches"]:   # new, or named by the fallback while the model was down
            near = np.argsort(-(X[m] @ c))[:12]
            name, searches = _name([s["title"][pos[m[i]]] for i in near], [s["channel"][pos[i]] for i in m])
            g.update(name=name, searches=searches)
            if j is None: g.update(id=secrets.token_hex(4), level="normal")
        gs.append(g)
    by, rows, oldlv = {}, [], {o["id"]: o["level"] for o in old}
    offold = {o["name"].lower(): o for o in old if o["level"] == "off"}
    ids = {g["id"] for g in gs}
    for g in gs: by.setdefault(g["name"].lower(), []).append(g)
    for same in by.values():   # two groups the model called the same are one interest (an old one's id wins)
        same.sort(key=lambda g: (g["id"] not in oldlv, -g["w"])); g = dict(same[0])
        if len(same) > 1:
            lv = [h["level"] for h in same if h["level"] != "normal"]
            g.update(c=_unit(sum(h["c"] * h["w"] for h in same)), n=sum(h["n"] for h in same), w=sum(h["w"] for h in same),
                     last=max(h["last"] for h in same), level=lv[0] if len(lv) == 1 else g["level"],
                     searches=g["searches"] or next((h["searches"] for h in same if h["searches"]), []))
        o = offold.get(g["name"].lower())
        if o is not None and o["id"] not in ids:   # named like an Off interest no group carried: it is that one, still Off
            g.update(id=o["id"], name=o["name"], level="off", searches=json.loads(o["searches"] or "[]") or g["searches"])
        rows.append(g)
    used = {g["id"] for g in gs} | {g["id"] for g in rows}
    with _db_lock:
        x("begin")
        try:
            if not q("select 1 from history where uid=? limit 1", (uid,)) or (st is not None and LEARN.get(uid) is not st):
                x("rollback"); return 0   # Forgotten while the model was naming
            lv = {r["id"]: r["level"] for r in q("select id, level from interests where uid=?", (uid,))}   # moved meanwhile, while the model named
            rows = [(uid, g["id"], g["name"], json.dumps(g["searches"]), g["c"].tobytes(), g["n"], g["w"], g["last"],
                     lv[g["id"]] if lv.get(g["id"], oldlv.get(g["id"])) != oldlv.get(g["id"]) else g["level"], 0, now) for g in rows]
            keep = {r["id"]: r for r in q("select * from interests where uid=?", (uid,)) if r["id"] not in used and r["level"] == "off"}
            x("delete from interests where uid=?", (uid,))
            db().executemany("insert into interests(uid, id, name, searches, emb, videos, weight, last, level, kept, made) values(?,?,?,?,?,?,?,?,?,?,?)", rows)
            db().executemany("insert into interests(uid, id, name, searches, emb, videos, weight, last, level, kept, made) values(?,?,?,?,?,?,?,?,?,1,?)",
                             [(uid, r["id"], r["name"], r["searches"], r["emb"], r["videos"], r["weight"], r["last"], r["level"], r["made"]) for r in keep.values()])
            x("commit")
        except Exception: x("rollback"); raise
    save_prefs(uid, dict(prefs(uid), interests_at=now))
    return len(rows)

def build_often(uid, st=None):
    """Channels watched 5+ times (distinct videos) in the last 2 years that the uid neither follows nor blocked: the top 20."""
    now = time.time()
    p = prefs(uid)
    skip = {r["cid"] for r in q("select cid from follows where uid=?", (uid,))} | set(p["block_channels"])
    ch, name, last = {}, {}, {}
    for r in q("select vid, cid, channel, at from history where uid=? and cid is not null and at>?", (uid, now - 2 * 365.25 * 86400)):
        if CID.match(r["cid"]) and r["cid"] not in skip:
            ch.setdefault(r["cid"], {}).setdefault(r["vid"], []).append(r["at"])
            if r["at"] >= last.get(r["cid"], 0): last[r["cid"]], name[r["cid"]] = r["at"], r["channel"] or ""
    top = sorted(((sum(tubetaste.history_weight(t, now) for t in vs.values()), cid, len(vs)) for cid, vs in ch.items() if len(vs) >= 5), reverse=True)[:20]
    with _db_lock:
        x("begin")
        try:
            if not q("select 1 from history where uid=? limit 1", (uid,)) or (st is not None and LEARN.get(uid) is not st):
                x("rollback"); return 0
            x("delete from often where uid=?", (uid,))
            for _, cid, n in top:
                x("insert into often(uid, cid, name, videos, last) values(?,?,?,?,?)", (uid, cid, name[cid], n, last[cid]))
                x("insert into channels(cid, name) values(?, ?) on conflict(cid) do update set name=coalesce(nullif(name, ''), excluded.name)", (cid, name[cid]))
            x("commit")
        except Exception: x("rollback"); raise
    return len(top)

def interests(uid):
    now = time.time()
    rows = q("select id, name, videos, last, level, weight, kept from interests where uid=?", (uid,))
    rows = sorted(rows, key=lambda r: (r["kept"], -r["weight"] * tubetaste.fade(r["last"] or 0, now)))
    return [{k: r[k] for k in ("id", "name", "videos", "last", "level")} for r in rows]

def learn(uid, held=False):
    """Vectors for the uid's history, then its interests. One run per uid at a time; a failure pauses it (the _loop resumes it).
    held=True: the caller took the uid's lock and published LEARN[uid] (the import route does, so its answer has the estimate)."""
    lock = _learn_lock(uid)
    if not held and not lock.acquire(False): return
    paused, counted = False, held
    try:
        st = LEARN.get(uid) if held else None
        if st is None: st = LEARN[uid] = {"stage": "vectors", "done": 0, "total": 0, "at": time.time()}
        gone = lambda: LEARN.get(uid) is not st   # Forget dropped (or a new job replaced) this job's entry
        try:
            while not gone():   # again until nothing is missing: a re-import during the job is picked up here
                todo = _missing(uid)
                if not todo: break
                st["total"] = max(st["total"], len(todo)) if counted else st["total"] + len(todo)   # the route already counted the first round
                counted = False
                for i in range(0, len(todo), 32):
                    if gone(): break
                    part = todo[i:i + 32]
                    vs = embed([f"{r['title']}. {r['channel']}" for r in part])
                    if len(vs) != len(part): raise RuntimeError(f"embed answered {len(vs)} of {len(part)}")
                    with _db_lock:
                        for r, v in zip(part, vs): x("insert or replace into hemb(vid, emb) values(?, ?)", (r["vid"], v.tobytes()))
                    st.update(done=st["done"] + len(part), at=time.time())
            if not gone():
                st.update(stage="grouping", at=time.time())
                build_interests(uid, st)
                build_often(uid, st)
        except Exception as e:
            paused = True; st.update(stage="paused", at=time.time())
            log.info("karu-tube: learning for %s paused: %s", uid, str(e)[:200])
        if not paused and LEARN.get(uid) is st:   # (Forget drops the entry: don't bring it back)
            st.update(stage="ready", at=time.time()); _stale(uid)
    finally:
        try: x("delete from hemb where vid not in (select vid from history)")   # vectors made for history forgotten meanwhile
        finally: lock.release()
    if not paused and _missing(uid): learn(uid)   # rows that arrived after the last check, or a re-import after a Forget: a new job, its own entry

def learning(uid):
    st = LEARN.get(uid)
    return dict(st, minutes_left=math.ceil(max(st["total"] - st["done"], 0) / LEARN_PER_MIN)) if st else None

def forget_history(uid):
    n = x("delete from history where uid=?", (uid,)).rowcount
    x("delete from interests where uid=?", (uid,)); x("delete from often where uid=?", (uid,))
    x("delete from hemb where vid not in (select vid from history)")
    LEARN.pop(uid, None)
    p = prefs(uid)
    if "interests_at" in p: p.pop("interests_at"); save_prefs(uid, p)   # a new import is grouped at once, not a week on
    _stale(uid)
    return n

def topic_vecs(texts):
    """Vectors for topic phrases, kept."""
    texts = [t for t in texts if t]
    if not texts: return np.zeros((0, 768), np.float32)
    have = {r["text"]: np.frombuffer(r["emb"], np.float32) for r in q(f"select text, emb from topics where text in ({','.join('?' * len(texts))})", texts)}
    miss = [t for t in texts if t not in have]
    if miss:
        for t, v in zip(miss, embed(miss, "search_query")):
            have[t] = v; x("insert or replace into topics(text, emb) values(?, ?)", (t, v.tobytes()))
    return np.stack([have[t] for t in texts])

# ================================================================ the brain's model: sentences -> topics and rules; summaries
STEER_PROMPT = """You turn what someone says about the YouTube videos they want into settings. Answer with JSON only:
{"more": topics they want more of, as short search phrases (at most 5; empty if none),
 "less": topics they want less of or none of, as short phrases (at most 5; empty if none),
 "block_words": single words that, in a video title, mean they never want it (only when they say never/no/stop; empty otherwise),
 "max_min": the longest video they want, in minutes (0 if they don't say),
 "min_min": the shortest video they want, in minutes (0 if they don't say),
 "short": what they asked, in 2-6 words, in their language}
Examples:
"more woodworking and space, less news" -> {"more": ["woodworking", "space exploration"], "less": ["news"], "block_words": [], "max_min": 0, "min_min": 0, "short": "More woodworking and space, less news"}
"no drama or reaction videos, nothing over 30 minutes" -> {"more": [], "less": ["drama", "reaction videos"], "block_words": ["drama", "reacts", "reaction"], "max_min": 30, "min_min": 0, "short": "No drama, under 30 min"}
"des recettes faciles en français" -> {"more": ["recettes faciles"], "less": [], "block_words": [], "max_min": 0, "min_min": 0, "short": "Recettes faciles"}
"long documentaries about history" -> {"more": ["history documentary"], "less": [], "block_words": [], "max_min": 0, "min_min": 20, "short": "Long history documentaries"}
They said: """

QUERIES_PROMPT = """Here are YouTube videos someone liked or watched to the end:
{titles}
Suggest {n} YouTube searches that would find videos they'd probably like from channels they may not know yet. Mix
topics close to these with one or two a step further away. Short searches (2-5 words). Answer with JSON only:
{{"searches": [...]}}"""

SUMMARY_PROMPT = """Here is what is said in a YouTube video ({what}). Title: {title}. Channel: {channel}.
Write a short summary for someone deciding whether to watch it: 3 to 5 short bullet points ("- ") with what it actually
covers, then one line starting "Worth it if:". Plain English, no preamble, no markdown headings.

{text}"""

def _brain(prompt, fmt=None, predict=300, background=False):
    body = {"messages": [{"role": "user", "content": prompt}], "stream": False, "think": False,
            "options": {"temperature": 0.2, "num_predict": predict}}
    if fmt: body["format"] = fmt
    try:   # inside Karu, the house assistant: through its brain, so whoever is talking to it goes first
        import brain
        r = brain.other(body, timeout=300, background=background)
    except ImportError:
        r = httpx.post(OLLAMA + "/api/chat", timeout=300, json={**body, "model": MODEL, "keep_alive": "10m"}).json()
    return ((r or {}).get("message") or {}).get("content") or ""

def understand(text, prompt=None):
    d = json.loads(_brain((prompt or STEER_PROMPT) + json.dumps(text, ensure_ascii=False), fmt="json", predict=200) or "{}")
    phr = lambda xs: [str(t).strip().lower()[:60] for t in (xs or []) if str(t).strip()][:5]
    num = lambda v: max(0, min(600, int(v))) if str(v).strip().isdigit() else 0
    return {"more": phr(d.get("more")), "less": phr(d.get("less")), "block_words": _words(d.get("block_words")),
            "max_min": num(d.get("max_min")), "min_min": num(d.get("min_min")), "short": str(d.get("short") or text).strip()[:60]}

def add_steer(uid, text):
    text = (text or "").strip()[:300]
    if len(text) < 3: raise HTTPException(400, "Say a little more")
    s = understand(text)
    if not (s["more"] or s["less"] or s["block_words"] or s["max_min"] or s["min_min"]):
        raise HTTPException(422, "Karu didn't find anything to change in that. Try \"more ...\", \"less ...\" or \"nothing over 20 minutes\".")
    p = prefs(uid)
    item = {"id": hashlib.sha1(f"{text}{time.time()}".encode()).hexdigest()[:10], "text": text, "at": time.time(), **s}
    p["steer"] = (p["steer"] + [item])[-30:]
    save_prefs(uid, p)
    topic_vecs(s["more"] + s["less"])
    if s["more"]: users.thread(lambda: _discover_safe(uid, only=s["more"]))   # find some of it now, not only tonight
    return item

def _subtitles(vid):
    """The video's words from its subtitles (its own, else YouTube's automatic ones in its language) -> (text, lang)."""
    info = _ytdlp(f"https://www.youtube.com/watch?v={vid}", extract_flat=False, writesubtitles=True, writeautomaticsub=True)
    lang = (info.get("language") or "en").split("-")[0]
    subs, auto = info.get("subtitles") or {}, info.get("automatic_captions") or {}
    tracks = None
    for pick in ([subs.get(lang), subs.get("en"), auto.get(lang + "-orig"), auto.get(lang), auto.get("en-orig"), auto.get("en")] +
                 [v for k, v in subs.items() if k != "live_chat"]):
        if pick: tracks = pick; break
    if info.get("duration"): x("update videos set duration=coalesce(duration, ?) where vid=?", (int(info["duration"]), vid))
    j = [t for t in (tracks or []) if t.get("ext") == "json3"]
    if not j: return "", lang
    r = httpx.get(j[0]["url"], timeout=30, headers=UA)
    r.raise_for_status()
    words = []
    for e in r.json().get("events") or []:
        s = "".join(seg.get("utf8", "") for seg in e.get("segs") or [])
        if s.strip(): words.append(s.strip())
    text = re.sub(r"\s+", " ", " ".join(words)).replace("[Music]", "").strip()
    return text, lang

def _sample(text, n=9000):
    """At most n characters: the start, a part from the middle and the end (the brain's context is 4096 tokens)."""
    if len(text) <= n: return text
    a, b = int(n * .55), int(n * .2)
    mid = len(text) // 2
    return text[:a] + " [...] " + text[mid - b // 2: mid + b // 2] + " [...] " + text[-(n - a - b):]

_sum_lock = threading.Lock()

def summary(vid):
    r = q("select text, source from summaries where vid=?", (vid,))
    if r: return {"text": r[0]["text"], "source": r[0]["source"]}
    with _sum_lock:
        r = q("select text, source from summaries where vid=?", (vid,))
        if r: return {"text": r[0]["text"], "source": r[0]["source"]}
        v = q("select * from videos where vid=?", (vid,))
        v = dict(v[0]) if v else {"title": "", "channel": "", "descr": ""}
        try: text, _ = _subtitles(vid)
        except Exception as e:
            log.info("karu-tube: subtitles of %s: %s", vid, str(e)[:160]); text = ""
        source = "subtitles"
        if len(text) < 300:
            text, source = _clean_descr(v.get("descr") or "")[:2000], "description"
            if len(text) < 80: return {"text": "", "source": "none"}
        out = _brain(SUMMARY_PROMPT.format(what="its subtitles" if source == "subtitles" else "only its description: say so",
                                           title=v.get("title"), channel=v.get("channel"), text=_sample(text)), predict=320).strip()
        if not out: raise HTTPException(503, "Karu's model didn't answer. Try again in a minute.")
        x("insert or replace into summaries(vid, text, source, at) values(?, ?, ?, ?)", (vid, out, source, time.time()))
        return {"text": out, "source": source}

# ================================================================ SponsorBlock
_sb = {}   # vid -> (when, segments)
SB_KINDS = ["sponsor", "selfpromo", "interaction"]

def sponsor(vid):
    hit = _sb.get(vid)
    if hit and time.time() - hit[0] < 6 * 3600: return hit[1]
    segs = []
    try:
        pre = hashlib.sha256(vid.encode()).hexdigest()[:4]
        r = httpx.get(f"https://sponsor.ajay.app/api/skipSegments/{pre}", params={"categories": json.dumps(SB_KINDS), "actionType": "skip"},
                      timeout=8, headers={"User-Agent": "karu-tube"})
        if r.status_code == 200:
            for item in r.json():
                if item.get("videoID") == vid:
                    segs = [{"start": float(s["segment"][0]), "end": float(s["segment"][1]), "kind": s.get("category")}
                            for s in item.get("segments") or [] if s.get("segment") and s["segment"][1] > s["segment"][0]]
    except (httpx.HTTPError, ValueError, KeyError):
        return []   # not kept: try again next time
    _sb[vid] = (time.time(), segs)
    if len(_sb) > 2000: _sb.clear()
    return segs

# ================================================================ discovery (at night, and right after a new "more ...")
def _discover_safe(uid, only=None, background=True):
    try: return discover(uid, only=only, background=background)
    except Exception as e: log.info("karu-tube: discovery for %s failed: %s", uid, str(e)[:200])

def _taste_titles(uid, n=25):
    return [r["title"] for r in q("""select v.title from marks m join videos v on v.vid=m.vid where m.uid=? and (m.rating=1 or m.done=1)
                                     order by m.last desc limit ?""", (uid, n))]

def discover(uid, only=None, background=True):
    """A few searches: the topics asked for, and (adventurous 4+) the interests' own searches (More ones get more), or
    without interests ones Karu draws from what they finished. 0 = none."""
    p = prefs(uid)
    a = p["adventurous"]
    if a == 0 and not only: return 0
    asked = [t for s in p["steer"] for t in s.get("more") or []]
    ints = [((r["weight"] or 0) * SHARE[r["level"]], ss) for r in _leading(uid) for ss in [json.loads(r["searches"] or "[]")] if ss]
    if only: queries = list(only)
    else:
        queries = list(dict.fromkeys(asked))
        if a >= 4 and ints:   # the interests' own searches in place of the model's, shared out by weight and slider
            given = [0] * len(ints)
            for _ in range(a):
                free = [i for i, (_, ss) in enumerate(ints) if given[i] < len(ss)]
                if not free: break
                i = max(free, key=lambda i: ints[i][0] / (given[i] + 1)); given[i] += 1
            queries += [t for (_, ss), g in zip(ints, given) for t in random.sample(ss, g) if t not in queries]
        elif a >= 4:
            if time.time() - (p.get("queries_at") or 0) > 20 * 3600:
                titles = _taste_titles(uid)
                if len(titles) >= 3:
                    try:
                        d = json.loads(_brain(QUERIES_PROMPT.format(titles="\n".join("- " + t for t in titles), n=a), fmt="json", predict=200, background=background) or "{}")
                        p["queries"] = [str(s).strip()[:60] for s in d.get("searches") or [] if str(s).strip()][:10]
                    except (ValueError, TypeError): pass
                p["queries_at"] = time.time()
            queries += [s for s in p["queries"][:a] if s not in queries]
        random.shuffle(queries)
        queries = queries[:2 + a * 2]
    followed = {r["cid"] for r in q("select cid from follows where uid=?", (uid,))}
    n = 0
    for qy in queries:
        try: vids = search(qy, n=15)
        except Exception as e:
            log.info("karu-tube: search %r failed: %s", qy, str(e)[:120]); continue
        for vid in vids:
            v = q("select cid from videos where vid=?", (vid,))
            if v and v[0]["cid"] in followed: continue
            x("insert or ignore into found(uid, vid, query, at) values(?, ?, ?, ?)", (uid, vid, qy, time.time())); n += 1
    if not only: p = {**prefs(uid), "queries": p["queries"], "queries_at": p["queries_at"], "found_at": time.time()}; save_prefs(uid, p)
    try: embed_missing()
    except Exception: pass
    _stale(uid)
    return n

# ================================================================ Music: a section of its own, with its own taste
# A profile says what music it likes in its own sentences ("90s French rap, jazz piano, no remixes"), kept apart from what
# it says about videos. Music videos come from YouTube searches on those topics (mfound: separate from found), at once
# and each night; they never mix into the video picks, and watching them doesn't teach the video taste (signals, ranked).
# Ranked by the music topics, what was liked or played to the end in Music, and how much the video is watched.
MUSIC_DAYS = 120          # found music, this long after it was found
MUSIC_PROMPT = """You turn what someone says about the music they want on YouTube into settings. Answer with JSON only:
{"more": YouTube searches that find music videos they'd like: artists, genres, eras, moods, with "music" or "songs"
         when it's a genre or mood (at most 5; empty if none),
 "less": music they want less of or none of, as short phrases (at most 5; empty if none),
 "block_words": single words that, in a video title, mean they never want it (only when they say never/no; empty otherwise),
 "short": what they asked, in 2-6 words, in their language}
Examples:
"more 90s french rap and some jazz piano, no remixes" -> {"more": ["90s french rap", "jazz piano music"], "less": ["remix"], "block_words": ["remix"], "short": "French rap, jazz piano, no remixes"}
"calm music to work, like Nils Frahm" -> {"more": ["calm instrumental music for work", "Nils Frahm"], "less": [], "block_words": [], "short": "Calm work music"}
"less metal" -> {"more": [], "less": ["metal music"], "block_words": [], "short": "Less metal"}
They said: """

def add_music_steer(uid, text):
    text = (text or "").strip()[:300]
    if len(text) < 3: raise HTTPException(400, "Say a little more")
    s = understand(text, MUSIC_PROMPT)
    if not (s["more"] or s["less"] or s["block_words"]):
        raise HTTPException(422, "Karu didn't find any music in that. Try \"more jazz piano\" or \"less metal\".")
    p = prefs(uid)
    item = {"id": hashlib.sha1(f"m{text}{time.time()}".encode()).hexdigest()[:10], "text": text, "at": time.time(),
            "more": s["more"], "less": s["less"], "block_words": s["block_words"], "short": s["short"]}
    p["music_steer"] = (p["music_steer"] + [item])[-30:]
    save_prefs(uid, p)
    topic_vecs(s["more"] + s["less"])
    if s["more"]: users.thread(lambda: _music_safe(uid, only=s["more"]))   # some of it now, not only tonight
    return item

def discover_music(uid, only=None):
    """Searches on the music topics (all of them at night, shuffled; or only the new ones) -> how many found."""
    p = prefs(uid)
    topics = list(only or dict.fromkeys(t for s in p["music_steer"] for t in s.get("more") or []))
    random.shuffle(topics)
    n = 0
    for t in topics[:8]:
        try: vids = search(t, n=15)
        except Exception as e:
            log.info("karu-tube: music search %r failed: %s", t, str(e)[:120]); continue
        for vid in vids:
            x("insert into mfound(uid, vid, query, at) values(?, ?, ?, ?) on conflict(uid, vid) do update set at=excluded.at", (uid, vid, t, time.time())); n += 1
    if not only: save_prefs(uid, {**prefs(uid), "music_at": time.time()})
    try: embed_missing()
    except Exception: pass
    _stale(uid)
    return n

def _music_safe(uid, only=None):
    try: return discover_music(uid, only=only)
    except Exception as e: log.info("karu-tube: music discovery for %s failed: %s", uid, str(e)[:200])

def _music_night(uid):
    h = datetime.datetime.now(TZ).hour
    p = prefs(uid)
    return NIGHT_HOURS[0] <= h < NIGHT_HOURS[1] and bool(p["music_steer"]) and _today(p.get("music_at") or 1) != _today()

def music(uid, n=16, fresh=False):
    """The Music shelf: found music, by the music topics and what was liked or finished in Music; a pull shuffles it a little."""
    p = prefs(uid); now = time.time()
    steer = p["music_steer"]
    more = list(dict.fromkeys(t for s in steer for t in s.get("more") or []))
    less = list(dict.fromkeys(t for s in steer for t in s.get("less") or []))
    words = sorted({w for s in steer for w in s.get("block_words") or []})
    r = {"words": words, "max_s": 0, "min_s": 0, "channels": set(p["block_channels"]), "shorts": False}
    try: mt, lt = topic_vecs(more), topic_vecs(less)
    except Exception: mt, lt, more, less = np.zeros((0, 768), np.float32), np.zeros((0, 768), np.float32), [], []
    rows = q("""select v.*, mf.query as query from videos v join mfound mf on mf.vid=v.vid and mf.uid=?
                where mf.at > ? and v.live=0 and v.short=0""", (uid, now - MUSIC_DAYS * 86400))
    marks = {row["vid"]: dict(row) for row in q("select * from marks where uid=? and vid in (select vid from mfound where uid=?)", (uid, uid))}
    good = [(row["title"], _vec(row["emb"])) for row in q("""select v.title, v.emb from marks m join videos v on v.vid=m.vid
               where m.uid=? and (m.rating=1 or m.done=1) and v.emb is not null and m.vid in (select vid from mfound where uid=?)""", (uid, uid))]
    G = np.array([g[1] for g in good], np.float32).reshape(len(good), 768)
    rnd = random.Random() if fresh else random.Random(f"{uid}{_today()}{datetime.datetime.now(TZ).hour // 6}")
    out = []
    for row in rows:
        v = dict(row); e = _vec(v.pop("emb"))
        m = marks.get(v["vid"]) or {}
        if m.get("hidden") or m.get("rating") == -1 or m.get("less") or _blocked(v, r): continue
        score, why = 0.03 * math.log10((v["views"] or 0) + 1), [(0.0, "Music: " + (v["query"] or ""))]
        if e is not None:
            if len(mt):
                sims = mt @ e; i = int(np.argmax(sims)); s = float(sims[i])
                score += 1.2 * (s - 0.45)
                if s > 0.55: why.append((1.2 * (s - 0.45), "Because you like " + more[i]))
            if len(lt):
                s = float(np.max(lt @ e))
                if s > 0.68: continue
                score -= 1.5 * max(0.0, s - 0.5)
            if len(G):
                sims = G @ e; i = int(np.argmax(sims)); s = float(sims[i])
                if s > 0.6 and s < 0.98:
                    score += 0.8 * (s - 0.6); t = good[i][0]; t = t if len(t) <= 50 else t[:49].rstrip() + "…"
                    why.append((0.8 * (s - 0.6) + 0.01, f"Like “{t}”, which you played"))
        if m.get("rating") == 1: score += 0.1; why.append((0.5, "You liked it"))
        if m.get("done"): score -= 0.15   # songs come back, less often
        if (v["duration"] or 0) > 20 * 60: score -= 0.1   # long mixes: a few
        v["score"] = score + rnd.uniform(0, 0.15); v["why"] = max(why)[1]; v["kind"] = "music"
        out.append((v, m))
    out.sort(key=lambda vm: -vm[0]["score"])
    keep = {v["vid"] for v in _spread([vm[0] for vm in out], n, 2)}
    return [_card(v, m) for v, m in out if v["vid"] in keep]

# ================================================================ Shorts: a small section of them, interesting ones
# YouTube's search (as yt-dlp reads it) leaves Shorts out, and hashtag pages are mostly noise, so Shorts come from
# channels' own Shorts tabs: the channels a profile follows, and channels that make long videos on its topics (the
# people who know their subject). Ranked like the rest, plus a lean toward "interesting" (science, how things are made,
# craft, nature...) and away from pranks, drama and memes.
SHORTS_SEEDS = ["science experiment", "how it's made", "woodworking tips", "history facts", "engineering explained",
                "animal behavior", "space facts", "clever inventions", "cooking technique", "geography facts", "physics demonstration"]
INTERESTING = ["fascinating science explained", "how things are made in a factory", "clever craftsmanship technique",
               "surprising history fact", "animal behavior in nature", "engineering and physics experiment", "useful skill tutorial"]
DULL = ["prank", "celebrity drama and gossip", "reaction video", "dance challenge trend", "clickbait you won't believe",
        "meme compilation", "gaming rage moments", "luxury lifestyle flex"]
SHORTS_REFILL_S = 1800

def shorts_tab(cid, n=15):
    """A channel's newest Shorts -> [vid], saved (short=1)."""
    try: info = _ytdlp(f"https://www.youtube.com/channel/{cid}/shorts", playlistend=n)
    except Exception as e:
        if "does not have a shorts tab" in str(e): return []
        raise
    name = info.get("channel") or info.get("uploader") or ""
    out = []
    for e in info.get("entries") or []:
        if VID.match(e.get("id") or ""):
            _upsert({"vid": e["id"], "cid": cid, "channel": name, "title": e.get("title") or "", "views": e.get("view_count"),
                     "duration": int(e["duration"]) if e.get("duration") else None, "short": 1})
            out.append(e["id"])
    if name: x("insert into channels(cid, name) values(?, ?) on conflict(cid) do update set name=coalesce(nullif(name, ''), excluded.name)", (cid, name))
    return out

def discover_shorts(uid, background=True):
    """Shorts from a few followed channels and from channels that make long videos on the profile's topics."""
    p = prefs(uid)
    if not p["shorts_shelf"]: return 0
    blocked = set(p["block_channels"])
    followed = [r["cid"] for r in q("select cid from follows where uid=?", (uid,))]
    asked = list(dict.fromkeys(t for st in p["steer"] for t in st.get("more") or []))
    topics = random.sample(asked, min(3, len(asked))) + [i["name"] for i in _leading(uid, 4)]
    topics += random.sample(p.get("queries") or [], min(1, len(p.get("queries") or [])))
    topics = (topics + random.sample(SHORTS_SEEDS, max(1, 4 - len(topics))))[:5]
    n = 0
    for cid in random.sample(followed, min(6, len(followed))):
        try: n += len(shorts_tab(cid, 10))
        except Exception as e: log.info("karu-tube: shorts of %s: %s", cid, str(e)[:120])
    for t in topics:
        try: vids = search(t, n=15)
        except Exception as e:
            log.info("karu-tube: search %r failed: %s", t, str(e)[:120]); continue
        rows = q(f"select cid, views from videos where vid in ({','.join('?' * len(vids))})", vids) if vids else []
        best = {}
        for r in rows:
            if r["cid"] and r["cid"] not in blocked and r["cid"] not in followed: best[r["cid"]] = best.get(r["cid"], 0) + (r["views"] or 0)
        for cid in sorted(best, key=lambda c: -best[c])[:3]:
            try:
                for vid in shorts_tab(cid, 12):
                    x("insert or ignore into found(uid, vid, query, at) values(?, ?, ?, ?)", (uid, vid, "shorts: " + t, time.time())); n += 1
            except Exception as e: log.info("karu-tube: shorts of %s: %s", cid, str(e)[:120])
    p = prefs(uid); p["shorts_at"] = time.time(); save_prefs(uid, p)
    try: embed_missing()
    except Exception: pass
    return n

def _shorts_safe(uid):
    try: discover_shorts(uid)
    except Exception as e: log.info("karu-tube: shorts for %s failed: %s", uid, str(e)[:200])

def shorts(uid, n=30, skip=()):
    """Shorts not seen yet, best first, no more than two in a row from one channel."""
    p = prefs(uid); r = rules(p); r = {**r, "shorts": True, "max_s": 0, "min_s": 0}
    followed = {row["cid"] for row in q("select cid from follows where uid=?", (uid,))}
    rows = q("""select v.*, null as query from videos v join follows f on f.cid=v.cid and f.uid=? where v.short=1 and v.seen > ?""",
             (uid, time.time() - 60 * 86400))
    rows += q("""select v.*, fd.query as query from videos v join found fd on fd.vid=v.vid and fd.uid=? where v.short=1 and fd.at > ?""",
              (uid, time.time() - 60 * 86400))
    marks = {row["vid"]: dict(row) for row in q("select * from marks where uid=?", (uid,))}
    more = list(dict.fromkeys(t for st in p["steer"] for t in st.get("more") or []))
    less = [t for st in p["steer"] for t in st.get("less") or []]
    try: mt, lt, good, bad = topic_vecs(more), topic_vecs(less), topic_vecs(INTERESTING), topic_vecs(DULL)
    except Exception: return []
    T = _taste(uid)
    cands, seen = [], set(skip)
    for row in rows:
        v = dict(row)
        if v["vid"] in seen or v["vid"] in T["hist"]: continue
        seen.add(v["vid"])
        m = marks.get(v["vid"]) or {}
        if m.get("watched") or m.get("hidden") or m.get("rating") == -1 or m.get("less") or _blocked(v, r): continue
        e = _vec(v.pop("emb"))
        if e is not None: cands.append((v, e))
    out = []
    for (v, e), (hs, _, _, ii) in zip(cands, _history(T, [c[1] for c in cands], [c[0]["vid"] for c in cands])):
        if ii >= 0 and T["ilevel"][ii] == "off": continue
        mine = v["cid"] in followed
        gi, bi = float(np.max(good @ e)), float(np.max(bad @ e))
        score = 1.2 * (gi - bi) + (0.15 if mine else 0) + 0.02 * math.log10((v["views"] or 0) + 1) + random.random() * 0.08
        why = (0, "From " + v["channel"]) if mine else (0, "Something interesting" if gi > bi + 0.03 else "Something new")
        if len(mt):
            sims = mt @ e; i = int(np.argmax(sims)); s_ = float(sims[i]); score += 0.9 * (s_ - 0.45)
            if s_ > 0.55: why = max(why, (s_, "Because you asked for more " + more[i]))
        if len(lt):
            s_ = float(np.max(lt @ e))
            if s_ > 0.68: continue
            score -= 1.5 * max(0.0, s_ - 0.5)
        score += 0.5 * hs
        v["score"], v["why"], v["kind"] = score, why[1], "mine" if mine else "new"
        out.append(v)
    out.sort(key=lambda v: -v["score"])
    # the adventurous share from channels not followed (5 = half), at most 3 from one channel, never 2 in a row
    a = p["adventurous"]
    mine, new = [v for v in out if v["kind"] == "mine"], [v for v in out if v["kind"] == "new"]
    count, picked = {}, []
    def take(lst):
        for i, v in enumerate(lst):
            if count.get(v["cid"], 0) < 3 and (not picked or picked[-1]["cid"] != v["cid"]):
                count[v["cid"]] = count.get(v["cid"], 0) + 1; picked.append(lst.pop(i)); return True
        return False
    while len(picked) < n and (mine or new):
        want_new = new and (not mine or a and sum(v["kind"] == "new" for v in picked) < round((len(picked) + 1) * a / 10))
        if not take(new if want_new else mine) and not take(mine if want_new else new): break
    if len(out) - len(picked) < 15 and time.time() - (p.get("shorts_at") or 0) > SHORTS_REFILL_S:
        p["shorts_at"] = time.time(); save_prefs(uid, p)   # (not twice at once)
        users.thread(lambda: _shorts_safe(uid))
    return [_card(v) for v in picked]

# ================================================================ picking
_ranked = {}   # uid -> (when, [scored video dicts])
_tastes = {}   # uid -> (when, _taste(uid)), kept and dropped with _ranked
RANK_S = 120
MAX_POS = 8000   # the heaviest positives the nearest-video score looks at
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
SHARE = {"more": 2, "normal": 1, "less": 0.5, "off": 0}   # an interest's share of the discovery searches, by its slider

def _stale(uid): _ranked.pop(uid, None); _tastes.pop(uid, None)

def _vec(b): return np.frombuffer(b, np.float32) if b else None

def _taste(uid):
    """What the uid's past says, for scoring: the heaviest positives and all negatives (vectors, weights; the positives'
    titles, times, where they were watched and what was done), where each video is in them, the interests (centroids,
    sliders, names, ids), and what is in its history."""
    hit = _tastes.get(uid)
    if hit and time.time() - hit[0] < RANK_S: return hit[1]
    s = signals(uid)
    pos = np.nonzero(s["w"] > 0)[0]; pos = pos[np.argsort(-s["w"][pos], kind="stable")][:MAX_POS]
    neg = np.nonzero(s["w"] < 0)[0]
    ints = [r for r in q("select id, name, emb, level from interests where uid=?", (uid,)) if r["emb"] and len(r["emb"]) == 768 * 4]
    did = {r["vid"]: "finished" if r["done"] else "liked" if r["rating"] == 1 else "watched" for r in q("select vid, done, rating from marks where uid=?", (uid,))}
    t = {"P": s["vecs"][pos], "wp": s["w"][pos], "pt": [s["title"][i] for i in pos], "pat": [s["at"][i] for i in pos], "pest": [s["est"][i] for i in pos],
         "psrc": [s["src"][i] for i in pos], "pdid": [did.get(s["vids"][i], "watched") for i in pos], "N": s["vecs"][neg], "wn": s["w"][neg],
         "pi": {s["vids"][i]: k for k, i in enumerate(pos)}, "ni": {s["vids"][i]: k for k, i in enumerate(neg)},
         "C": np.array([_vec(r["emb"]) for r in ints], np.float32).reshape(len(ints), 768),
         "ilevel": [r["level"] for r in ints], "iname": [r["name"] for r in ints], "iid": [r["id"] for r in ints],
         "hist": {r["vid"] for r in q("select distinct vid from history where uid=?", (uid,))}}
    _tastes[uid] = (time.time(), t)
    return t

def _history(T, es, vids):
    """Candidates' vectors (None: no vector) and ids -> per candidate (near score, best positive or -1, its similarity,
    clear interest or -1). A candidate that is itself a past video is scored without its own row."""
    have = [i for i, e in enumerate(es) if e is not None]
    E = np.array([es[i] for i in have], np.float32).reshape(len(have), 768)
    hs, bi, bs = tubetaste.near_score(E, T["P"], T["wp"], T["N"], T["wn"])
    cut = lambda X, r: np.delete(X, r, 0) if r >= 0 else X
    for k, i in enumerate(have):
        j, n = T["pi"].get(vids[i], -1), T["ni"].get(vids[i], -1)
        if j < 0 and n < 0: continue
        h, b, s = tubetaste.near_score(E[k:k + 1], cut(T["P"], j), cut(T["wp"], j), cut(T["N"], n), cut(T["wn"], n))
        hs[k], bi[k], bs[k] = h[0], b[0] + (0 <= j <= b[0]), s[0]
    ii = np.full(len(have), -1)
    if len(T["C"]) and len(have):
        idx, _, clear = tubetaste.nearest(E, T["C"]); ii = np.where(clear, idx, -1)
    out = [None] * len(es)
    for k, i in enumerate(have): out[i] = (float(hs[k]), int(bi[k]), float(bs[k]), int(ii[k]))
    return out

def _like(T, i):
    """The why for a past video a candidate is very like."""
    t = T["pt"][i]; t = t if len(t) <= 60 else t[:59].rstrip() + "…"
    if T["psrc"][i] == "kt": return f"Like “{t}”, which you {T['pdid'][i]}"
    est = T["pest"][i] if "pest" in T else None
    if est == "none": return f"Like “{t}”, which you watched on YouTube"
    if est == "year": return f"Like “{t}”, watched in {datetime.datetime.fromtimestamp(T['pat'][i], datetime.timezone.utc).year}"   # (the year the file gave)
    d = datetime.datetime.fromtimestamp(T["pat"][i], TZ)
    return f"Like “{t}”, watched in {MONTHS[d.month - 1]} {d.year}"

def _slider(hs, lv):
    """An interest's slider on the history score: Less halves its positive part and More raises it; what pulls down stays."""
    up, down = max(hs, 0.0), min(hs, 0.0)
    return 0.5 * up + down - 0.1 if lv == "less" else 1.5 * up + down + 0.1 if lv == "more" else hs

def _leading(uid, n=None):
    """The uid's interests that aren't Off, by weight × freshness."""
    now = time.time()
    rows = q("select id, name, searches, weight, last, level from interests where uid=? and level!='off'", (uid,))
    return sorted(rows, key=lambda r: -(r["weight"] or 0) * tubetaste.fade(r["last"] or 0, now))[:n]

def ranked(uid):
    hit = _ranked.get(uid)
    if hit and time.time() - hit[0] < RANK_S: return hit[1]
    p = prefs(uid); r = rules(p); a = p["adventurous"]
    now = time.time()
    T = _taste(uid)
    followed = {row["cid"] for row in q("select cid from follows where uid=?", (uid,))}
    often = {row["cid"] for row in q("select cid from often where uid=?", (uid,))} - followed
    marks = {row["vid"]: dict(row) for row in q("select * from marks where uid=?", (uid,))}
    rows = q(f"""select v.*, null as query from videos v join follows f on f.cid=v.cid and f.uid=?
                 where (v.published > ? or v.published is null) and v.live=0""", (uid, now - OLD_DAYS * 86400))
    rows += q(f"""select v.*, null as query from videos v join often o on o.cid=v.cid and o.uid=?
                  where (v.published > ? or v.published is null) and v.live=0""", (uid, now - FRESH_DAYS * 86400))
    rows += q("""select v.*, fd.query as query, fd.at as found_at from videos v join found fd on fd.vid=v.vid and fd.uid=?
                 where fd.at > ? and v.live=0""", (uid, now - FOUND_DAYS * 86400))
    more = [t for s in p["steer"] for t in s.get("more") or []]
    less = [t for s in p["steer"] for t in s.get("less") or []]
    try: mt, lt = topic_vecs(more), topic_vecs(less)
    except Exception: mt, lt, more, less = np.zeros((0, 768), np.float32), np.zeros((0, 768), np.float32), [], []
    # how each channel's videos went: finished and liked up, disliked down
    aff = {}
    cid_of = {row["vid"]: row["cid"] for row in q("select vid, cid from videos where vid in (select vid from marks where uid=?)", (uid,))}
    for k, m in marks.items():
        c = cid_of.get(k)
        if not c: continue
        s = (1.0 if m["done"] else 0) + (1.5 if m["rating"] == 1 else 0) - (2.0 if m["rating"] == -1 else 0) - (1.0 if m["less"] else 0)
        if not m["done"] and m["len"] > 300 and m["watched"] < 60: s -= 0.3
        aff[c] = aff.get(c, 0) + s
    min_views = 10 ** max(0.0, 3.5 - a * 0.35)
    cands, seen = [], {r["vid"] for r in q("select vid from mfound where uid=?", (uid,))}   # (music: its own shelf)
    for row in rows:
        v = dict(row)
        if v["vid"] in seen or v["vid"] in T["hist"]: continue   # (in the history: already watched on YouTube)
        seen.add(v["vid"])
        m = marks.get(v["vid"]) or {}
        if m.get("done") or m.get("hidden") or m.get("rating") == -1 or m.get("less"): continue
        if _blocked(v, r): continue
        mine = v["cid"] in followed or v["cid"] in often
        if not mine and (v["views"] or 0) < min_views: continue
        cands.append((v, m, mine, _vec(v.pop("emb"))))
    out = []
    for (v, m, mine, e), h in zip(cands, _history(T, [c[3] for c in cands], [c[0]["vid"] for c in cands])):
        score, why = 0.0, []
        if e is not None:
            if len(mt):
                sims = mt @ e; i = int(np.argmax(sims)); s = float(sims[i])
                score += 1.2 * (s - 0.45); v["topic"] = more[i] if s > 0.55 else None
                if s > 0.55: why.append((1.2 * (s - 0.45), "Because you asked for more " + more[i]))
            if len(lt):
                s = float(np.max(lt @ e))
                if s > 0.68: continue
                score -= 1.5 * max(0.0, s - 0.5)
            hs, bi, bs, ii = h
            lv = T["ilevel"][ii] if ii >= 0 else "normal"
            if lv == "off": continue
            d = _slider(hs, lv)
            score += d
            if ii >= 0: v["interest"] = T["iid"][ii]
            if bs > 0.72 and T["pt"][bi]: why.append((d + 0.01, _like(T, bi)))
            if lv == "more": why.append((d + 0.02, f"More {T['iname'][ii]}, as you asked"))
            elif lv == "normal" and ii >= 0: why.append((d, f"Because you watch {T['iname'][ii]}"))
        c = math.tanh(aff.get(v["cid"], 0) / 4) * 0.25
        score += c
        if c > 0.1: why.append((c, f"You often finish {v['channel']}'s videos"))
        if mine:
            age = (now - v["published"]) / 86400 if v["published"] else 60   # from the Videos tab only: older than the feed
            f = 0.3 * math.exp(-age / 5)
            if v["cid"] in followed and v["published"] and age > FRESH_DAYS:   # older: a few, through the interests and the channel's habits
                v["old"] = True; score += 0.02; why.append((0.04, f"From earlier on {v['channel']}"))
            elif v["cid"] in followed:
                score += 0.1 + f; why.append((f + 0.05, f"New from {v['channel']}" if age < 3 else "From a channel you follow"))
            else: score += 0.07 + f; why.append((f + 0.05, f"You often watch {v['channel']}"))   # in the history a lot, not followed
        else:
            score += 0.1 + 0.03 * math.log10((v["views"] or 0) + 1)
            if (v["duration"] or 0) > 3 * 3600 and not r["min_s"]: score -= 0.15   # hours of sleep sounds: only when asked
            why.append((0.04, "Something new" + (f": {v['query']}" if v.get("query") else "")))
        if m.get("pos", 0) > 30: score += 0.05
        v["score"] = round(score, 4); v["why"] = max(why)[1]; v["kind"] = "mine" if mine else "new"
        out.append(v)
    out.sort(key=lambda v: -v["score"])
    _ranked[uid] = (time.time(), out)
    return out

def _card(v, m=None):
    m = m or {}
    return {"id": v["vid"], "title": v["title"], "channel": v["channel"], "cid": v["cid"], "dur": v.get("duration"), "views": v.get("views"),
            "published": v.get("published"), "short": bool(v.get("short")), "why": v.get("why") or "", "kind": v.get("kind") or "",
            "pos": m.get("pos") or 0, "len": m.get("len") or 0, "later": bool(m.get("later")), "rating": m.get("rating") or 0}

def _cards(uid, vids):
    if not vids: return []
    marks = {r["vid"]: dict(r) for r in q(f"select * from marks where uid=? and vid in ({','.join('?' * len(vids))})", [uid, *vids])}
    rows = {r["vid"]: dict(r) for r in q(f"select * from videos where vid in ({','.join('?' * len(vids))})", vids)}
    return [_card(rows[v], marks.get(v)) for v in vids if v in rows]

def _spread(vs, n, per_channel=2):
    out, count = [], {}
    for v in vs:
        if count.get(v["cid"], 0) >= per_channel: continue
        count[v["cid"]] = count.get(v["cid"], 0) + 1; out.append(v)
        if len(out) >= n: break
    return out

_shown = {}    # uid -> (when, {vid: how many pulls it was already on Home})
_pulled = {}   # uid -> when a pull last started a channel check
SHOWN_S = 6 * 3600   # Home forgets what it showed after this long without a look

def _rotate(uid, vs, fresh):
    """A pull to refresh: the same scores, but videos Home already showed step back and the order loosens a little,
    so each pull brings others. A plain load keeps the order and only notes what was shown."""
    now = time.time()
    at, seen = _shown.get(uid) or (0, {})
    if now - at > SHOWN_S: seen = {}
    if not fresh: return vs, seen
    rnd = random.Random()
    key = {v["vid"]: v["score"] - 0.2 * min(seen.get(v["vid"], 0), 3) + rnd.uniform(0, 0.12) for v in vs}
    return sorted(vs, key=lambda v: -key[v["vid"]]), seen

def _note_shown(uid, vids, seen, fresh):
    seen = dict(seen)
    for v in vids: seen[v] = seen.get(v, 0) + 1 if fresh else max(seen.get(v, 0), 1)
    _shown[uid] = (time.time(), seen)

def home(uid, fresh=False):
    p = prefs(uid); a = p["adventurous"]
    if fresh:
        _ranked.pop(uid, None)   # videos the last channel check brought
        if time.time() - _pulled.get(uid, 0) > 600:   # and look for newer ones (at most every 10 minutes)
            _pulled[uid] = time.time()
            users.thread(lambda: (refresh_due(uid=uid), embed_missing(), _stale(uid)))
    vs, seen = _rotate(uid, ranked(uid), fresh)
    order = {v["vid"]: i for i, v in enumerate(vs)}
    marks = {r["vid"]: dict(r) for r in q("select * from marks where uid=?", (uid,))}
    card = lambda v: _card(v, marks.get(v["vid"]))
    mine = [v for v in vs if v["kind"] == "mine"]
    new = [v for v in vs if v["kind"] == "new"]
    # For you: the adventurous share of it is new (5 = half)
    n_new = round(24 * a / 10)
    per = max(2, math.ceil(24 / max(1, len({v["cid"] for v in vs}))))   # few channels: more from each
    slots = 24 - min(n_new, len(new))
    old = _spread([v for v in mine if v.get("old")], max(1, round(slots / 6)), 1)   # a few older ones among the new
    pick_new, pick_mine = _spread(new, n_new, per), old + _spread([v for v in mine if not v.get("old")], slots - len(old), per)
    for_you = sorted(pick_new + pick_mine, key=lambda v: order[v["vid"]])
    _note_shown(uid, [v["vid"] for v in for_you], seen, fresh)
    shelves = []
    cont = [r["vid"] for r in q("""select vid from marks where uid=? and pos > 30 and done=0 and hidden=0 and last > ?
                                   order by last desc limit 12""", (uid, time.time() - 30 * 86400))]
    if cont: shelves.append({"id": "continue", "title": "Continue watching", "videos": _cards(uid, cont)})
    if for_you: shelves.append({"id": "foryou", "title": "For you", "sub": "Picked by Karu from what you asked for", "videos": [card(v) for v in for_you[1:]]})
    followed = {r["cid"] for r in q("select cid from follows where uid=?", (uid,))}
    latest = sorted((v for v in mine if v["published"] and v["cid"] in followed and not v.get("old")), key=lambda v: -v["published"])[:24]   # (not often-watched ones)
    if latest: shelves.append({"id": "latest", "title": "New from your channels", "videos": [card(v) for v in latest]})
    if p["music_shelf"]:
        mv = music(uid, 16, fresh)
        if mv: shelves.append({"id": "music", "kind": "music", "title": "Music", "sub": "Music videos, from your music taste", "videos": mv})
        elif not p["music_steer"]: shelves.append({"id": "music", "kind": "music-setup", "title": "Music", "videos": [],
                                                   "sub": "Tell Karu what music you like: it gets its own section here, apart from your videos"})
    L = limits(uid, p)
    if p["shorts_shelf"] and not L["shorts_over"]:
        sh = shorts(uid, 12)
        if len(sh) >= 4: shelves.append({"id": "shorts", "kind": "shorts", "title": "Shorts", "sub": "Interesting ones, when you want to switch off a little", "videos": sh})
    shown, top, rows = {v["vid"] for v in for_you}, [i for i in _leading(uid) if i["level"] != "less"][:6], 0
    for i in random.Random(uid + _today()).sample(top, len(top)):   # the leading interests (not Less), a different few each day
        iv = _spread([v for v in vs if v.get("interest") == i["id"] and v["vid"] not in shown], 16, 2)
        if len(iv) < 3: continue
        shelves.append({"id": "i:" + i["id"], "title": "Because you watch " + i["name"], "videos": [card(v) for v in iv]}); rows += 1
        if rows == 3: break
    for t in list(dict.fromkeys(t for s in p["steer"] for t in s.get("more") or []))[:3]:
        tv = [v for v in vs if v.get("topic") == t][:16]
        if len(tv) >= 3: shelves.append({"id": "t:" + t, "title": "More " + t, "videos": [card(v) for v in tv]})
    fresh = [v for v in new if v["vid"] not in shown]
    if a > 0 and fresh: shelves.append({"id": "new", "title": "Something new", "sub": "From channels you don't follow yet", "videos": [card(v) for v in _spread(fresh, 16, 1)]})
    later = [r["vid"] for r in q("select vid from marks where uid=? and later is not null and done=0 order by later desc limit 30", (uid,))]
    if later: shelves.append({"id": "later", "title": "Watch later", "videos": _cards(uid, later)})
    n_follow = q("select count(*) n from follows where uid=?", (uid,))[0]["n"]
    return {"me": users.USERS.get(uid, uid), "uid": uid, "hero": card(for_you[0]) if for_you else None, "shelves": shelves,
            "following": n_follow, "steer": len(p["steer"]), "limits": L,
            "settings": {k: p[k] for k in ("autoplay", "sponsor", "adventurous", "shorts_shelf", "music_shelf")}}

def limits(uid, p=None):
    p = p or prefs(uid)
    row = q("select secs, shorts from watchlog where uid=? and day=?", (uid, _today()))
    used = (row[0]["secs"] if row else 0) / 60
    sused = ((row[0]["shorts"] or 0) if row else 0) / 60
    bed = False
    if p["bedtime"]:
        now = datetime.datetime.now(TZ).strftime("%H:%M")
        b, w = p["bedtime"], p["wake"] or "07:00"
        bed = (now >= b or now < w) if b > w else (b <= now < w)
    return {"daily_min": p["daily_min"], "used_min": round(used, 1), "bedtime": p["bedtime"], "wake": p["wake"], "bed_now": bed,
            "over": bool(p["daily_min"]) and used >= p["daily_min"],
            "shorts_min": p["shorts_min"], "shorts_used": round(sused, 1), "shorts_over": bool(p["shorts_min"]) and sused >= p["shorts_min"]}

def up_next(uid, vid, n=12):
    """After this one: the same channel's and the closest in meaning, from what Karu would pick anyway."""
    vs = [v for v in ranked(uid) if v["vid"] != vid]
    cur = q("select cid, emb from videos where vid=?", (vid,))
    if cur and cur[0]["emb"]:
        e = _vec(cur[0]["emb"])
        embs = {r["vid"]: _vec(r["emb"]) for r in q(f"select vid, emb from videos where vid in ({','.join('?' * len(vs))})", [v["vid"] for v in vs])} if vs else {}
        def near(v):
            ve = embs.get(v["vid"]); s = float(ve @ e) if ve is not None else 0.4
            return 0.5 * v["score"] + 2.0 * (s - 0.5) + (0.3 if v["cid"] == cur[0]["cid"] else 0)   # close to this one first
        vs = sorted(vs, key=lambda v: -near(v))
    return _spread(vs, n, 2)

# ================================================================ marks and time watched
def mark(uid, vid, **kw):
    x("insert or ignore into marks(uid, vid) values(?, ?)", (uid, vid))
    sets = ", ".join(f"{k}=?" for k in kw)
    x(f"update marks set {sets} where uid=? and vid=?", (*kw.values(), uid, vid))
    _stale(uid)

def watched(uid, vid, pos, length, add, ended=False, short=False):
    add = max(0.0, min(float(add or 0), 90.0))
    pos, length = max(0.0, float(pos or 0)), max(0.0, float(length or 0))
    x("insert or ignore into marks(uid, vid) values(?, ?)", (uid, vid))
    done = 1 if ended or (length and pos / length > 0.9) else 0
    x("update marks set pos=?, len=?, watched=watched+?, last=?, done=max(done, ?) where uid=? and vid=?",
      (0 if done else pos, length, add, time.time(), done, uid, vid))
    if length: x("update videos set duration=coalesce(duration, ?) where vid=?", (int(length), vid))
    if add: x("insert into watchlog(uid, day, secs, shorts) values(?, ?, ?, ?) on conflict(uid, day) do update set secs=secs+excluded.secs, shorts=shorts+excluded.shorts",
              (uid, _today(), add, add if short else 0))
    if done: _stale(uid)

def you(uid, days=7):
    days = 30 if days > 7 else 7
    start = (datetime.datetime.now(TZ) - datetime.timedelta(days=days - 1)).strftime("%Y-%m-%d")
    log_ = {r["day"]: r["secs"] for r in q("select day, secs from watchlog where uid=? and day >= ?", (uid, start))}
    each = []
    for i in range(days - 1, -1, -1):
        d = (datetime.datetime.now(TZ) - datetime.timedelta(days=i))
        k = d.strftime("%Y-%m-%d"); each.append({"day": k, "label": d.strftime("%a" if days == 7 else "%d"), "min": round(log_.get(k, 0) / 60, 1)})
    since = time.time() - days * 86400
    top = q("""select v.channel, v.cid, sum(m.watched) s, count(*) n from marks m join videos v on v.vid=m.vid
               where m.uid=? and m.last > ? and m.watched > 0 group by v.cid order by s desc limit 8""", (uid, since))
    hist = [r["vid"] for r in q("select vid from marks where uid=? and watched > 0 order by last desc limit 40", (uid,))]
    return {"days": days, "total_min": round(sum(log_.values()) / 60), "each": each,
            "channels": [{"name": r["channel"], "cid": r["cid"], "min": round(r["s"] / 60), "videos": r["n"]} for r in top],
            "history": _cards(uid, hist), "limits": limits(uid)}

# ================================================================ the background: feeds, vectors, nights
_kick = threading.Event()

def refresh_due(max_n=60, uid=None):
    """Followed channels whose feed is older than REFRESH_S (one profile's, or everyone's), oldest first."""
    w = " where uid=?" if uid else ""
    sql = f"""select c.cid from channels c where c.cid in (select cid from follows{w} union select cid from often{w})
              and c.checked < ? order by c.checked limit ?"""
    rows = q(sql, ((uid, uid) if uid else ()) + (time.time() - REFRESH_S, max_n))
    n = 0
    for r in rows:
        n += refresh_channel(r["cid"]); time.sleep(0.3)
    return len(rows)

def _night(uid):
    h = datetime.datetime.now(TZ).hour
    if not (NIGHT_HOURS[0] <= h < NIGHT_HOURS[1]): return False
    return _today(prefs(uid).get("found_at") or 1) != _today()

def _regroup_due(uid, now=None):
    """Once a week, at night, for people with history."""
    now = now or time.time()
    if not (NIGHT_HOURS[0] <= datetime.datetime.fromtimestamp(now, TZ).hour < NIGHT_HOURS[1]): return False
    return now - (prefs(uid).get("interests_at") or 0) > 7 * 86400 and bool(q("select 1 from history where uid=? limit 1", (uid,)))

def _regroup(uid):
    lock = _learn_lock(uid)
    if not lock.acquire(False): return
    try: build_interests(uid); build_often(uid); _stale(uid)
    finally: lock.release()

def _loop():
    time.sleep(45)
    try: _dates_backfill()
    except Exception as e: log.info("karu-tube: dates backfill: %s", str(e)[:200])
    while True:
        try:
            n = refresh_due()
            if n: embed_missing()
            for uid in users.USERS:
                if not _learn_lock(uid).locked() and _missing(uid): users.thread(learn, uid, name="karu-tube-learn")
            for uid in users.USERS:
                try:
                    if _night(uid): discover(uid); _shorts_safe(uid)
                    if _music_night(uid): _music_safe(uid)
                except Exception as e:
                    log.info("karu-tube: night discovery for %s: %s", uid, str(e)[:200])
            for uid in users.USERS:
                try:
                    if _regroup_due(uid): _regroup(uid)
                except Exception as e:
                    log.info("karu-tube: regrouping %s: %s", uid, str(e)[:200])
        except Exception as e:
            log.info("karu-tube: background: %s", str(e)[:200])
        _kick.wait(90); _kick.clear()

_started = [False]
def start():
    if _started[0]: return
    _started[0] = True
    db()
    threading.Thread(target=_loop, daemon=True, name="karu-tube").start()

# ================================================================ who's asking: Karu's tokens, or a phone's Karu-tube key
# A phone app (android/tube) gets its own key, good for /tube/v1/* only, by a 6-digit code made on Karu-tube's You tab
# (in a browser already signed in): the master Karu key never goes into the app. Keys are 256 random bits, kept hashed.
#
# On the internet (for a phone away from home): Tailscale Funnel forwards https://<your-server>.ts.net/tube/
# here, as /lite/ for Karu Music. From there only Karu-tube keys (kt_) work: Karu's own tokens (the keys to everything)
# are refused; an address that gets a key wrong FAIL_MAX times in FAIL_WINDOW is shut out for BAN_S (its own count,
# apart from Karu Music's); refusals are logged with the address. Where a request came from: address.py.
FAIL_MAX, FAIL_WINDOW, BAN_S = 8, 900, 3600
_fails, _banned, _flock = {}, {}, threading.Lock()

def _where(request):
    return address.where(request)   # (address, from the internet)

def _refuse(ip, internet, why):
    if not internet: return   # (the tailnet: as before, no count and no log)
    log.warning("karu-tube: refused (%s) from %s via funnel", why, ip or "?")
    if not ip or ip == "proxy": time.sleep(1); return   # no address to hold it against: just slow it down
    now = time.time()
    with _flock:
        f = [t for t in _fails.get(ip, []) if now - t < FAIL_WINDOW] + [now]
        _fails[ip] = f
        if len(f) >= FAIL_MAX:
            _banned[ip] = now + BAN_S; _fails.pop(ip, None)
            log.warning("karu-tube: %s shut out for %d min after %d wrong keys", ip, BAN_S // 60, len(f))

def _shut(request):
    """From the internet and shut out: 429."""
    ip, internet = _where(request)
    if internet:
        with _flock: until = _banned.get(ip, 0)
        if until > time.time(): raise HTTPException(429, "Too many wrong keys from here: try again in an hour")
    return ip, internet

def member(request: Request, authorization: str = Header(""), x_token: str = Header("")):
    ip, internet = _shut(request)
    tok = (x_token or authorization.removeprefix("Bearer ")).strip()
    uid = users.from_token(tok) if tok else None
    app = False
    if uid and internet:
        _refuse(ip, internet, "a Karu token through funnel")
        raise HTTPException(401, "Karu's own key doesn't work from the internet: connect this device with a code (You → Connect a phone)")
    if not uid and tok.startswith("kt_"):
        r = q("select id, uid from appkeys where hash=?", (hashlib.sha256(tok.encode()).hexdigest(),))
        if r:
            uid, app = r[0]["uid"], True
            x("update appkeys set last=? where id=?", (time.time(), r[0]["id"]))
    if not uid or uid not in users.USERS:
        if tok or internet: _refuse(ip, internet, "wrong key" if tok else "no key")
        raise HTTPException(401, "bad token")
    users.seen(uid, request)
    return {"id": uid, "name": users.USERS[uid], "app": app, "internet": internet}

PAIR_S, PAIR_FAILS = 600, 5
_pairs, _pair_fails, _plock = {}, [], threading.Lock()

def pair_code(uid):
    with _plock:
        now = time.time()
        for c in [c for c, (_, until) in _pairs.items() if until < now]: _pairs.pop(c, None)
        code = f"{secrets.randbelow(10**6):06d}"
        while code in _pairs: code = f"{secrets.randbelow(10**6):06d}"
        _pairs[code] = (uid, now + PAIR_S)
        return {"code": code, "until": int(now + PAIR_S)}

def pair(code, name=""):
    with _plock:
        now = time.time()
        _pair_fails[:] = [t for t in _pair_fails if now - t < PAIR_S]
        if len(_pair_fails) >= PAIR_FAILS: raise HTTPException(429, "Too many wrong codes: wait 10 minutes")
        hit = _pairs.pop(str(code or "").strip(), None)
        if not hit or hit[1] < now:
            _pair_fails.append(now); raise HTTPException(404, "That code isn't valid (or it's more than 10 minutes old)")
    uid = hit[0]
    tok = "kt_" + secrets.token_urlsafe(32)
    kid = secrets.token_hex(6)
    x("insert into appkeys(id, hash, uid, name, made, last) values(?, ?, ?, ?, ?, ?)",
      (kid, hashlib.sha256(tok.encode()).hexdigest(), uid, str(name or "A phone")[:60], now, now))
    log.info("karu-tube: a phone (%s) connected for %s", str(name or "")[:40], uid)
    return {"token": tok, "id": uid, "name": users.USERS[uid]}

_ANDROID = os.path.join(os.path.dirname(HERE), "android", "tube")
TUBE_APK = os.path.join(_ANDROID, "build", "outputs", "apk", "release", "tube-release.apk")
TUBE_NOTES = os.path.join(_ANDROID, "whatsnew.txt")

def app_version():
    """The built APK's versionCode/versionName (from the build's output-metadata.json) and what's new. Building is
    releasing: bump versionCode in android/tube/build.gradle, build, and the app offers the update."""
    try:
        with open(os.path.join(os.path.dirname(TUBE_APK), "output-metadata.json")) as f: el = json.load(f)["elements"][0]
        size = os.path.getsize(TUBE_APK)
    except (OSError, ValueError, KeyError, IndexError): raise HTTPException(404, "not built yet")
    try:
        with open(TUBE_NOTES) as f: notes = f.read().strip()[:2000]
    except OSError: notes = ""
    return {"versionCode": int(el.get("versionCode", 0)), "versionName": str(el.get("versionName", "")), "size": size,
            "built": int(os.path.getmtime(TUBE_APK)), "notes": notes, "url": "/tube/app/karu-tube.apk"}

# ================================================================ routes
def _vid(v):
    if not VID.match(v or ""): raise HTTPException(400, "not a video")
    return v

@router.get("/tube/v1/home")
def r_home(fresh: int = 0, me: dict = Depends(member)): return home(me["id"], bool(fresh))

@router.get("/tube/v1/search")
def r_search(request: Request, me: dict = Depends(member)):
    text = (request.query_params.get("q") or "").strip()[:120]
    if not text: return {"videos": []}
    try: vids = search(text, n=24)
    except Exception as e:
        log.info("karu-tube: search failed: %s", str(e)[:160]); raise HTTPException(502, "YouTube didn't answer. Try again in a moment.")
    p = prefs(me["id"]); r = rules(p)
    rows = {row["vid"]: dict(row) for row in q(f"select * from videos where vid in ({','.join('?' * len(vids))})", vids)} if vids else {}
    keep = [v for v in vids if v in rows and not _blocked(rows[v], r)]
    users.thread(embed_missing)
    return {"videos": _cards(me["id"], keep)}

@router.get("/tube/v1/video/{vid}")
def r_video(vid: str, me: dict = Depends(member)):
    _vid(vid)
    v = q("select * from videos where vid=?", (vid,))
    if not v:
        r = httpx.get("https://www.youtube.com/oembed", params={"url": f"https://www.youtube.com/watch?v={vid}", "format": "json"}, timeout=10)
        if r.status_code != 200: raise HTTPException(404, "That video isn't available.")
        o = r.json(); m = re.search(r"(UC[\w-]{22})", o.get("author_url") or "")
        _upsert({"vid": vid, "cid": m.group(1) if m else None, "channel": o.get("author_name") or "", "title": o.get("title") or ""})
        v = q("select * from videos where vid=?", (vid,))
    v = dict(v[0])
    m = q("select * from marks where uid=? and vid=?", (me["id"], vid))
    scored = next((s for s in ranked(me["id"]) if s["vid"] == vid), None)
    if scored: v["why"], v["kind"] = scored["why"], scored["kind"]
    card = _card(v, dict(m[0]) if m else None)
    ch = q("select name, thumb, subs from channels where cid=?", (v["cid"],))
    card["descr"] = (v.get("descr") or "")[:3000]
    card["following"] = bool(q("select 1 from follows where uid=? and cid=?", (me["id"], v["cid"])))
    card["channel_thumb"] = ch[0]["thumb"] if ch else None
    card["blocked"] = v["cid"] in prefs(me["id"])["block_channels"]
    card["has_summary"] = bool(q("select 1 from summaries where vid=?", (vid,)))
    card["next"] = [_card(n) for n in up_next(me["id"], vid)]
    return card

@router.post("/tube/v1/video/{vid}/summary")
def r_summary(vid: str, me: dict = Depends(member)):
    return summary(_vid(vid))

@router.get("/tube/v1/sponsor/{vid}")
def r_sponsor(vid: str, me: dict = Depends(member)):
    return {"segments": sponsor(_vid(vid)) if prefs(me["id"])["sponsor"] else []}

@router.get("/tube/v1/shorts")
def r_shorts(request: Request, me: dict = Depends(member)):
    """?skip=id,id: the next Shorts (those already in the feed left out)."""
    skip = [v for v in (request.query_params.get("skip") or "").split(",") if VID.match(v)][:300]
    return {"videos": shorts(me["id"], 20, skip), "limits": limits(me["id"])}

@router.post("/tube/v1/watch")
def r_watch(body: dict, me: dict = Depends(member)):
    watched(me["id"], _vid(body.get("id")), body.get("pos"), body.get("len"), body.get("add"), bool(body.get("ended")), bool(body.get("short")))
    return {"limits": limits(me["id"])}

@router.post("/tube/v1/mark")
def r_mark(body: dict, me: dict = Depends(member)):
    """{id, rating: 1|-1|0} | {id, later: true|false} | {id, hidden: true} | {id, less: true} ("less like this")"""
    vid = _vid(body.get("id")); uid = me["id"]
    if "rating" in body: mark(uid, vid, rating=max(-1, min(1, int(body["rating"]))))
    if "later" in body: mark(uid, vid, later=time.time() if body["later"] else None)
    if "hidden" in body: mark(uid, vid, hidden=1 if body["hidden"] else 0)
    if "less" in body: mark(uid, vid, less=1 if body["less"] else 0)
    users.thread(embed_missing)
    return {"ok": True}

@router.get("/tube/v1/channels")
def r_channels(me: dict = Depends(member)):
    rows = q("""select c.cid, c.name, c.thumb, c.subs, c.checked, c.error, f.added, f.source,
                (select max(published) from videos v where v.cid=c.cid) last
                from follows f join channels c on c.cid=f.cid where f.uid=? order by last is null, last desc, lower(c.name)""", (me["id"],))
    p = prefs(me["id"])
    blocked = q(f"select cid, name, thumb from channels where cid in ({','.join('?' * len(p['block_channels']))})", p["block_channels"]) if p["block_channels"] else []
    often = q("select cid, name, videos, last from often where uid=? and cid not in (select cid from follows where uid=?) order by rowid", (me["id"], me["id"]))
    often = [r for r in often if r["cid"] not in p["block_channels"]]
    return {"channels": [dict(r) for r in rows], "blocked": [dict(r) for r in blocked], "often": [dict(r) for r in often]}

@router.get("/tube/v1/interests")
def r_interests(me: dict = Depends(member)):
    return {"interests": interests(me["id"]), "learning": learning(me["id"]),
            "history": q("select count(distinct vid) n from history where uid=?", (me["id"],))[0]["n"]}

@router.post("/tube/v1/interests")
def r_set_interest(body: dict, me: dict = Depends(member)):
    if not isinstance(body, dict) or body.get("level") not in LEVELS or not isinstance(body.get("id"), str): raise HTTPException(400, "level: off, less, normal or more")
    if not x("update interests set level=? where uid=? and id=?", (body["level"], me["id"], body["id"])).rowcount: raise HTTPException(404, "no such interest")
    _stale(me["id"])
    return {"ok": True}

@router.get("/tube/v1/channels/find")
def r_find(request: Request, me: dict = Depends(member)):
    text = (request.query_params.get("q") or "").strip()[:200]
    if not text: return {"channels": []}
    try: found = find_channels(text)
    except Exception as e:
        log.info("karu-tube: find channel failed: %s", str(e)[:160]); raise HTTPException(502, "YouTube didn't answer. Try again in a moment.")
    mine = {r["cid"] for r in q("select cid from follows where uid=?", (me["id"],))}
    return {"channels": [{**c, "following": c["cid"] in mine} for c in found]}

@router.post("/tube/v1/channels")
def r_follow(body: dict, me: dict = Depends(member)):
    """{cid, name, thumb, follow: true|false} or {cid, block: true|false} (never show this channel)"""
    cid = body.get("cid") or ""
    if not CID.match(cid): raise HTTPException(400, "not a channel")
    uid = me["id"]
    if "block" in body:
        p = prefs(uid); bl = [c for c in p["block_channels"] if c != cid]
        if body["block"]: bl.append(cid); unfollow(uid, cid)
        p["block_channels"] = bl; save_prefs(uid, p)
        if body["block"]: x("insert into channels(cid, name, thumb) values(?, ?, ?) on conflict(cid) do nothing", (cid, body.get("name") or "", body.get("thumb")))
        return {"ok": True}
    if body.get("follow") is False: unfollow(uid, cid); return {"ok": True}
    follow(uid, cid, str(body.get("name") or "")[:120], body.get("thumb") if str(body.get("thumb") or "").startswith("https://") else None)
    users.thread(lambda: (refresh_channel(cid), embed_missing(), _stale(uid)))
    return {"ok": True}

@router.post("/tube/v1/channels/import")
async def r_import(request: Request, me: dict = Depends(member)):
    """The body: Takeout's .zip (up to 60 MB; subscriptions and watch history), or one history .json/.html, or subscriptions.csv."""
    raw = await request.body()
    if len(raw) > 60_000_000: raise HTTPException(413, "That file is too big: in Takeout, keep only YouTube's history and subscriptions.")
    uid = me["id"]
    def work():
        hist = tubetaste.parse_history(raw)
        # a bare history file holds channel ids too: they are not subscriptions
        chans = parse_takeout(raw) if raw[:2] == b"PK" or not hist else []
        if not chans and not hist:
            raise HTTPException(422, "No subscriptions or watch history in that file. In Takeout, choose YouTube → history and subscriptions.")
        added = sum(1 for cid, title in chans if follow(uid, cid, title, source="takeout"))
        h = None
        if hist:
            h = add_history(uid, hist)
            # the answer ("about N minutes") is there at once; a running job counts the new rows itself
            if _learn_lock(uid).acquire(False):
                try:
                    LEARN[uid] = {"stage": "vectors", "done": 0, "total": len(_missing(uid)), "at": time.time()}
                    users.thread(learn, uid, True, name="karu-tube-learn")
                except Exception: _learn_lock(uid).release(); raise
        return {"found": len(chans), "added": added, "history": h}
    res = await run_in_threadpool(work)
    _kick.set()
    return dict(res, learning=learning(uid))

@router.delete("/tube/v1/history")
def r_forget(me: dict = Depends(member)): return {"removed": forget_history(me["id"])}

@router.get("/tube/v1/learning")
def r_learning(me: dict = Depends(member)): return learning(me["id"])

@router.get("/tube/v1/channel/{cid}")
def r_channel(cid: str, me: dict = Depends(member)):
    if not CID.match(cid): raise HTTPException(400, "not a channel")
    ch = q("select * from channels where cid=?", (cid,))
    if not ch or not ch[0]["listed"]:
        try: refresh_channel(cid, force_list=True); users.thread(embed_missing)
        except Exception: pass
        ch = q("select * from channels where cid=?", (cid,))
    if time.time() - _deep.get(cid, 0) > DEEP_S: users.thread(_deep_list, cid)   # older videos, for next time
    latest, earlier = channel_videos(me["id"], cid)
    c = dict(ch[0]) if ch else {"cid": cid, "name": ""}
    return {"cid": cid, "name": c.get("name") or "", "thumb": c.get("thumb"), "subs": c.get("subs"),
            "following": bool(q("select 1 from follows where uid=? and cid=?", (me["id"], cid))),
            "blocked": cid in prefs(me["id"])["block_channels"], "videos": latest, "earlier": earlier}

@router.get("/tube/v1/prefs")
def r_prefs(me: dict = Depends(member)):
    p = prefs(me["id"])
    return {**{k: v for k, v in p.items() if k not in ("queries_at", "found_at", "music_at")}, "limits": limits(me["id"], p)}

@router.post("/tube/v1/prefs")
def r_set_prefs(body: dict, me: dict = Depends(member)):
    old = prefs(me["id"])["adventurous"]
    p = set_prefs(me["id"], body)
    if p["adventurous"] > old: users.thread(lambda: _discover_safe(me["id"]))   # more adventurous: go looking now
    return {**{k: v for k, v in p.items() if k not in ("queries_at", "found_at", "music_at")}, "limits": limits(me["id"], p)}

@router.post("/tube/v1/steer")
def r_steer(body: dict, me: dict = Depends(member)):
    return add_steer(me["id"], body.get("text"))

@router.delete("/tube/v1/steer/{sid}")
def r_unsteer(sid: str, me: dict = Depends(member)):
    p = prefs(me["id"]); p["steer"] = [s for s in p["steer"] if s.get("id") != sid]; save_prefs(me["id"], p)
    return {"ok": True}

@router.get("/tube/v1/music")
def r_music(fresh: int = 0, me: dict = Depends(member)): return {"videos": music(me["id"], 30, bool(fresh))}

@router.post("/tube/v1/music/steer")
def r_music_steer(body: dict, me: dict = Depends(member)):
    return add_music_steer(me["id"], body.get("text"))

@router.delete("/tube/v1/music/steer/{sid}")
def r_music_unsteer(sid: str, me: dict = Depends(member)):
    p = prefs(me["id"]); p["music_steer"] = [s for s in p["music_steer"] if s.get("id") != sid]; save_prefs(me["id"], p)
    return {"ok": True}

@router.get("/tube/v1/you")
def r_you(request: Request, me: dict = Depends(member)):
    return you(me["id"], int(request.query_params.get("days") or 7))

@router.post("/tube/v1/refresh")
def r_refresh(me: dict = Depends(member)):
    """Check this profile's channels now (in the background)."""
    users.thread(lambda: (refresh_due(uid=me["id"]), embed_missing(), _stale(me["id"])))
    return {"ok": True}

OWNER = "owner"

def _owner(me):
    """The owner with Karu's own token (on the tailnet): he may connect and disconnect devices for the others' profiles too."""
    return me["id"] == OWNER and not me.get("app")

@router.post("/tube/v1/pair")
def r_pair_code(body: dict = None, me: dict = Depends(member)):
    """A 6-digit code (10 minutes, once) that connects a phone's Karu-tube (the app, or the web page) to this profile;
    The owner may ask one for another profile ("for": its id)."""
    uid = (body or {}).get("for") or me["id"]
    if uid != me["id"] and not (_owner(me) and uid in users.USERS): raise HTTPException(403, "Only for your own profile")
    return {**pair_code(uid), "for": uid, "name": users.USERS[uid], "web": PUBLIC_URL + "/tube/"}

@router.get("/tube/v1/phones")
def r_phones(me: dict = Depends(member)):
    out = {"phones": [dict(r) for r in q("select id, name, made, last from appkeys where uid=? order by made", (me["id"],))]}
    if _owner(me):   # the others' devices, so the owner can connect (or disconnect) the partner's iPhone from here
        out["others"] = [{"id": u, "name": n, "phones": [dict(r) for r in q("select id, name, made, last from appkeys where uid=? order by made", (u,))]}
                         for u, n in users.USERS.items() if u != me["id"]]
    return out

@router.delete("/tube/v1/phones/{kid}")
def r_phone_off(kid: str, me: dict = Depends(member)):
    if _owner(me): x("delete from appkeys where id=?", (kid,))
    else: x("delete from appkeys where id=? and uid=?", (kid, me["id"]))
    return {"ok": True}

@public.post("/tube/pair")
def r_pair(request: Request, body: dict):
    """{code, name} from the app (or a browser) -> {token}: a Karu-tube-only key for the profile that made the code.
    A wrong code from the internet also counts toward that address's shut-out."""
    ip, internet = _shut(request)
    try: return pair(body.get("code"), body.get("name"))
    except HTTPException as e:
        if e.status_code == 404: _refuse(ip, internet, "wrong pairing code")
        raise

@public.get("/tube/app/version")
def r_app_version(): return app_version()

@public.get("/tube/app/karu-tube.apk")
def r_app_apk():
    if not os.path.exists(TUBE_APK): raise HTTPException(404, "not built yet: cd android && ./gradlew :tube:assembleRelease")
    return FileResponse(TUBE_APK, media_type="application/vnd.android.package-archive", filename="karu-tube.apk", headers={"Cache-Control": "no-cache"})

# ---------------- the page (tailnet only: not under /lite/, so Funnel doesn't reach it)
PAGE_CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: https://i.ytimg.com https://*.ytimg.com "
            "https://yt3.ggpht.com https://*.ggpht.com https://yt3.googleusercontent.com; frame-src https://www.youtube-nocookie.com; "
            "connect-src 'self'; frame-ancestors 'self'; base-uri 'none'; form-action 'none'; object-src 'none'")
PAGE_HEADERS = {"Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "strict-origin-when-cross-origin"}   # YouTube's embed refuses to play with no referrer (error 153)

@public.get("/tube")
def page_redirect(): return RedirectResponse("/tube/", status_code=308)

@public.get("/tube/")
def page():
    return FileResponse(os.path.join(HERE, "karutube.html"), media_type="text/html", headers={**PAGE_HEADERS, "Content-Security-Policy": PAGE_CSP})

PUBLIC_URL = config.PUBLIC_URL   # Funnel: /tube/ (see member)
ICONS = os.path.join(HERE, "karutube-icons")

@public.get("/tube/manifest.json")
def page_manifest():   # Add to Home Screen (Robin's iPhone): its own icon, full screen
    return {"name": "Karu-tube", "short_name": "Karu-tube", "start_url": "/tube/", "scope": "/tube/", "display": "standalone",
            "background_color": "#0a080c", "theme_color": "#0a080c",
            "icons": [{"src": f"/tube/icon-{n}.png", "sizes": f"{n}x{n}", "type": "image/png"} for n in (192, 512)]}

@public.get("/tube/icon-{size}.png")
def page_icon(size: int):
    if size not in (180, 192, 512): raise HTTPException(404)
    return FileResponse(os.path.join(ICONS, f"icon-{size}.png"), media_type="image/png", headers={"Cache-Control": "max-age=86400"})

@public.get("/tube/karutube.js")
def page_js():
    return FileResponse(os.path.join(HERE, "karutube.js"), media_type="application/javascript", headers=PAGE_HEADERS)
