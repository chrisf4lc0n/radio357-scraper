# Radio 357 Scraper

**Version 0.2.8.1** — prebuilt image on every tag: `ghcr.io/chrisf4lc0n/radio357-scraper:v0.2`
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
    image: ghcr.io/chrisf4lc0n/radio357-scraper:latest
    environment:
      R357_APP: /app
      R357_STREAMS: /streams
      R357_STREAM: https://stream.radio357.pl/
      R357_FEED_BASE: http://YOUR-HOST:8096
    volumes:
      - /path/to/app:/app
      - /path/to/streams:/streams
    restart: always
  radio357-web:
    image: ghcr.io/chrisf4lc0n/radio357-scraper:latest
    command: uvicorn api:app --host 0.0.0.0 --port 8096
    working_dir: /app
    volumes:
      - /path/to/app:/app
      - /path/to/streams:/streams
    ports:
      - "8096:8096"
    environment:
      R357_APP: /app
      R357_STREAMS: /streams
    restart: always
```

Or build from this repo locally (code is baked into the image, so no `./app` bind):

```yaml
services:
  radio357-scheduler:
    build: .
    command: python3 /app/recorder.py
    volumes:
      - ./app:/app
      - /path/to/streams:/streams
    environment:
      R357_APP: /app
      R357_STREAMS: /streams
      R357_STREAM: https://stream.radio357.pl/
      R357_FEED_BASE: http://YOUR-HOST:8096
    restart: always
  radio357-web:
    build: .
    command: uvicorn api:app --host 0.0.0.0 --port 8096
    working_dir: /app
    volumes:
      - ./app:/app
      - /path/to/streams:/streams
    ports:
      - "8096:8096"
    environment:
      R357_APP: /app
      R357_STREAMS: /streams
    restart: always
```

Env vars: `R357_APP` (code + config dir: py files, `items.json`, `epg/`,
`selection.json`), `R357_STREAMS` (recordings + `feed.xml`), `R357_STREAM` (live
stream URL), `R357_FEED_BASE` (base URL used inside feed enclosures — set to
whatever hosts the web container, including a reverse-proxy hostname).

## Use it

1. Open the UI, pick a day, tick the shows you want, optionally set a retention number.
2. Press **Record** — it persists the selection and starts the scheduler.
3. Copy the feed URL per show (or press **OPML** for all ticked shows) and subscribe in
   your podcast app / Audiobookshelf.
4. Recordings land in `<streams>/<slug>/`; metadata, EPG snapshots and selection
   live in `<app>/`; the feed updates itself after each airing.

![Radio 357 Scraper UI](example_image.png)

## Data layout

Two host dirs, bind-mounted as `/app` and `/streams`:

```
<app>/                      # code + config
├── *.py, web.html          # application code (bind overrides image copy)
├── <slug>/items.json       # episode metadata: title, desc, duration, cover
├── epg/epg-<date>.json     # daily ramowka snapshots
└── selection.json          # ticked shows + retention

<streams>/                  # recordings only
├── <slug>/<date>.mp3
└── <slug>/feed.xml         # per-show RSS (URL /streams/<slug>/feed.xml)
```

## Versioning rules

Semantic-ish, tag-driven; every tag builds the GHCR image.

- **Patch `v0.N.x`** — fixes and small UI tweaks (styling, labels, layout niggles,
  wrap widths) that change no behaviour, no env var, no feed format.
- **Minor `v0.N`** — new feature, new env var, or *additive* feed change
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
