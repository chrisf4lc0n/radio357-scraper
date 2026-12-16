# Radio 357 Scraper

**Version 0.2** — prebuilt image on every tag: `ghcr.io/chrisf4lc0n/radio357-scraper:v0.2`
(built by GitHub Actions on `v*` tags; `:latest` tracks the newest tag).

Unofficial recorder for [Radio 357](https://radio357.pl) live streams. It watches the
station's EPG, records the shows you tick at their air time, scrapes episode titles and
descriptions from the show pages, and publishes one RSS feed per show that any podcast
app (Audiobookshelf, AntennaPod, Podcast Addict…) can subscribe to. Recordings stay on
your machine; nothing is re-uploaded anywhere.

Not affiliated with Radio 357. If you love the station, support it:
<https://radio357.pl/lp/wesprzyj-radio-357/>

## What it does

- **EPG-driven scheduling** — scrapes <https://radio357.pl/ramowka/> daily into day/slot
  snapshots. Shows are matched by name, so a show that moves day or time is picked up
  automatically; no hardcoded schedules.
- **Recording** — ffmpeg copies the live stream (plain MP3, no re-encode) for the length
  of each selected window, into `<data>/<slug>/audio/<date>.mp3`.
- **Metadata** — after each recording it scrapes the show listing and the episode page
  for the real title, full description, duration and cover art, and stores them in
  `<data>/<slug>/items.json`.
- **Per-show RSS** — `feeds.py` builds an iTunes-compatible feed per show at
  `/<slug>/feed.xml` with enclosure, duration, description and cover.
- **Web UI** — day chips like the station's ramówka page, per-show tick + retention
  number, Copy button for the full feed URL (built from the address bar, so it works
  behind a reverse proxy), OPML export for bulk import, dark/light themes, and a
  Save button that persists the selection and starts/stops the scheduler.
- **Retention & delete** — per-show "keep last N episodes" (blank = unlimited),
  per-episode delete, per-show delete.

## Layout

```
app/
  epg.py       ramowka EPG scraper -> day/slot snapshots
  shows.py     per-show episode listing + episode page scraper
  feeds.py     per-show RSS builder
  recorder.py  scheduler daemon: sleep-until-window, record, postproc, retain
  api.py       FastAPI: /api/shows, /api/selection, /api/episodes,
               DELETE /api/episode, DELETE /api/show, /api/record, static UI
  web.html     the UI
Dockerfile     python:3.12-slim + ffmpeg
docker-compose.yml
```

## Run it

Easiest: pull the prebuilt image and point the compose at it —

```yaml
services:
  radio357-scheduler:
    image: ghcr.io/chrisf4lc0n/radio357-scraper:v0.1
    volumes:
      - /path/to/data:/data
    environment:
      R357_DATA: /data
      R357_STREAM: https://stream.radio357.pl/
      R357_FEED_BASE: http://YOUR-HOST:8096
    restart: always
  radio357-web:
    image: ghcr.io/chrisf4lc0n/radio357-scraper:v0.1
    command: uvicorn api:app --host 0.0.0.0 --port 8096
    volumes:
      - /path/to/data:/data
    ports:
      - "8096:8096"
    environment:
      R357_DATA: /data
    restart: always
```

Or build locally / paste the no-build compose into a Portainer stack:

```yaml
services:
  radio357-scheduler:
    image: python:3.12-slim
    command: sh -c "apt-get update && apt-get install -y ffmpeg && pip install fastapi uvicorn requests && python /app/recorder.py"
    volumes:
      - ./app:/app
      - /path/to/data:/data
    environment:
      R357_DATA: /data
      R357_STREAM: https://stream.radio357.pl/
      R357_FEED_BASE: http://YOUR-HOST:8096
    restart: always
  radio357-web:
    image: python:3.12-slim
    command: sh -c "apt-get update && apt-get install -y ffmpeg && pip install fastapi uvicorn requests && uvicorn api:app --host 0.0.0.0 --port 8096"
    volumes:
      - ./app:/app
      - /path/to/data:/data
    ports:
      - "8096:8096"
    environment:
      R357_DATA: /data
    restart: always
```

Env vars: `R357_DATA` (recordings + feeds root), `R357_STREAM` (live stream URL),
`R357_FEED_BASE` (base URL used inside feed enclosures — set to whatever hosts the web
container, including a reverse-proxy hostname).

## Use it

1. Open the UI, pick a day, tick the shows you want, optionally set a retention number.
2. Press **Save** — it persists the selection and starts the scheduler.
3. Copy the feed URL per show (or press **OPML** for all ticked shows) and subscribe in
   your podcast app / Audiobookshelf.
4. Recordings land in `<data>/streams/<slug>/`; metadata, EPG snapshots and
   selection live under `<data>/data/`; the feed updates itself after each airing.
   Existing installs migrate automatically on first start of the new image.

## Data layout

```
<data>/
├── streams/<slug>/<date>.mp3     # recordings, one per airing
├── streams/<slug>/feed.xml       # per-show RSS (URL /streams/<slug>/feed.xml)
└── data/
    ├── <slug>/items.json         # episode metadata: title, desc, duration, cover
    ├── epg/epg-<date>.json       # daily ramowka snapshots
    └── selection.json            # ticked shows + retention
```

Old flat installs (`<slug>/audio/`, top-level `epg/`, `selection.json`) migrate
automatically on first start of the v0.2 image.

## Versioning rules

Semantic-ish, tag-driven; every tag builds the GHCR image.

- **Patch `v0.1.x`** — fixes that change no behaviour, no env var, no feed format.
- **Minor `v0.N`** — new feature, UI change, new env var, or *additive* feed change
  (new field). Bump when the change is user-visible or operational.
- **Major `vN.0`** — breaking change: feed field removed/renamed, env var renamed or
  dropped, data layout migration required.
- **`v1.0`** — stability contract: feed schema, env vars and data layout frozen, and
  the stack has run unattended for 30 days with at least one full recording cycle.

Bump rule: commit the version-line change in the same commit as the tag; never tag
without the README version line matching.

## Credits

Code solely created with [Qwen4-35B-A3B-Unbound](https://huggingface.co/nokeepai/Qwen4-35B-A3B-Unbound)
by [Hermes Agent](https://hermes-agent.nousresearch.com)
running on the [Avalon](https://github.com/freriadoc/Avalon) engine. No hand-written
lines beyond prompts.

## Legal

Code is yours to licence. Recordings are for **private and domestic use** only — in the
UK that is the CDPA 1988 s.70 time-shift exception (record in domestic premises, listen
at a more convenient time); do not commit or redistribute the audio. "Radio 357" and the
logo are used nominatively to identify the source; no affiliation implied.
