"""EPG parser regression tests: new-year, midnight rollover, stale/empty rejection."""
import sys, os
from datetime import date, datetime
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
import epg

TZ = ZoneInfo("Europe/Warsaw")


def _page(days):
    """days: [(label, abbr, [(time, slug)])] -> ramowka-like HTML."""
    nav = "".join(f'<div class="scheduleDate">{l}</div><div class="scheduleDay">{a}</div>' for l, a, _ in days)
    body = ""
    for _, _, slots in days:
        els = "".join(
            f'<div class="podcastElement"><span class="h2">{t}</span>'
            f'<a href="/podcasty/audycje/{s}">x</a></div>' for t, s in slots)
        body += f'<div class="swiper-slide">{els}</div>'
    return f'<div id="scheduleNav">{nav}</div><div id="scheduleList">{body}</div>'


def test_new_year_resolve():
    assert epg._resolve("02.01", date(2026, 12, 31)) == date(2027, 1, 2)
    assert epg._resolve("30.12", date(2027, 1, 2)) == date(2026, 12, 30)


def test_midnight_rolls_to_next_day():
    html = _page([("20.12", "ND.", [("22:00", "show-a"), ("02:00", "show-b")])])
    out = epg.parse(html)
    slots = out[0]["slots"]
    assert slots[0]["air"] == "2026-12-20"
    assert slots[1]["air"] == "2026-12-21"


def test_unlinked_slot_kept():
    html = ('<div id="scheduleNav"><div class="scheduleDate">20.12</div><div class="scheduleDay">ND.</div></div>'
            '<div id="scheduleList"><div class="swiper-slide">'
            '<div class="podcastElement"><span class="h2">04:00</span></div>'
            '<div class="podcastElement"><span class="h2">06:00</span><a href="/podcasty/audycje/x">y</a></div>'
            '</div></div>')
    out = epg.parse(html)
    assert len(out[0]["slots"]) == 2
    assert out[0]["slots"][0]["slug"] == ""


def test_empty_page():
    assert epg.parse("") == []


def test_stale_page_rejected(tmp_path, monkeypatch):
    monkeypatch.setenv("R357_APP", str(tmp_path))
    monkeypatch.setattr(epg, "APP", str(tmp_path))
    stale = _page([("1.01", "ND.", [("06:00", "a")], )] * 6)
    monkeypatch.setattr(epg, "http_get", lambda u, timeout=30: stale)
    assert epg.refresh() is False
    assert not os.path.exists(os.path.join(str(tmp_path), "epg"))