"""Scheduler daemon: record selected shows' EPG windows, scrape, build feeds, retain."""
import json
import os
import subprocess
import time
from datetime import datetime, timedelta
from email.utils import format_datetime
from zoneinfo import ZoneInfo

import epg
import feeds
import shows

TZ = ZoneInfo("Europe/Warsaw")
DATA = os.environ.get("R357_DATA", "/data")
STREAM = os.environ.get("R357_STREAM", "https://stream.radio357.pl/")
SELECTION = os.path.join(DATA, "data", "selection.json")
STOPFLAG = os.path.join(DATA, "STOP")


def migrate():
    """One-shot: old flat layout -> streams/ + data/."""
    import shutil, glob
    os.makedirs(os.path.join(DATA, "data"), exist_ok=True)
    for d in sorted(glob.glob(os.path.join(DATA, "*"))):
        if not os.path.isdir(d):
            continue
        slug = os.path.basename(d)
        if slug in ("streams", "data"):
            continue
        ad = os.path.join(d, "audio")
        if os.path.isdir(ad):
            nd = os.path.join(DATA, "streams", slug)
            os.makedirs(nd, exist_ok=True)
            for f in os.listdir(ad):
                shutil.move(os.path.join(ad, f), os.path.join(nd, f))
            os.rmdir(ad)
        ij = os.path.join(d, "items.json")
        if os.path.exists(ij):
            nd = os.path.join(DATA, "data", slug)
            os.makedirs(nd, exist_ok=True)
            shutil.move(ij, os.path.join(nd, "items.json"))
        fz = os.path.join(d, "feed.xml")
        if os.path.exists(fz):
            nd = os.path.join(DATA, "streams", slug)
            os.makedirs(nd, exist_ok=True)
            shutil.move(fz, os.path.join(nd, "feed.xml"))
        if not os.listdir(d):
            os.rmdir(d)
    if os.path.isdir(os.path.join(DATA, "epg")):
        shutil.move(os.path.join(DATA, "epg"), os.path.join(DATA, "data", "epg"))
    if os.path.exists(os.path.join(DATA, "selection.json")):
        shutil.move(os.path.join(DATA, "selection.json"), SELECTION)


def log(m):
    print(f"[{datetime.now(TZ).isoformat(timespec='seconds')}] {m}", flush=True)


def load_selection():
    if os.path.exists(SELECTION):
        with open(SELECTION) as f:
            return json.load(f)
    return {"shows": {}, "global": {"max_episodes": None, "tail_min": 2}}


def show_dir(slug):
    d = os.path.join(DATA, "streams", slug)
    os.makedirs(d, exist_ok=True)
    return d


def items_path(slug):
    return os.path.join(DATA, "data", slug, "items.json")


def load_items(slug):
    p = items_path(slug)
    if os.path.exists(p):
        with open(p) as f:
            return json.load(f)
    return []


def record(path, seconds):
    tmp = path + ".part.mp3"
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error",
           "-reconnect", "1", "-reconnect_streamed", "1", "-reconnect_delay_max", "10",
           "-i", STREAM, "-c", "copy", "-t", str(seconds), tmp]
    r = subprocess.run(cmd)
    if r.returncode != 0 or not os.path.exists(tmp) or os.path.getsize(tmp) < 10000:
        if os.path.exists(tmp):
            os.remove(tmp)
        return False
    os.replace(tmp, path)
    return True


def probe(path):
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                            "-of", "csv=p=0", path], capture_output=True, text=True, timeout=30)
        return int(float(r.stdout.strip()))
    except Exception:
        return None


def postproc(slug, meta, dt, end):
    """Scrape that day's episode, append item, apply retention, rebuild feed."""
    date_str = dt.strftime("%d.%m.%Y")
    items = load_items(slug)
    if not any(it["date"] == date_str for it in items):
        iso = dt.strftime("%Y-%m-%d")
        match = next((e for e in shows.listing(slug) if e["date"] == date_str), None)
        if match:
            title, desc = match["title"] or meta["title"], shows.description(slug, match["id"])
            page, minutes = f"https://radio357.pl/podcasty/audycje/{slug}/odcinek/{match['id']}/", match["minutes"]
            guid = f"radio357-{slug}-{match['id']}"
        else:
            log(f"{slug}: no site episode for {date_str}, generic item")
            title, desc, page, minutes, guid = meta["title"], "", f"https://radio357.pl/podcasty/audycje/{slug}/", 60, f"radio357-{slug}-{iso}"
        fname = f"{iso}.mp3"
        path = os.path.join(show_dir(slug), fname)
        items.append({"date": date_str, "title": f"{iso} — {title}", "description": desc,
                      "page": page, "file": fname, "size": os.path.getsize(path),
                      "duration": probe(path) or minutes * 60, "guid": guid,
                      "pubdate": format_datetime(dt)})
        items.sort(key=lambda x: x["date"], reverse=True)
    sel = load_selection()
    cap = sel["shows"].get(slug, {}).get("max_episodes", sel["global"].get("max_episodes"))
    if cap:
        for old in items[cap:]:
            p = os.path.join(show_dir(slug), old["file"])
            if os.path.exists(p):
                os.remove(p)
            log(f"{slug}: retention pruned {old['file']}")
        items = items[:cap]
    with open(items_path(slug), "w") as f:
        json.dump(items, f, ensure_ascii=False, indent=1)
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
            dt = datetime.fromisoformat(f"{day['date']}T{s['time']}:00").replace(tzinfo=TZ)
            out.append((dt, s))
    return out


def daemon():
    while True:
        if os.path.exists(STOPFLAG):
            time.sleep(10)
            continue
        sel = load_selection()
        if not epg.latest():
            log("no EPG snapshot, fetching")
            try:
                epg.refresh()
            except Exception as e:
                log(f"EPG fetch failed: {e}")
                time.sleep(3600)
                continue
        now = datetime.now(TZ)
        wins = [(dt, s) for dt, s in windows(sel) if dt > now]
        if not wins:
            log("no upcoming windows; sleeping 6h")
            time.sleep(6 * 3600)
            continue
        wins.sort(key=lambda x: x[0])
        dt, s = wins[0]
        # end = next slot same day, else +60m
        day = next(d for d in epg.latest()["days"] if d["date"] == dt.date().isoformat())
        idx = next(i for i, x in enumerate(day["slots"]) if x["time"] == s["time"])
        end = (datetime.fromisoformat(f"{day['date']}T{day['slots'][idx+1]['time']}:00").replace(tzinfo=TZ)
               if idx + 1 < len(day["slots"]) else dt + timedelta(minutes=60))
        tail = sel["shows"].get(s["slug"], {}).get("tail_min", sel["global"].get("tail_min", 2))
        secs = int((end - dt).total_seconds()) + tail * 60
        meta = {"title": s["title"], "description": s.get("author", ""), "cover": s.get("cover", ""),
                "author": s.get("author", "Radio 357")}
        log(f"window {s['slug']} {dt} +{secs}s")
        time.sleep(max(0, (dt - now).total_seconds()))
        path = os.path.join(show_dir(s["slug"]), dt.strftime("%Y-%m-%d") + ".mp3")
        for attempt in range(3):
            if record(path, secs):
                break
            log(f"{s['slug']}: record attempt {attempt+1} failed")
            time.sleep(60)
        else:
            continue
        postproc(s["slug"], meta, dt, end)


if __name__ == "__main__":
    migrate()
    daemon()
