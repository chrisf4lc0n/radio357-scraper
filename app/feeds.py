"""Per-show RSS feed builder (iTunes-compatible)."""
import html
import os
from datetime import datetime
from email.utils import format_datetime
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Europe/Warsaw")
FEED_BASE = os.environ.get("R357_FEED_BASE", "http://192.168.0.16:8096")


def build(slug, meta, items):
    """meta: {title, description, cover}; items: [{title, description, page, file, size, duration, guid, pubdate}]"""
    esc = lambda s: html.escape(s or "", quote=True)
    now = datetime.now(TZ)
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd">',
           "<channel>",
           f"<title>{esc(meta['title'])}</title>",
           f"<link>{esc(FEED_BASE)}</link>",
           f"<description>{esc(meta['description'])}</description>",
           "<language>pl</language>",
           "<generator>radio357-scraper</generator>",
           f"<lastBuildDate>{format_datetime(now)}</lastBuildDate>",
           f"<itunes:author>{esc(meta.get('author', 'Radio 357'))}</itunes:author>"]
    if meta.get("cover"):
        out += [f"<itunes:image href=\"{esc(meta['cover'])}\"/>",
                f"<image><url>{esc(meta['cover'])}</url><title>{esc(meta['title'])}</title><link>{esc(FEED_BASE)}</link></image>"]
    out += ["<itunes:explicit>false</itunes:explicit>",
            f"<itunes:summary>{esc(meta['description'])}</itunes:summary>"]
    for it in items:
        url = f"{FEED_BASE}/streams/{slug}/{os.path.basename(it['file'])}"
        out += ["<item>",
                f"<title>{esc(it['title'])}</title>",
                f"<description>{esc(it['description'])}</description>",
                f"<link>{esc(it['page'])}</link>",
                f"<guid isPermaLink=\"false\">{esc(it['guid'])}</guid>",
                f"<pubDate>{it['pubdate']}</pubDate>",
                f"<enclosure url=\"{esc(url)}\" type=\"audio/mpeg\" length=\"{it['size']}\"/>",
                f"<itunes:duration>{it['duration']}</itunes:duration>"]
        if meta.get("cover"):
            out.append(f"<itunes:image href=\"{esc(meta['cover'])}\"/>")
        out.append("</item>")
    out += ["</channel>", "</rss>"]
    path = os.path.join(os.environ.get("R357_DATA", "/data"), "streams", slug, "feed.xml")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(out))
    return path
