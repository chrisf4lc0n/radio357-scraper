"""Scheduler daemon: record selected shows' EPG windows, scrape, build feeds, retain."""
import json
import os
import re
import socket
import subprocess
import time
from datetime import datetime, timedelta
from email.utils import format_datetime
from zoneinfo import ZoneInfo

import epg
import feeds
import shows

TZ = ZoneInfo("Europe/Warsaw")
APP = os.environ.get("R357_APP", "/app")
STREAMS = os.environ.get("R357_STREAMS", "/streams")
STREAM = os.environ.get("R357_STREAM", "https://stream.radio357.pl/")
SELECTION = os.path.join(APP, "selection.json")
STOPFLAG = os.path.join(APP, "STOP")


def log(m):
    print(f"[{datetime.now(TZ).isoformat(timespec='seconds')}] {m}", flush=True)


def load_selection():
    if os.path.exists(SELECTION):
        with open(SELECTION) as f:
            return json.load(f)
    return {"shows": {}, "global": {"max_episodes": None, "tail_min": 2}}


def show_dir(slug):
    d = os.path.join(STREAMS, slug)
    os.makedirs(d, exist_ok=True)
    return d


def items_path(slug):
    return os.path.join(APP, slug, "items.json")


def load_items(slug):
    p = items_path(slug)
    if os.path.exists(p):
        with open(p) as f:
            return json.load(f)
    return []


def record(path, seconds):
    tmp = path + ".part.mp3"
    slug = os.path.basename(os.path.dirname(path))
    host = STREAM.split("//", 1)[1].split("/")[0].split(":")[0]
    for i in range(5):
        try:
            socket.getaddrinfo(host, 443)
            break
        except OSError:
            log(f"rec pre-DNS {host} attempt {i+1} failed, retrying")
            time.sleep(2 * (i + 1))
    else:
        log(f"rec FAIL {os.path.basename(path)} pre-DNS {host} unresolvable")
        return False
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error",
           "-reconnect", "1", "-reconnect_streamed", "1", "-reconnect_delay_max", "10",
           "-i", STREAM, "-c", "copy", "-t", str(seconds), tmp]
    name = os.path.basename(path)
    log(f"rec start {name} window={seconds}s -> {tmp}")
    t0 = time.time()
    p = subprocess.Popen(cmd)
    last = t0
    while p.poll() is None:
        time.sleep(5)
        if os.path.exists(os.path.join(APP, f"cancel-{slug}")):
            log(f"rec cancelled {name} by UI delete")
            p.terminate()
            return False
        if time.time() - last >= 30:
            last = time.time()
            try:
                sz = os.path.getsize(tmp)
            except OSError:
                sz = 0
            log(f"rec {name} {sz/1e6:.1f} MB, {sz/(time.time()-t0)/1024:.0f} KB/s")
    rc = p.returncode
    if rc != 0 or not os.path.exists(tmp) or os.path.getsize(tmp) < 10000:
        if os.path.exists(tmp):
            os.remove(tmp)
        log(f"rec FAIL {name} rc={rc}")
        return False
    os.replace(tmp, path)
    log(f"rec done {name} rc=0 {os.path.getsize(path)} bytes, renamed from .part.mp3")
    return True


def probe(path):
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                            "-of", "csv=p=0", path], capture_output=True, text=True, timeout=30)
        return int(float(r.stdout.strip()))
    except Exception:
        return None


def postproc(slug, meta, dt, end, desc=""):
    """Scrape that day's episode, append item, apply retention, rebuild feed."""
    date_str = dt.strftime("%d.%m.%Y")
    hhmm = dt.strftime("%H%M")
    items = load_items(slug)
    if not any(it["date"] == date_str and it.get("time") == hhmm for it in items):
        iso = dt.strftime("%Y-%m-%d")
        match = next((e for e in shows.listing(slug) if e["date"] == date_str), None)
        if match:
            title, desc = match["title"] or meta["title"], shows.description(slug, match["id"]) or match.get("desc") or desc
            page, minutes = f"https://radio357.pl/podcasty/audycje/{slug}/odcinek/{match['id']}/", match["minutes"]
            guid = f"radio357-{slug}-{match['id']}-{hhmm}"
            generic = False
        else:
            log(f"{slug}: no site episode for {date_str}, generic item")
            title, page, minutes, guid = meta["title"], f"https://radio357.pl/podcasty/audycje/{slug}/", 60, f"radio357-{slug}-{iso}"
            generic = True
        fname = f"{iso}-{hhmm}.mp3"
        path = os.path.join(show_dir(slug), fname)
        items.append({"date": date_str, "time": hhmm, "title": f"{iso} — {title}", "description": desc,
                      "page": page, "file": fname, "size": os.path.getsize(path),
                      "duration": probe(path) or minutes * 60, "guid": guid,
                      "generic": generic,
                      "pubdate": format_datetime(dt)})
    def _iso(d):
        return d[6:10] + '-' + d[3:5] + '-' + d[0:2] if '.' in d else d
    items.sort(key=lambda x: (_iso(x["date"]), x.get("time", "")), reverse=True)
    sel = load_selection()
    cap = sel["shows"].get(slug, {}).get("max_episodes", sel["global"].get("max_episodes"))
    if cap:
        tests = [i for i in items if i["file"].startswith("test-") or "-test-" in i["guid"]]
        real = [i for i in items if i not in tests]
        for old in real[cap:]:
            p = os.path.join(show_dir(slug), old["file"])
            if os.path.exists(p) and not any(i["file"] == old["file"] for i in items[:cap]):
                os.remove(p)
                log(f"{slug}: retention pruned {old['file']}")
        items = tests + real[:cap]
    os.makedirs(os.path.dirname(items_path(slug)), exist_ok=True)
    with open(items_path(slug), "w") as f:
        json.dump(items, f, ensure_ascii=False, indent=1)
    with open(os.path.join(show_dir(slug), "meta.json"), "w") as f:
        json.dump(meta, f, ensure_ascii=False)
    feeds.build(slug, meta, items)
    log(f"{slug}: feed rebuilt, {len(items)} episodes")


def windows(sel):
    """[(start, end, slug, meta)] for enabled shows, from latest EPG."""
    snap = epg.latest()
    if not snap:
        return []
    out = []
    for day in snap["days"]:
        for s in day["slots"]:
            if not sel["shows"].get(s["slug"], {}).get("enabled"):
                continue
            dt = datetime.fromisoformat(f"{s.get('air', day['date'])}T{s['time']}:00").replace(tzinfo=TZ)
            out.append((dt, s))
    return out


def upgrade_generic(slug):
    """Re-scrape metadata for items recorded before the site listed the episode."""
    items = load_items(slug)
    ch = [it for it in items if it.get("generic") or not it.get("description") or "\r" in it.get("description", "")]
    if not ch:
        return
    snap = epg.latest() or {"days": []}
    for it in ch:
        match = next((e for e in shows.listing(slug) if e["date"] == it["date"]), None)
        if not match:
            continue
        it["description"] = shows.description(slug, match["id"]) or match.get("desc") or it.get("description", "")
        it["title"] = f"{it['date']} — {match['title']}" if match.get("title") else it["title"]
        if not it["description"]:
            iso = f"{it['date'][6:]}-{it['date'][3:5]}-{it['date'][0:2]}"
            it["description"] = next((s["desc"] for d in snap["days"] if d["date"] == iso for s in d["slots"] if s["slug"] == slug and s.get("desc")), "")
        it["description"] = re.sub(r"\r", "", it["description"])
        it["description"] = re.sub(r"[ \t]+", " ", it["description"])
        it["description"] = re.sub(r"\n\s*\n+", "\n", it["description"]).strip()
        it["page"] = f"https://radio357.pl/podcasty/audycje/{slug}/odcinek/{match['id']}/"
        it["guid"] = f"radio357-{slug}-{match['id']}"
        it["generic"] = False
        log(f"{slug}: upgraded generic item {it['file']}")
    with open(items_path(slug), "w") as f:
        json.dump(items, f, ensure_ascii=False, indent=1)
    try:
        meta = json.load(open(os.path.join(show_dir(slug), "meta.json")))
    except Exception:
        meta = {"title": slug, "description": "", "cover": "", "author": "Radio 357"}
    feeds.build(slug, meta, items)


def daemon():
    try:
        epg.refresh()
        log("startup EPG refresh done")
    except Exception as e:
        log(f"startup EPG refresh failed: {e}")
    last_ref = datetime.now(TZ)
    while True:
        if os.path.exists(STOPFLAG):
            time.sleep(10)
            continue
        sel = load_selection()
        for sl in sel["shows"]:
            if sel["shows"][sl].get("enabled"):
                try:
                    upgrade_generic(sl)
                except Exception as e:
                    log(f"upgrade_generic {sl} failed: {e}")
        snap = epg.latest()
        stale = not snap or max(d["date"] for d in snap["days"]) < datetime.now(TZ).date().isoformat()
        if stale or (last_ref and (datetime.now(TZ) - last_ref).total_seconds() > 3 * 3600):
            log("EPG snapshot missing, expired or older than 3h, fetching")
            try:
                epg.refresh()
                last_ref = datetime.now(TZ)
            except Exception as e:
                log(f"EPG fetch failed: {e}")
                time.sleep(3600)
                continue
        now = datetime.now(TZ)
        wins = [(dt, s) for dt, s in windows(sel) if dt > now - timedelta(minutes=15)]
        if not wins:
            log("no upcoming windows; sleeping 5m")
            time.sleep(300)
            continue
        wins.sort(key=lambda x: x[0])
        dt, s = wins[0]
        # end = next slot same day, else +60m
        day = next(d for d in epg.latest()["days"]
                   if any(x["time"] == s["time"] and x.get("air", d["date"]) == dt.date().isoformat() for x in d["slots"]))
        idx = next(i for i, x in enumerate(day["slots"]) if x["time"] == s["time"])
        nxt = next((x for x in day["slots"][idx + 1:] if x["time"] > s["time"]), None)
        end = (datetime.fromisoformat(f"{day['date']}T{nxt['time']}:00").replace(tzinfo=TZ)
               if nxt else dt + timedelta(minutes=60))
        tail = sel["shows"].get(s["slug"], {}).get("tail_min", sel["global"].get("tail_min", 2))
        secs = int((end - dt).total_seconds()) + tail * 60
        cover, desc = shows.show_meta(s["slug"])
        meta = {"title": s["title"], "description": desc, "cover": cover,
                "author": s.get("author", "Radio 357")}
        log(f"window {s['slug']} {dt} +{secs}s")
        time.sleep(max(0, (dt - now).total_seconds()))
        path = os.path.join(show_dir(s["slug"]), dt.strftime("%Y-%m-%d-%H%M") + ".mp3")
        cf = os.path.join(APP, f"cancel-{s['slug']}")
        if os.path.exists(cf):
            os.remove(cf)
        cancelled = False
        for attempt in range(3):
            if record(path, secs):
                break
            cf = os.path.join(APP, f"cancel-{s['slug']}")
            if os.path.exists(cf):
                os.remove(cf)
                log(f"{s['slug']}: cancelled by UI delete, skipping retries")
                cancelled = True
                break
            log(f"{s['slug']}: record attempt {attempt+1} failed")
            time.sleep(60)
        else:
            continue
        if cancelled:
            continue
        postproc(s["slug"], meta, dt, end, s.get("desc", ""))


if __name__ == "__main__":
    daemon()
