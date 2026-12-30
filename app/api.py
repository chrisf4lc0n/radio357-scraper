"""Web UI + API for the Radio 357 scraper."""
import json
import os
import re
from datetime import datetime

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

import epg
import feeds
import recorder

DATA = os.environ.get("R357_APP", "/app")
STREAMS = os.environ.get("R357_STREAMS", "/streams")
app = FastAPI(title="Radio 357 scraper")


def log(m):
    print(f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')} api: {m}", flush=True)


@app.get("/api/shows")
def api_shows():
    snap = epg.latest() or {"days": []}
    sel = recorder.load_selection()
    days = []
    for day in snap["days"]:
        days.append({"date": day["date"], "day": day["day"], "slots": [
            {**s, "selected": sel["shows"].get(s["slug"], {}).get("enabled", False)}
            for s in day["slots"]]})
    return {"fetched": snap.get("fetched"), "days": days,
            "global": sel.get("global", {}), "sel": sel.get("shows", {})}


@app.post("/api/selection")
async def api_selection(body: dict):
    sel = recorder.load_selection()
    changed = []
    for slug, cfg in body.get("shows", {}).items():
        entry = sel["shows"].setdefault(slug, {})
        if isinstance(cfg, dict):
            entry.update(cfg)
        else:
            entry["enabled"] = bool(cfg)
        changed.append(f"{slug}={entry.get('enabled')}")
    if "global" in body:
        sel["global"].update(body["global"])
        changed.append(f"global={body['global']}")
    os.makedirs(DATA, exist_ok=True)
    with open(recorder.SELECTION, "w") as f:
        json.dump(sel, f, ensure_ascii=False, indent=1)
    log("selection: " + ", ".join(changed))
    return {"ok": True}


@app.get("/api/record")
def api_record_status():
    return {"stopping": os.path.exists(recorder.STOPFLAG)}


@app.post("/api/record")
async def api_record(body: dict):
    if body.get("cmd") == "stop":
        open(recorder.STOPFLAG, "w").close()
        log("record: STOP requested (stopflag set)")
    else:
        if os.path.exists(recorder.STOPFLAG):
            os.remove(recorder.STOPFLAG)
        log("record: START requested (stopflag cleared)")
    return {"stopping": os.path.exists(recorder.STOPFLAG)}


@app.get("/api/episodes")
def api_episodes(slug: str):
    return recorder.load_items(slug)


@app.delete("/api/episode")
def api_delete_episode(slug: str, file: str):
    if not re.fullmatch(r"[a-z0-9-]+", slug or ""):
        return {"ok": False, "error": "bad slug"}
    d = os.path.join(STREAMS, slug)
    p = os.path.join(d, os.path.basename(file))
    if os.path.exists(p):
        os.remove(p)
    items = [it for it in recorder.load_items(slug) if it["file"] != os.path.basename(file)]
    with open(recorder.items_path(slug), "w") as f:
        json.dump(items, f, ensure_ascii=False, indent=1)
    log(f"episode deleted: {slug}/{os.path.basename(file)}")
    snap = epg.latest() or {"days": []}
    try:
        meta = json.load(open(os.path.join(show_dir(slug), "meta.json")))
    except Exception:
        meta = {"title": slug, "description": "", "cover": ""}
        for day in snap["days"]:
            for s in day["slots"]:
                if s["slug"] == slug:
                    meta = {"title": s["title"], "description": s.get("author", ""),
                            "cover": s.get("cover", ""), "author": s.get("author", "Radio 357")}
    feeds.build(slug, meta, items)
    if not items:
        d = os.path.join(STREAMS, slug)
        if os.path.isdir(d) and set(os.listdir(d)) <= {"feed.xml", "meta.json"}:
            import shutil
            shutil.rmtree(d)
            log(f"episode deleted: {slug} folder removed (empty)")
    return {"ok": True}


@app.delete("/api/episodes")
def api_delete_all_episodes(slug: str):
    import shutil
    if not re.fullmatch(r"[a-z0-9-]+", slug or ""):
        return {"ok": False, "error": "bad slug"}
    open(os.path.join(DATA, f"cancel-{slug}"), "w").close()
    removed = []
    for d in (os.path.join(STREAMS, slug), os.path.join(DATA, slug)):
        if os.path.isdir(d):
            shutil.rmtree(d)
            removed.append(d)
    log(f"all episodes deleted: {slug} (folders removed: {removed})")
    return {"ok": True}


@app.delete("/api/show")
def api_delete_show(slug: str):
    import shutil
    if not re.fullmatch(r"[a-z0-9-]+", slug or ""):
        return {"ok": False, "error": "bad slug"}
    open(os.path.join(DATA, f"cancel-{slug}"), "w").close()
    for d in (os.path.join(STREAMS, slug), os.path.join(DATA, slug)):
        if os.path.isdir(d):
            shutil.rmtree(d)
    sel = recorder.load_selection()
    sel["shows"].setdefault(slug, {})["enabled"] = False
    with open(recorder.SELECTION, "w") as f:
        json.dump(sel, f, ensure_ascii=False, indent=1)
    log(f"show removed: {slug} (dirs + selection cleared)")
    return {"ok": True}


@app.get("/api/status")
def api_status():
    sel = recorder.load_selection()
    out = []
    for slug, cfg in sel["shows"].items():
        if not cfg.get("enabled"):
            continue
        items = recorder.load_items(slug)
        ups = epg.upcoming(slug, 1)
        out.append({"slug": slug, "episodes": len(items),
                    "last": items[0]["date"] if items else None,
                    "next": ups[0][0].isoformat() if ups else None,
                    "feed": f"http://192.168.0.16:8096/{slug}/feed.xml"})
    return out


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(os.path.join(os.path.dirname(__file__), "web.html"))


app.mount("/streams", StaticFiles(directory=STREAMS), name="streams")
