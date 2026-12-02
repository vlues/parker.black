"""Reads private iCal feeds (Google 'secret address in iCal format' and/or an Apple iCloud shared-calendar link),
and publishes content/busy.dat containing only: busy now (0/1) and when that next changes. Nothing else leaves this job.
Events marked 'Free'/transparent, cancelled or all-day are ignored."""
import base64, datetime as dt, json, os, sys, urllib.request
import icalendar, recurring_ical_events

UTC = dt.timezone.utc
def log(m): print(m, flush=True)

def feeds():
    raw = os.environ.get("CAL_ICS_URL", "")
    urls = [u.strip().replace("webcal://", "https://") for u in raw.replace("\n", ",").split(",") if u.strip()]
    if not urls: log("No CAL_ICS_URL secret set; nothing to do."); sys.exit(0)
    return urls

def blocks(now):
    out = []
    for i, u in enumerate(feeds()):
        try:
            req = urllib.request.Request(u, headers={"User-Agent": "parker.black status"})
            cal = icalendar.Calendar.from_ical(urllib.request.urlopen(req, timeout=30).read())
        except Exception as e:  # never print the URL
            log(f"Calendar {i + 1}: could not read it ({type(e).__name__})"); continue
        n = 0
        for ev in recurring_ical_events.of(cal).between(now - dt.timedelta(days=1), now + dt.timedelta(days=8)):
            if str(ev.get("STATUS", "")).upper() == "CANCELLED" or str(ev.get("TRANSP", "")).upper() == "TRANSPARENT": continue
            s, e = ev.get("DTSTART"), ev.get("DTEND")
            if s is None: continue
            s = s.dt; e = e.dt if e is not None else s
            if not isinstance(s, dt.datetime): continue            # all-day events don't make you "busy"
            if s.tzinfo is None: s = s.replace(tzinfo=UTC)
            if not isinstance(e, dt.datetime): e = dt.datetime.combine(e, dt.time(), UTC)
            if e.tzinfo is None: e = e.replace(tzinfo=UTC)
            if e > s: out.append((s.astimezone(UTC), e.astimezone(UTC))); n += 1
        log(f"Calendar {i + 1}: {n} timed events in the window")
    out.sort(); merged = []
    for s, e in out:
        if merged and s <= merged[-1][1]: merged[-1][1] = max(merged[-1][1], e)
        else: merged.append([s, e])
    return merged

def state(now):
    m = blocks(now)
    for s, e in m:
        if s <= now < e: return 1, e
        if s > now: return 0, s
    return 0, None

K = "parker.black · void · 1".encode()
def enc(o):
    b = json.dumps(o, separators=(",", ":")).encode()
    return "pb1." + base64.b64encode(bytes(x ^ K[i % len(K)] ^ ((i * 151 + 7) & 255) for i, x in enumerate(b))).decode()
def dec(s):
    b = base64.b64decode(s.strip()[4:]); return json.loads(bytes(x ^ K[i % len(K)] ^ ((i * 151 + 7) & 255) for i, x in enumerate(b)))

def api(method, path, body=None):
    req = urllib.request.Request("https://api.github.com/repos/" + os.environ["REPO"] + path, method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": "Bearer " + os.environ["GH_TOKEN"], "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r: return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e: return e.code, {}

now = dt.datetime.now(UTC).replace(microsecond=0)
busy, nxt = state(now)
# round the next flip to 5 minutes so exact meeting times aren't published
if nxt is not None: nxt = (nxt + dt.timedelta(minutes=(-nxt.minute % 5))).replace(second=0)
data = {"b": busy, "n": nxt.isoformat().replace("+00:00", "Z") if nxt else None}
st, cur = api("GET", "/contents/content/busy.dat?ref=main")
old = None
if st == 200:
    try: old = dec(base64.b64decode(cur["content"]).decode())
    except Exception: old = None
log(f"now: {'busy' if busy else 'free'}; next change: {data['n'] or 'none in the next week'}")
if old and old.get("b") == data["b"] and old.get("n") == data["n"]:
    log("Unchanged; nothing published."); sys.exit(0)
data["u"] = now.isoformat().replace("+00:00", "Z")
body = {"message": "Status: " + ("busy" if busy else "free"), "content": base64.b64encode((enc(data) + "\n").encode()).decode(), "branch": "main"}
if st == 200: body["sha"] = cur["sha"]
st, _ = api("PUT", "/contents/content/busy.dat", body)
log("Published." if st in (200, 201) else f"Publishing failed ({st}).")
if st not in (200, 201): sys.exit(1)
api("POST", "/pages/builds")   # make sure Pages redeploys
