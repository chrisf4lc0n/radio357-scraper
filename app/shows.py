"""Radio 357 show scraper: episode listing + full description per episode page."""
import html
import re
import urllib.request

BASE = "https://radio357.pl/podcasty/audycje/"


def http_get(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (radio357-scraper)"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def listing(slug):
    """[{id, date dd.mm.yyyy, minutes, title, author}] newest-first for a show."""
    h = http_get(BASE + slug + "/")
    chunks = re.split(r'data-podcastid="(\d+)"', h)
    eps = []
    for i in range(1, len(chunks), 2):
        eid, body = chunks[i], chunks[i + 1]
        m = re.search(r'podcastTime">\s*([0-9]{2}\.[0-9]{2}\.[0-9]{4}),\s*(\d+)', body)
        t = re.search(r'podcastSubTitle[^>]*>(.*?)</h3>', body, re.S)
        a = re.search(r'podcastAuthor[^>]*>\s*(?:<[^>]+>\s*)*([^<]+)', body)
        if not m:
            continue
        eps.append({"id": eid, "date": m.group(1), "minutes": int(m.group(2)),
                    "title": html.unescape(re.sub(r"<[^>]+>", "", t.group(1))).strip() if t else "",
                    "author": html.unescape(a.group(1)).strip() if a else ""})
    return eps


def show_meta(slug):
    """(cover_url, description) from the show's own page."""
    try:
        html = http_get(f"https://radio357.pl/podcasty/audycje/{slug}/")
    except Exception:
        return "", ""
    cover = ""
    for m in re.finditer(r'<img[^>]+src="(https://media\.radio357\.pl/[^"]+)"', html):
        u = m.group(1)
        if "social_" not in u and "placement/" not in u:
            cover = u
            break
    desc = ""
    m = re.search(r'id="descWrap">(.*?)</div>', html, re.S)
    if m:
        desc = re.sub(r'<[^>]+>', '', m.group(1)).strip()
    return cover, desc


def description(slug, eid):
    try:
        h = http_get(f"{BASE}{slug}/odcinek/{eid}/")
    except Exception:
        return ""
    m = re.search(r'id="descWrap">(.*?)</div>', h, re.S)
    if not m:
        return ""
    txt = re.sub(r"<br\s*/?>", "\n", m.group(1))
    txt = re.sub(r"</p>", "\n", txt)
    txt = re.sub(r"<[^>]+>", "", txt)
    return html.unescape(txt).strip()
