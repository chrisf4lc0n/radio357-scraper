"""Radio 357 EPG: scrape https://radio357.pl/ramowka/ into day/slot snapshots."""
import json
import os
import re
import html
import urllib.request
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Europe/Warsaw")
RAMOWKA = os.environ.get("R357_RAMOWKA", "https://radio357.pl/ramowka/")
DATA = os.environ.get("R357_DATA", "/data")


def http_get(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (radio357-scraper)"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def _nav_days(h):
    """[(date_label, day_abbr)] in schedule order from the nav swiper."""
    nav = h[h.find('id="scheduleNav"'):h.find('id="scheduleList"')]
    out = []
    for m in re.finditer(r'scheduleDate">([^<]+)</div>\s*<div class="scheduleDay">([^<]+)</div>', nav):
        out.append((m.group(1).strip(), m.group(2).strip()))
    return out


def _resolve(label, today):
    if label == "Dzisiaj":
        return today
    if label == "Jutro":
        return today + timedelta(days=1)
    if label == "Wczoraj":
        return today - timedelta(days=1)
    try:
        return datetime.strptime(f"{label}.{today.year}", "%d.%m.%Y").date()
    except ValueError:
        return None


def parse(h):
    today = datetime.now(TZ).date()
    days = _nav_days(h)
    list_html = h[h.find('id="scheduleList"'):]
    day_blocks = re.split(r'<div class="swiper-slide">', list_html)[1:]
    out = []
    for (label, abbr), block in zip(days, day_blocks):
        date = _resolve(label, today)
        slots = []
        for el in re.split(r'class="podcastElement', block)[1:]:
            tm = re.search(r'<span class="h2">(\d{2}:\d{2})</span>', el)
            href = re.search(r'href="(/podcasty/audycje/[^"]+)"', el)
            title = re.search(r'podcastSubTitle[^>]*>(.*?)</h3>', el, re.S)
            cover = re.search(r'<img[^>]+src="(https://media\.radio357\.pl/[^"]+)"', el)
            author = re.search(r'podcastAuthor[^>]*>([^<]+)', el)
            if not tm or not href:
                continue
            slug = href.group(1).rstrip("/").split("/")[-1]
            slots.append({
                "time": tm.group(1),
                "slug": slug,
                "title": html.unescape(re.sub(r"<[^>]+>", "", title.group(1))).strip() if title else slug,
                "cover": html.unescape(cover.group(1)) if cover else "",
                "author": html.unescape(author.group(1)).strip() if author else "",
            })
        if date and slots:
            out.append({"date": date.isoformat(), "day": abbr, "slots": slots})
    return out


def refresh():
    snap = parse(http_get(RAMOWKA))
    path = os.path.join(DATA, "data", "epg", f"epg-{datetime.now(TZ).date().isoformat()}.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump({"fetched": datetime.now(TZ).isoformat(timespec="seconds"), "days": snap}, f, ensure_ascii=False)
    return snap


def latest():
    d = os.path.join(DATA, "data", "epg")
    if not os.path.isdir(d):
        return None
    files = sorted(os.listdir(d))
    if not files:
        return None
    with open(os.path.join(d, files[-1])) as f:
        return json.load(f)


def upcoming(slug, n=4):
    """Next n (date, time, end_time) occurrences for slug from the latest snapshot."""
    snap = latest()
    if not snap:
        return []
    now = datetime.now(TZ)
    out = []
    days = sorted(snap["days"], key=lambda d: d["date"])
    for i, day in enumerate(days):
        for j, s in enumerate(day["slots"]):
            if s["slug"] != slug:
                continue
            dt = datetime.fromisoformat(f"{day['date']}T{s['time']}:00").replace(tzinfo=TZ)
            if dt <= now:
                continue
            nxt = day["slots"][j + 1]["time"] if j + 1 < len(day["slots"]) else None
            if nxt:
                end = datetime.fromisoformat(f"{day['date']}T{nxt}:00").replace(tzinfo=TZ)
            else:
                end = dt + timedelta(minutes=60)
            out.append((dt, end))
            if len(out) >= n:
                return out
    return out


if __name__ == "__main__":
    print(json.dumps(refresh(), ensure_ascii=False, indent=1)[:2000])
