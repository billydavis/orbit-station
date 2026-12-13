# Orbit Station plan

New firmware built around OrbIt alone. It drives five round GC9A01 screens from an
ESP32-S3 (N16R8) and is controlled only through the orbit-api; there are no buttons.
It is spun off from [info-orbs](https://github.com/brettdottech/info-orbs), so it is
AGPL-3.0.

## What carries over from info-orbs

- **orbit-api v1**, unchanged, so existing clients keep working.
- **The control designs:** time, analogClock, gauge, sysMonitor, weather, ticker,
  custom, countdown, screensaver, blank.
- **The persistence rule:** settings are saved, live data never goes to flash.
  Layout goes in NVS (about 8 KB spare), large payloads (drawings, images) go to
  LittleFS files, and a file is written only when it changes.

## What doesn't carry over

- The widget system, buttons, and `config.h` feature switches. 16 MB of flash
  holds every control.
- TFT_eSPI and `ScreenManager`. LovyanGFX replaces them; it's proven on the bench.
- Makapix memory limits (128 px cap, first frame only).

## Hardware during development

Breadboard rig: Lonely Binary ESP32-S3 N16R8 on the screw terminal base, five
screens on about 20 cm cables, screens powered from their own AMS1117 3.3 V
module fed from 5 V. Serial goes over native USB (`ARDUINO_USB_CDC_ON_BOOT=1`).

| Signal | GPIO |
|---|---|
| SCLK | 12 |
| MOSI | 11 |
| DC | 13 |
| RST (shared by all screens) | 14 |
| CS, screens 1 to 5 | 10, 9, 8, 17, 16 |
| Sense (not wired yet) | 42, 41, 40, 39, 38 |

SPI runs at 40 MHz; 80 MHz fails on the breadboard.

## Display design

Each screen gets its own 240×240 picture (sprite) in PSRAM. A control draws its
whole picture there. A sender on the other core finds which 16×16 tiles changed
and sends only those. This is the bench's mode 5 approach, which reached about
37 frames/s per screen on all five.

Lessons from the bench that must be built in:

1. With manual CS, call `lcd.waitDMA()` before switching CS. `waitDisplay()` does
   nothing for LCD panels.
2. Never call `lcd.init()` a second time; it restarts the SPI bus. To re-init,
   pulse RST, wait 150 ms, resend the panel's init commands (through a
   `Panel_GC9A01` subclass), then set inversion and `setRotation(0)`.
3. After any reset or re-init, send one whole frame before changed-tiles-only
   updates.
4. Don't set both `cfg.invert` and `invertDisplay(true)`; they cancel out.
5. Don't DMA whole frames straight from PSRAM while the other core draws into
   PSRAM. Copy them through an internal-RAM DMA buffer in 20-line bands.
6. A long-running task must yield (`vTaskDelay(1)`) at least every ~100 ms.
   On core 0 the idle task starves and the watchdog reboots the board; on
   core 1 a busy sender at a higher priority than `loop()` silenced serial
   completely (found in phase 1).
7. LovyanGFX remembers the last drawing window it sent and skips re-sending
   it. Each screen has its own window, so forget it on every CS switch
   (`PanelGC9A01::forgetWindow()`), or partial updates land in the wrong place.

## Phase 1 results

Tile diff with a fingerprint per 16×16 tile (no second copy of each screen):
about 26 frames/s per screen on all five with the test animation redrawing
whole pictures, about 26% of each frame sent. Comparing two full copies of
each picture managed only 19. Paused (nothing changes, nothing sent) it
reaches 32, the limit of redrawing five whole pictures on core 0. The bench's
37 came from redrawing and sending only the changed boxes without comparing.
If a control ever needs more, let it pass the areas it changed to `endFrame()`.

Re-init one screen at a time through its own CS, without the shared RST, so the
others don't blank.

## Phases

Each phase ends with a check on the rig before the next one starts.

| # | Phase | Done when |
|---|---|---|
| 0 | **Skeleton.** Repo, PlatformIO set up for the N16R8, pin map, boot log | It builds, boots and logs over USB |
| 1 | **Display core.** Five-screen driver with the bench lessons, PSRAM pictures, tile-diff sender on the other core, per-screen re-init | A test animation matches the bench speed; re-init and replugging are clean |
| 2 | **WiFi, setup and recovery.** Setup hotspot when no WiFi is saved, `orbit.local`, updates over WiFi | Set up from a phone; update over WiFi without USB |
| 3 | **API and saving.** orbit-api v1 endpoints, layout in NVS, `blank` and `time` controls, settings over the API (timezone, API keys) | Screens set over the API survive a restart; value-only updates never write flash |
| 4 | **Port the controls** in batches: clocks and gauge; custom, sysMonitor, countdown; screensaver, weather, ticker | Each batch checked on the screens |
| 5 | **Images and animation.** Makapix-style control: fetch or upload, decode PNG, GIF and WebP into PSRAM, play animations | Full-size animations play smoothly |
| 6 | **Hardening.** Watchdog, memory monitoring, periodic screen re-init, error reporting | A day-long run stays clean |

## Phase 2 results

- **Setup:** with no saved WiFi the board opens the hotspot `OrbitStation-xx`
  (last MAC byte); WiFiManager's page saves the network. If the saved network
  can't be reached for 3 minutes the hotspot reopens for 5, then it tries again.
- **Name:** `orbit-station-xx.local`, advertised as `_http._tcp` (Command Center
  also needs the `orbit` TXT record, added with the API in phase 3).
- **Updates over WiFi:** `pio run -e s3-ota -t upload --upload-port <name or IP>`.
  The board connects back to the PC on TCP 47269, so the PC firewall must allow it.
- **Factory reset:** three power-ups in a row, each under 10 s. Only power-on
  resets count, so crashes, brownouts and flasher resets can't trigger it.
- **Mesh networks:** one eero node refused the ESP32-S3 every time (reason 2)
  while another accepted it. After 4 refusals the board scans for every access
  point with the saved name and tries them strongest first; the one that works
  is saved with the network, so restarts go straight to it.
- **Power:** WiFi's current bursts need a solid 3.3 V. Never tie the board's
  3V3 to another regulator's output; screens get their own supply. One board's
  regulator was damaged on the bench (runs fine with WiFi off, browns out with
  it on). The PCB needs bulk capacitance (~470–1000 µF) on its 5 V input.

## Phase 3 results

- **orbit-api v1** at `/orbit/api/v1`: `GET`/`POST /screens`, `GET`/`POST
  /screens/{n}`, `GET /capabilities`, with info-orbs' shapes, status codes and
  error messages. Controls orbit-api defines but this build doesn't have yet
  answer 501, not 400. A bulk write with a bad entry changes nothing.
- **Board-wide:** `GET /api/v1/system` and `GET /api/v1/capabilities` (what
  Command Center reads; OrbIt is the one "widget"), and `GET`/`POST
  /api/v1/settings` for `timezone`, `units` and the weather and ticker API
  keys (reported masked). The `_http._tcp` mDNS service carries
  `orbit=/orbit/api/v1/screens` for discovery.
- **Controls are classes** (`orbit/Control.h`): `parse` checks and normalises
  params, `draw` paints the whole picture, `stripLive` removes live readings
  before saving, `refreshMs` says how often it changes by itself. A render
  task on core 0 draws each screen when its config changes or its refresh
  time comes round; the display core sends only what changed.
- **Saving:** the layout is one JSON blob in NVS (`orbit`/`layout`), written
  only when its saved form changes; checked on the board (identical writes
  don't touch flash, a change writes once, a restart restores everything).
- **Time:** SNTP once online, timezone by IANA name through `assets/zones.csv`
  built into the firmware (or a POSIX rule given directly); no API key.
- **Text:** Roboto through OpenFontRender, drawn into each screen's picture,
  with info-orbs' sizes and scaling, so ported controls look the same.
- **Screen 1** shows the network status while the board isn't online and
  for 15 s after it comes online; otherwise its own control.

## Phase 4 results

- **Batch 1:** `analogClock`, `gauge` (value never saved). Shared param
  helpers in `orbit/Control.cpp` (colours as RGB565 or info-orbs' names).
- **Batch 2:** `sysMonitor` (all readings live, only `center` saved),
  `countdown` (commands checked against the screen's state; never saved: the
  screen is saved, and restored on `stop`, as what it showed before) and
  `custom` (WebDataWidget drawings; saved to `/orbit-draw{n}.json` on LittleFS
  only when the drawing changes; overlay frames never touch flash). Each
  custom screen keeps its accumulated picture in PSRAM so overlays build on
  it; the display core's own pictures are always a frame behind.
- The control interface grew optional hooks for this: `parseWrite` (sees
  the screen's current state), `applied`, `report` (live state in GET),
  `saved()` and `savedInFile()`.
- **Batch 3:** `screensaver` (asteroids, matrix, warp, orrery, radar, cycle;
  the old `asteroids` control is an alias), `weather` (Visual Crossing, a
  location per screen, dark mode only) and `ticker` (twelvedata, 5-minute
  floor), plus `POST /screens/{n}/refresh` and `POST /weather/preview`. API
  keys and the default weather location come from `/api/v1/settings`; no key
  is built into the firmware. Fetching runs in its own task (`data/Feeds`)
  and only for what a screen shows; readings are never saved.
- **Speed:** with all five effects on screen, about 19.5 frames/s each
  (target 20); every effect draws in 5-8 ms. The render loop keeps each
  screen on a steady cadence and sleeps only until the next one is due (a
  fixed 20 ms sleep had capped everything near 15 fps). The radar's 3°
  afterglow slices are triangles: as pie-slice arcs they took 55-72 ms.

## Phase 5 results

- **`makapix` control:** pixel art from Makapix Club through its HTTPS
  player API (fabkury/makapix `docs/http-api/player-rpc.md`). Params:
  `channel`, `user`, `hashtag`, `sort` (random by default), `changeSeconds`.
  Screens on one feed each get a different artwork; views are reported (at
  most one per 5 s).
- **Pairing without keys:** the board provisions itself, shows the
  registration code on the screen, polls until it's registered, then keeps
  its player key and token in NVS (masked in `GET /api/v1/makapix`;
  `POST /api/v1/makapix/forget` starts over). A rejected token is renewed
  with the player key. Provisioning only starts once a screen shows Makapix.
- **Decoding** (`makapix/Artwork`): PNG (PNGdec), GIF with disposal
  (AnimatedGIF), still and animated WebP (libwebp vendored from the
  info-orbs Makapix branch, decode and demux only) and BMP, into RGB565
  frames in PSRAM at the art's own size; transparency on black. 1 MB budget
  per artwork; posts over it are skipped before download, using the size and
  frame count Makapix reports. Checked with stills from 16x16 to 64x64 and
  animations up to 91 frames (64x64) and 32 frames (128x128).
- **Playback:** nearest-neighbour, `fit` per screen: `crisp` (default, the
  largest whole multiple, centred; 256x256 shrinks to 240) or `fill` (covers
  the whole screen, long edges trimmed, pixels may be slightly uneven). Each
  screen redraws at its art's frame rate.
- **Internal RAM:** HTTPS needs two pieces of internal RAM of about 17 KB each
  per connection (mbedTLS's in and out buffers), plus about 10 KB for the
  handshake. Small allocations had fragmented it until TLS failed with 80 KB
  nominally free, so allocations above 256 bytes now go to PSRAM
  (`heap_caps_malloc_extmem_enable`), and HTTPS connections take turns
  (`net::HttpsTurn`). Free internal RAM went from a 19.7 KB low point to
  108 KB; `/api/v1/system` reports `largestFreeBlock`.

## Phase 6 results

- **Watchdog** (`core/Health`): the display sender, renderer, feeds and
  Makapix tasks beat as they work (deadlines 10 s, 10 s, 120 s, 180 s; the
  network tasks block on long downloads). A silent task makes the board
  record why and restart. The Arduino loop is on the hardware watchdog,
  paused during updates over WiFi. The reason survives the restart (RTC
  memory) and shows in `/api/v1/system` (`lastRestart`,
  `lastRestartDetail`). Checked with serial `z`, which freezes the renderer:
  restart after 10 s, reason kept.
- **Memory watch:** internal RAM too short or too fragmented for an HTTPS
  connection (both TLS buffers and the handshake; checked every 2 s, not
  while a connection is open) for 3 minutes restarts the board; a summary is
  logged every 15 minutes; `lowestLargestFreeBlock` is reported. (Until
  0.5.1 the test was one 20 KB block, which passed when HTTPS couldn't
  connect.)
- **Event log:** the last 48 events with times at `GET /api/v1/log`.
- **Quiet screen refresh:** every 30 s one screen in turn gets its setup
  re-sent (no reset; the 120 ms sleep-out wait cut to 10 ms) and a whole
  frame, requested from the renderer even for still screens. Checked: no
  visible blink; a screen whose power was unplugged and replugged came back
  by itself.
- **Soak:** 24 hours, polled from the PC every 5 minutes (results below).

### Soak results (2026-11-20 13:36 to 2026-11-21 13:37)

Third run, after fixes for what the first two found: a blocking WiFi scan that
tripped the watchdog, and a silent reconnect after a router update.

- **Reachable:** 288 of 288 checks. No WiFi drops logged; signal -29 to -35 dBm.
- **Restarts:** one crash, at 21:16 on 11-20 (`LoadProhibited`, core 0). The
  backtrace points into lwIP's DNS timer (`dns_send` to `udp_sendto_if_src`),
  which resembles arduino-esp32 issue 9388. It was decoded against a newer ELF
  than the one that crashed, so the location is **not yet confirmed**. The board
  recovered by itself and then ran for over 16 hours until the soak ended.
- **Internal memory:** free heap 106-159 KB at the checks, lowest ever 97 KB.
- **Largest free block:** 82-115 KB at the checks. The all-time low kept
  falling after the crash: 86, 82, 78, then 72 KB at 09:27, and held there for
  the last 4 hours. Still far above the 20 KB restart threshold, but one day
  can't show whether it has levelled off.
- **PSRAM:** 4.5-7.2 MB free.

Still open:

- ~~Confirm the crash location by rebuilding the exact firmware that crashed.~~
  Not possible: that ELF is gone and the build may have had uncommitted
  changes. Every build now keeps its ELF, map, image, uncommitted changes and
  tool versions in `builds/` (gitignored, newest 20), and the board reports
  `firmwareCommit` and `firmwareElfSha` (the hash a crash report's
  `ELF file SHA256` line shows), so the next crash can be decoded exactly.
  Libraries are pinned to exact versions.
- ~~Test the Makapix outage fix with WiFi up and the internet down.~~ Done
  (2026-11-27) by pausing the board's eero profile, watched over USB serial
  (the pause also blocks the LAN). It found a gap first: the eero answers
  art downloads with its own web page, which the board blamed on the
  artwork, skipping 17 posts in 22 s. A download that doesn't start like a
  PNG, GIF, WebP or BMP now counts as a network problem, like no
  connection. Retest, 9 minutes paused: "can't reach Makapix (got
  something other than art (a web page))" logged once, nothing skipped,
  both screens kept their art; "reachable again" and new art 15 s after
  unpausing, each queue where it left off.
- ~~A real router reboot on the 30-second retry build.~~ Done (2026-11-27,
  eero network restart, watched over USB serial): disconnected at 09:36:15,
  Makapix logged "can't reach" once, "lost WiFi" at 09:38:15, the 30 s
  retry found the eero and connected at 09:38:48, Makapix back 2 s later
  with each queue where it left off. No restart. Minor: screen 1 fetched
  two posts 13 s apart after reconnecting (it showed the network status
  meanwhile, so its art was let go), and disconnect reason 2 was labelled
  "authentication failed" though it means the router went away. Relabelled
  (2026-11-28); it still counts as a refusal for the mesh fallback.
- ~~A longer run to see whether the largest-block low flattens out.~~
  Covered by daily use instead of a set run.

### After the soak

- **Transitions:** `orbit/Transition` plays a 0.8 s change between two pictures
  on a screen (13 effects adapted from Pixel Jukebox; `random`, `none` or one by
  name). A control opts in with `contentId()` and a `transition` param; only
  `makapix` does so far. The choice is a setting and is saved.
- **Art released early:** a 1 ms timing wrap made about 1 in 5 artworks drop to
  "Loading art" before their time. Fixed; in a 5-minute check every change
  waited its full interval.

### Claude usage control

Designs: `docs/mockups/claude-monitor.html`. Three styles were picked: pace,
orbit and twin tanks.

1. **Shared core and `pace`** (done, checked on the screens):
   `claudeUsage` with `style` and `animate` saved; `session`, `week`,
   `sessionResetsAt` and `weekResetsAt` live only. The board counts down to
   each reset with its own clock, and shows a window as 0% once its reset has
   passed. The logo animates for 3 minutes after a reading changes.
   Lesson: text drawn with OpenFontRender costs 5-15 ms a string, so a frame
   with all its text took ~110 ms and starved the other screens at 15 fps.
   Everything but the moving parts now goes in a cached PSRAM layer per
   screen (115 KB), repainted only when its text or bars change: a frame is
   ~10 ms, 12-14 fps while animating, and the other screens keep their rate.
2. **`orbit`** (done, checked on the screens): rings and text in the cached
   layer; the planets and the spinning logo drawn each frame. 10-12 ms a
   frame. Value-only updates don't save to NVS. The rings are drawn
   anti-aliased pixel by pixel (fillArc's edges were jagged); that costs a
   few ms, but only when the layer is repainted.
3. **`tanks`** (done, checked on the screens): the rippling
   surfaces run through the text, so the layer also keeps the text's alpha
   mask (57 KB PSRAM a screen) and each frame redraws only the rows round
   each surface, putting the text back from the mask. ~16 ms a frame.
   Bus check: three screens animating (tanks, orbit, pace) all ran at 14 fps;
   all five animating ran at 11 fps each, with the sender busy only 28% of
   the time. The limit is drawing on core 0 (about 72 ms for all five
   frames), not the SPI bus.
   Decided on the bench: no amber/red as usage climbs; session stays
   orange and week sand at any level (grey with no reading), since the
   level shows it. Only pace's verdict line still uses amber and red.
4. **Command Center** (done in OrbIt-Command-Center, 9a1995a, tried end
   to end with the board): a Claude Usage control with a style
   choice. It always follows `claude.session`, `claude.week`,
   `claude.sessionResetsAt` and `claude.weekResetsAt`: the binding is built
   into the app's Rust side (nothing to pick, nothing saved), so any screen
   showing it gets the readings, however it was set.
   `examples/claude-usage-statusline.ps1` is a Claude Code status line that
   publishes them (~0.3 s a run). Two fixes the reset times needed in the
   app: whole feed readings now go to the board as JSON integers (the
   firmware rejects `1795535998.0`), and whole readings compare exactly
   (the gauge's 1e-4 float margin hid ~2 days of change in a Unix time).
   After a board restart the app re-sent the readings ~4 s after boot.

### Engineering review follow-up (docs/engineering-review.md)

1. **Build records** (done): see the crash item under "Still open" above.
   A GitHub Actions workflow builds `env:s3` on every push to main.
2. **Makapix memory** (done, checked on the screens): five screens each
   keeping up to 1 MB of art, plus a download (then up to 4 MB) and a decode,
   could need more than the 8 MB of PSRAM, and past PSRAM allocations fall
   back to the internal RAM HTTPS needs. Downloads are now capped at twice the
   decoded budget (~2.1 MB; nothing that decodes within 1 MB is bigger), and a
   post is fetched only if 1 MB of PSRAM stays free after it; otherwise it's
   skipped, logged once, and the next one tried after 60 s while the screen
   keeps its art. `/api/v1/system` reports `minFreePsram` and
   `largestFreePsramBlock`. Checked with a 7 MB test reserve (skipped and
   logged). Ten minutes with Makapix on all five screens, art changing every
   20 s: lowest free PSRAM 2.85 MB (art and downloads took ~3.2 MB at peak),
   largest free internal block never below 62 KB, nothing skipped.
3. **Layout lock** (measured, no change needed): the longest wait for and
   hold of the lock, renderer and API apart, are in the `f` report and in
   `/api/v1/system` (`layoutLockMs`, since boot). With the usual layout
   (Makapix x2, screensaver, clock, claudeUsage tanks): 50 value-only
   updates and 30 that changed the readings, then two real layout saves.
   The API never waited more than 19 ms and held it at most 14 ms for a
   value-only update, 32 ms for one that saved to NVS (the renderer waited
   33 ms for that one). The renderer held it up to 170 ms, when claudeUsage
   repaints its cached layer after a reading changes; that stalls the other
   screens for those frames anyway, since they're drawn by the same task, so
   moving the draw out of the lock wouldn't help them. Drawing outside the
   lock would also need care, since four controls keep state that `applied()`
   (API) changes and `draw()` (renderer) reads. If the 170 ms ever matters,
   the fix is in claudeUsage's repaint, not the lock.
4. **claudeUsage layer repaint** (1 and 2 done, checked on the screens):
   a `tanks` repaint cost 110-170 ms, and the other screens froze for 2-3
   frames while it ran. It happens on every reading change and also
   **every minute**, since the countdown note is part of the layer's key.
   Timed before (9 repaints): clearing 3-6 ms; text 38-68 ms, 5-15 ms a
   string, even the fixed `SESSION` and `WEEK` every time (8 KB glyph
   cache, and `text::draw` lays each string out twice); pixel pass 59-72 ms
   (`tankPixel()` with 2-3 float `blend()`s on all 57,600 pixels).
   1. Pixel pass (done): each row is built in an internal-RAM line as plain
      runs (background, session liquid, gap, week liquid, background), then
      blended only round the logo's disc and in the text band (rows
      90-190, the only rows cleared and read back); `blend()` rounds with
      integers. The ripple shares the faster helpers.
   2. Glyph cache raised to 64 KB (done). FreeType allocates from PSRAM
      (`FileSupport.h`), so it costs no internal RAM. (It didn't until
      0.5.1: see "Stuck Makapix art and the font cache".)
   After: a `tanks` repaint is 19-28 ms (text 6-13 ms, pixel pass ~11 ms);
   the first one after boot ~50-60 ms while the glyph cache fills. `pace`
   repaints in ~23 ms (all text). Largest free internal block unchanged
   (~84 KB).
   3. Repainting only the countdown note: not worth it at ~20 ms (one
      frame at most at 15 fps). Skipped.
   4. `orbit` rings (done): `smoothArc()` took 70-80 ms a repaint, visiting
      the whole square round each of its four arcs (~54,000 pixels) with
      `readPixel`/`drawPixel`, plus `atan2f` per pixel and `hypotf` past
      the ends. Each row now visits only the band the ring crosses (~4,000
      pixels an arc) and writes the buffer directly; a cross-product test
      replaces `atan2f` (checked on the PC against it on 5 million points:
      only exact end-ray points differ, where both distances are equal),
      and plain `sqrtf` the `hypotf`s. An `orbit` repaint is now 31-33 ms
      (text ~6 ms, rings and clearing ~25 ms); 42-45 ms while the glyph
      cache fills after boot.
   5. `pace` (measured, no change needed): with the 64 KB glyph cache warm,
      a repaint is 13-15 ms (about 10 ms of text, 8 strings, plus ~4 ms
      clearing). Measuring a cached string costs 0.1-0.3 ms; drawing it
      0.5-1.5 ms, since the cache keeps outlines and each draw rasterizes.
      The first repaint after a restart or style change is 50-112 ms while
      glyphs load from the font (up to ~10 ms a string); that hits every
      control once. Redrawing only the changed parts (~1-2 ms on the minute
      tick) or warming the cache were both judged not worth it.

### Analog clock faces (done)

Designs: `docs/mockups/analog-clock.html` (eight finished faces and a
builder). Today the clock is a 1 px circle, 12 ticks and three `drawLine`
hands, with five colour params.

**Naming:** "clock face" everywhere (UI, API, files, code), never bare
"face", so a later feature can't clash with it.

**The split.** Command Center designs clock faces; the board stores them
and draws whatever moves. Design work moves off the board, so a new dial
or hand style needs no firmware change, and the firmware stays small.

- **Board (this repo):** keeps time and turns the hands, draws the date
  window, weekday, second hand (tick or sweep) and second time zone, and
  runs with Command Center closed. It never acts on a clock face's name.
- **Command Center:** draws everything that stays still (background,
  photo, gradient, numerals in any font, ticks) into one 240x240 picture,
  and describes each hand as outline points. Clock faces are saved there
  by name, outside the board's NVS.

**Clock face file**, one per screen in LittleFS (`/orbit-clockface{n}`),
written only when it changes, like drawings:
- the dial picture as PNG (decoder already in the firmware; thin lines
  stay sharp, where JPEG would blur them);
- JSON for the moving parts: per hand (hour, minute, second, zone) a list
  of outline points in a unit system (0 = centre, 1 = face radius, up to
  ~16 points), fill colour, optional outline/lume colour; centre cap;
  second hand style; date/weekday position, font size and colours.
  About 100-150 bytes a hand, which is why it lives in the file, not NVS.

**API (proposal):**
- `PUT /orbit/api/v1/screens/{n}/clock-face`: picture plus JSON. Stored,
  then the screen's control params get `clockFaceId` and `clockFaceHash`
  (settings, saved).
- The screen's state reports the hash of the file the board actually holds,
  so Command Center can see a wiped or reflashed board and send the clock
  face again.
- Per-screen quick options stay plain params: `seconds` (on/off),
  `motion` (tick/sweep), `timeZone` / `zone2`.
- Built-in clock faces by name (`clockFace: "classic"` and two or three
  presets from the mockup), so scripts and other orbit-api clients get a
  good clock without uploading, and the board has a fallback if a file is
  missing. The old colour params keep working for `classic`.
- A capability flag, so Command Center shows the clock face picker only
  on firmware that has it (info-orbs boards keep the colour form).
- Document all of it in Command Center's `docs/orbit-api.md` before the
  app side is built.

**Board steps:**
1. Cached PSRAM layer for the still parts (as claudeUsage does), filled
   from the built-in clock face; frame = copy the layer + draw hands.
   Target 2-4 ms a frame. Replace `drawLine` hands with anti-aliased ones
   (`drawWedgeLine`, `fillSmoothCircle`). Check on the screens.
   Done (1edd089): background, ring (`smooth::arc`, now shared in
   `ui/Smooth`) and ticks in the layer; hands 2 / 1.5 / 1 px wedges. A
   frame is 8-10 ms, not 2-4 (was 5-6): copying the 115 KB layer is ~5 ms
   (PSRAM write speed with the sender busy), hands 2-3 ms. 2-4 ms needs
   restoring only the strips under the old hands, which needs the display
   to tell a control a picture is unchanged since it drew it (transitions
   and the status screen also write pictures). Only worth it for the sweep
   (step 4); at 1 fps it's under 1% of core 0. Done later; see step 4.
2. Polygon hands: rotate the outline points and fill with smooth edges
   (LovyanGFX has no anti-aliased polygon fill, so our own scanline fill
   with edge coverage). Built-in presets move to the same hand format.
   Done, checked on the screens: a hand is up to 16 outline points plus up
   to two discs (round ends, lollipop), in face-radius units pointing at
   12. `smooth::polygon` samples 16 sub-rows a pixel row with exact cover
   across each (area within 0.007% on the PC); `smooth::disc` for discs.
   `clockFace` param (setting): `classic` (the board's geometry, colour
   params), `platform` and `minimal` from the mockup, with their own
   colours. Frame: classic 8.6-10.4 ms, platform 14-16 ms (thick batons,
   8.5 px lollipop), both copy ~5 ms of that. A screen POST replaces all
   params, so a client switching clock face must send classic's colours
   too, or they reset to defaults.
3. Clock face file and the upload endpoint: store, decode the PNG into the
   layer, report the hash, fall back to the built-in clock face on a
   missing or bad file. Check value-only updates don't save to NVS.
   Done, checked on the screens; format and API in `docs/clock-faces.md`.
   JSON body with the dial as a base64 240x240 PNG (the WebServer turns a
   raw body into a String, which stops at the first zero byte), stored
   byte for byte as `/orbit-clockface{n}.json`; hash = first 16 hex digits
   of its SHA-256, so Command Center can work it out itself. Checking and
   writing happen without the layout lock (watchdog paused), then the file
   is renamed into place with it. `clockFaceId`/`clockFaceHash` params
   (settings) pick it; GET reports `clockFaceHeld`; capabilities list
   `clockFaces`. The clock has no live values, so nothing to strip.
   Tested: hash matches the PC's, nine kinds of bad file refused with the
   stored file untouched, reloads after a restart. Test faces: the
   mockup's Dress (37.5 KB body, ~18 ms a frame: four big dauphine
   triangles) and Photo over the dusk scene (13 KB). Hand shadows can't be
   see-through, so the Photo face uses thin dark outlines instead.
   Bug found on the bench: re-parsing into the live hands kept the old
   point counts and wrote past 16 points, corrupting PSRAM, so switching
   clock face crashed 1-3 s after an upload (boot was fine). Fixed by
   resetting each part and parsing into a fresh object. Once, the first
   upload after flashing the fix hit a LittleFS assert closing the new
   file; not seen again in 13 uploads over five restarts. Likely damage
   left by the corruption (LittleFS keeps its state in PSRAM); unproven.
4. Date window, weekday, second time zone, sweep (~10 fps, costs core-0
   drawing time, not bus time).
   Done, checked on the screens. Params `seconds`, `motion` (tick/sweep),
   `timeZone`, `zone2` (settings); clock face files can add `date`,
   `weekday`, `zoneLabel` and `hands.zone` (docs/clock-faces.md); minimal
   shows the weekday. Date, weekday and zone name are painted into the
   cached layer (its key holds the day and the name), so they cost nothing
   per frame; an uploaded dial is read from its file again when they change
   (once a day). Text over a picture goes through `text::drawOver` (drawn
   white on black, green channel as alpha), since OpenFontRender blends
   edges into one bg colour.
   Other zones: `core/PosixTz.h` works a POSIX rule out without the global
   TZ (other tasks read it). Checked on the PC (g++ against Python
   zoneinfo, tzdata 2026f, every 15 min through 2026-27): 451 of 461 zones
   match exactly. The other 10 are `zones.csv` being older than tzdata:
   America/Vancouver, Edmonton, Winnipeg, Yellowknife, Inuvik, Rainy_River
   (Canada's 2026 changes), Havana, Europe/Chisinau, Africa/Casablanca and
   El_Aaiun (Ramadan switches POSIX can't express). The board's own zone
   uses the same table.
   Table refreshed (tzdata 2026f): `scripts/zones_refresh.py` takes each
   zone's rule from its TZif footer, keeps every existing name (524 now,
   aliases like `Asia/Calcutta` and new zones like `Europe/Kyiv` added)
   and checks every zone every 15 minutes for two years. Canada, Chisinau
   and Morocco (permanent +00 since 2026-09-20) now match; only Havana
   differs: Cuba skipped the 2026 fall-back, which a POSIX rule can't say,
   so it shows an hour behind until 2027-03-14, then is right.
   Sweep on classic: 10 fps at 11-13 ms a frame, ~12% of core 0 (other
   screens kept their rates); an uploaded face like Dress would be ~18-20%.
   Most of that is copying the 115 KB layer (~5 ms); restoring only the
   strips under the old hands (step 1's note) would cut it.
   Faster sweep (done, checked on the screens):
   - The render loop tells a control which of its two pictures it draws
     into and whether it's clean (`DrawContext::picture`/`pictureClean`):
     unchanged since the control last drew it. Cleared when the control or
     its params change, when the status screen draws, and when a
     transition draws over it (`transition::apply` now says so); set under
     the layout lock so an API write can't race it.
   - The clock records, per picture, the span of each row its hands
     covered, and on a clean picture with the same layer copies back only
     those (0.3-0.5 ms instead of ~5). A temporary check redrew every
     partial frame the slow way: 600 classic and 500 Dress frames, no pixel
     different.
   - Timing inside draw() then showed the polygon fill was the real cost
     (~45 us a pixel row: a division per edge per sub-row, and the whole
     bounding box cleared and scanned). Now the signed-area accumulation
     rasterizer font renderers use (font-rs): exact cover, ~14.5 us a row.
     Against 64x64 supersampling on the PC: every pixel within ~1.5 steps
     of the 6-bit channel. Where an outline crosses itself, both loops
     fill (non-zero) instead of cancelling.
   - Sweep at 10 fps: classic with a zone hand 3.3-4.6 ms a frame, Dress
     ~7 ms (~7% of core 0, was ~20%).
   Seconds ring (done, checked on the screens): the mockup's 3 px arc round
   the rim, filling from 12 o'clock with the seconds. `secondsRing` param
   for built-in faces (radius 116, the second hand's colour; the hour
   hand's on minimal), `secondsRing: {radius, width, color}` in clock face
   files. Follows `motion`, hidden with `seconds: false`. Drawn with
   smooth::arc each frame; the partial copy now keeps up to three
   stretches a row (ring left, hands, ring right) and restores the ring's
   whole band (~5,400 px a frame). Checked on the PC: every pixel the arc
   draws, over radii, widths and sweeps, falls inside the recorded spans.
   Fix (0d04b46): a thin hand lying nearly flat (near 3 or 9) left a dotted
   trail that pulsed every other second. Its two long edges cross a row
   several pixels apart, and the spans recorded only those crossings, not
   the inside between them; each row now takes leftmost to rightmost.
   Note: the board holds one clock face file per screen, so a test upload
   replaces whatever Command Center put there.
5. ~~Makapix art as the dial~~ (needs the dial as a see-through overlay
   drawn over changing art, the one costly case). Skipped.

**Command Center (OrbIt-Command-Center, not this repo):** done there
(3ad8006 the builder, 4433269 second time zone only with a zone hand):
`ClockFaceBuilder`/`ClockFaceList`, `clockFaceRenderer.ts`,
`clockFaceSync.ts` (uploads on Apply where `clockFaceHeld` differs),
`persistence/clock_faces.rs`, the picker in `AnalogClockForm` (with
`secondsRing`), and the API in its `docs/orbit-api.md`. As planned:
- A "Clock faces" rail section between Profiles and Feeds: round
  thumbnails of the saved clock faces and "New clock face" (starts from a
  preset gallery, the mockup's eight).
- The builder takes over the main column while editing (the screen grid
  shrinks to a strip showing which screens use it): large live preview on
  the left, the mockup's option sections on the right. Duplicate and
  tweak, save by name; later import/export as a `.orbitclockface` file
  and a photo cropper (pan and zoom in the circle).
- Stored by the Rust side in `persistence/clock_faces.rs` (like
  `profiles.rs`): `clock-faces.json` plus a folder for photos. What's
  saved is the recipe (the builder's choices), not the rendered picture.
- One drawing module, `clockFaceRenderer.ts`: `renderDial(recipe)` → PNG
  and `handsFor(recipe)` → hand JSON. The builder preview, thumbnails and
  `ScreenPreview` tiles put them together the way the board does, so the
  preview is the board's picture, not a likeness.
- `AnalogClockForm`: a clock face picker with thumbnails, the quick
  options, and an "Edit clock face" link. The colour form stays for
  firmware without the capability.
- Sending follows the existing Apply model: picking or editing a clock
  face marks the screens using it as changed ("Apply Layout (n)"); on
  Apply, `useApplyLayout` uploads it (new Rust command in
  `device/client.rs`) to each screen whose `clockFaceHash` differs, then
  does the bulk POST. A screen reporting a different hash (e.g. after a
  reflash) shows "clock face missing" and gets it on the next Apply. A
  failed upload shows a toast.
- Profiles keep `clockFaceId` like any other param; applying one uploads
  the clock faces it needs, and editing a clock face updates every
  profile using it.
- Optional "Try on screen n" while editing: sends a draft on a button
  press, not on every change, since each one writes the board's flash.

### Picture control (done)

Your own pictures on a screen: photos, graphics or animated GIFs, one or a
slideshow. info-orbs' "start" of this (the WebData widget's image element)
is a stub, its draw a TODO, so nothing is ported; the pieces here already
exist (Makapix's decoders, LovyanGFX's JPEG, the clock face upload pattern,
transitions).

**Decided (2026-11-27):**
- Pictures come from the PC: picked and cropped in Command Center, uploaded
  to the board on Apply. The board never fetches a picture from a URL, so
  it works with no internet.
- A screen shows a slideshow: an ordered list of pictures changing every N
  seconds with the existing transitions (one picture is a list of one).
- Animated GIFs play.
- Command Center crops to the circle (pan and zoom) and sends exactly
  240x240; the board never scales.

**The split.** As with clock faces: Command Center keeps the originals and
does all the image work; the board stores finished 240x240 files and shows
them.

**Picture files on the board:** one LittleFS file per picture, named by its
hash (`/pictures/{hash}`), shared by every screen that shows it. Hash = the
first 16 hex digits of the file's SHA-256, so Command Center can work it out
itself. About 3.4 MB of LittleFS: a 240x240 JPEG photo is ~20-30 KB, a PNG
graphic ~30-100 KB, an animated GIF up to the cap (1 MB). Files no screen
uses are kept as a cache (switching profiles back needs no re-upload) and
removed oldest first only when an upload needs the room; a file a screen
uses is never removed.

**API (proposal):**
- `PUT /orbit/api/v1/pictures/{hash}`: the file itself as the body
  (JPEG, PNG, GIF or WebP, 240x240, up to 1 MB), streamed to LittleFS
  through the WebServer's raw upload (no base64, no body in RAM). The board
  checks the hash, the signature and the size, then renames it into place;
  a bad or partial file is removed. Uploading a hash it has is a no-op.
- `GET /orbit/api/v1/pictures`: the hashes held, each file's size, and the
  space left.
- `DELETE /orbit/api/v1/pictures/{hash}`: for clients that want to tidy up;
  refused while a screen uses it.
- Control `picture`, params (all settings, saved; nothing live, so
  `stripLive` has nothing to do): `pictures` (up to 24 hashes), `seconds`
  (time on each, default 30), `order` (`list`/`shuffle`), `transition`.
  The list is ~400 bytes a screen at most, so it stays in the layout (NVS);
  if that gets tight, it moves to a file like drawings.
- The screen's state reports `picturesMissing` (hashes in its list the board
  doesn't hold, e.g. after a wipe), so Command Center can send them again.
  A missing picture is skipped; with none left the screen says "No pictures".
- Capabilities: `pictures: {maxBytes, formats}`.

**Board steps:**
1. Picture store and the upload API: raw streamed PUT, hash and signature
   checks, list, delete, eviction, capability. Tested from a script: good
   files, nine kinds of bad one, a dropped connection mid-upload, a full
   store. Check the upload doesn't block the loop or the screens.
   Done (`orbit/Pictures`), checked on the board: 31 checks pass (four
   formats incl. animated WebP, re-upload a no-op, wrong hash, bad name,
   not an image, a web page, wrong size, progressive JPEG, empty body,
   over 1 MB, a form upload, unknown delete, a dropped connection leaving
   nothing, six 936 KB uploads evicting the oldest unused in order).
   Also `GET .../pictures/{hash}` returns the file. Files go to
   `/pictures/{hash}` through a partial file, renamed in when checked.
   - Costs: flash writes run ~40-50 KB/s (a 25 KB photo < 1 s, a 1 MB GIF
     ~20 s), and a flash write turns the cache off on both cores, so
     animated screens drop from ~19 to ~11 fps while one runs. Batching
     writes (16 KB) was slower and makes longer hitches, so the body is
     written as it arrives. The upload runs on the Arduino loop (the
     WebServer reads the body there): the loop watchdog is paused and other
     requests wait until it ends.
   - The WebServer asks for 1436 bytes a read and waits a whole timeout for
     the last, shorter piece (5.5 s on every upload). The read wait is cut
     to 2 s, and to 250 ms once less than a buffer is left; its client()
     hands out a copy, so this sets the server's own connection.
   - Found on the way, older than pictures: arduino-esp32 2.0.17's
     stop_ssl_socket() zeroes the TLS context, leaving socket 0, and the
     next WiFiClientSecure::stop() calls close(0). Every HTTPS request
     (Makapix, weather, prices) closed whatever held descriptor 0: stdin
     long ago, then any LittleFS file that got 0, mid-write ("bad file
     descriptor", or an lfs_file_write assert and a restart). Very likely
     the one-off LittleFS assert in clock face step 3. Found by wrapping
     `_close_r` to print who closes fds 0-2. `net::TlsClient` puts the
     socket back to -1; Makapix and Feeds give HTTPClient one (it makes the
     faulty kind itself otherwise). Certificate checking unchanged
     (insecure, as before).
2. `picture` control, one still: decode JPEG (LovyanGFX), PNG, WebP or BMP
   (Makapix's decoders) into a 115 KB PSRAM picture once; a still costs
   nothing per frame after that (tile diff sends nothing).
   Done, checked on the screens (screen 2, then put back). `picture`
   accepts and saves `pictures`, `seconds`, `order` and `transition` now;
   it shows the first picture the board holds. Each screen keeps its
   decoded picture in a 115 KB PSRAM sprite, so a redraw (the 30 s quiet
   refresh) is a copy: nothing re-decoded in 75 s of watching. Read and
   decode on the render task: JPEG 85-108 ms, PNG 114-123 ms, GIF 87 ms,
   WebP 190 ms, a pause on every screen once per change (step 3 moves it
   to a background task). Missing pictures are skipped and reported as
   `picturesMissing` (checked against the store when reported); a finished
   upload redraws screens that list it (shown within the second). Deleting
   a shown picture is refused (409). The screen comes back after a
   restart; the layout saves only on a settings change. Right after a
   restart the first draw waited ~12 s, as did screen 5's Makapix art:
   startup, not pictures.
3. Slideshow: `seconds`, `order`, `transition` (`contentId()` per picture).
   The next picture is decoded ahead into a second buffer so the change
   never waits on flash; ~230 KB PSRAM a screen while showing a slideshow.
   Done, checked on the screens (screen 2, then put back). A loader task
   on core 1 decodes the next picture into the screen's second buffer;
   the change is a swap, so the other screens no longer pause (step 2's
   85-190 ms). Loads take 150-470 ms there, done within a second of the
   previous change. `list` loops; `shuffle` reorders each round, never the
   same picture twice in a row; a two-picture slideshow alternates its
   two buffers with no loads. A picture that won't decode (a PNG with a
   damaged body) is logged once and skipped. The slideshow is rebuilt
   only when the params or the store change (`pictures::generation()`),
   and a frame whose picture hasn't changed does nothing.
   Bug found: the next picture was worked out each 250 ms tick from the
   current one's place, and a shuffle reorders at the end of a round, so
   the answer changed mid-load and pictures loaded twice. Now decided
   once per change. Loader stack 12 KB of internal RAM: at most ~3.4 KB
   used (lossless WebP the most); recheck with animation.
4. Animation: a 240x240 GIF is too big to decode up front (115 KB a frame,
   Makapix's 1 MB budget holds ~9), so the file stays compressed in PSRAM
   and AnimatedGIF decodes one frame per tick into the picture. Measure the
   cost per frame and with several animated screens; cap the frame rate if
   core 0 can't keep up. Animated WebP the same way if libwebp's demuxer
   allows it, otherwise first frame only.
   Done, checked on the screens (screen 2). `ui/GifPlayer` keeps the GIF
   compressed and draws one frame at a time onto a canvas (transparency,
   disposal 2 and 3: a frame to be undone saves only its own rectangle),
   looping. Measured on core 1 for full-screen 240x240 frames: 19 ms
   (moving shapes), 26 ms (colour sweep), 72 ms (noise) a frame, too much
   for the render task, so the loader decodes frames too: it copies the
   frame showing into a third buffer and decodes the next over it; the
   render task swaps it in when due. If the loader falls behind, the
   animation slows, not the other screens (they kept their rates).
   Played, against the GIF's own rate: shapes 11-14.6 of 16.7 fps, sweep
   8.4-9.8 of 12.5, noise 5.6-6.8 of 10; frames that change the whole
   screen keep the sender ~95% busy. A GIF that leaves a slideshow and
   comes back carries on where it paused; a one-frame GIF is a still.
   With under 1 MB of PSRAM left, a GIF shows its first frame. Animated
   WebP: first frame only (a frame takes 300-470 ms); before this it
   didn't show at all (the Makapix decoder decodes every frame).
   Bug found: each draw (~40 a second while animating) built a String key
   from the params, churning internal RAM; the lowest largest free block
   fell to 37 KB. Now a 32-bit hash: largest block steady at 65 KB, lowest
   50 KB (82 KB before the loader's 12 KB stack). Loader stack peaked at
   ~2.5 KB with GIFs.
5. Docs: `docs/pictures.md` (the API and limits), README's control table,
   and Command Center's `docs/orbit-api.md`.
   Done: `docs/pictures.md` (formats and limits, the store API with
   answers and errors, room, the control's params and messages, animation
   rates, memory, and how a client should upload), the README's control
   table (and links to both Orbit Station docs), and the `picture`
   section in Command Center's `docs/orbit-api.md`.

**Command Center (OrbIt-Command-Center):**
1. Rust side: `persistence/pictures.rs` (`pictures.json` plus a folder of
   originals and the finished 240x240 files, like `clock_faces.rs`), and
   `device/client.rs` commands to list, upload and delete pictures.
2. A "Pictures" rail section: a grid of round thumbnails; import by file
   picker or drag and drop; a cropper (pan and zoom in the circle) that
   saves the crop with the original, so it can be re-cropped later.
   Stills are sent as JPEG (photos) or PNG (few colours or sharp edges),
   whichever is smaller.
3. `PictureForm`: pick pictures for the screen as an ordered list (drag to
   reorder), `seconds`, `order`, `transition`; the board's free space
   shown, with a warning before it runs out.
4. Sync on Apply, as `clockFaceSync` does: upload what the screens need
   and the board lacks, then the bulk POST. A screen reporting
   `picturesMissing` gets them on the next Apply. Profiles carry the
   `pictures` param; applying one uploads what it needs.
5. Animated GIFs: frames read with the WebView's `ImageDecoder`, cropped,
   re-encoded as GIF (a small encoder such as gifenc), refused over 1 MB
   with a hint to shorten or simplify it. `ScreenPreview` tiles play them.

   Where Command Center got to (2026-11-28): 1, 3, 4 and 5 done, with these
   differences. The picture library and its file prep are on the Rust side
   (`pictures/library.rs`, `prepare.rs`): a still is sent as JPEG if it came
   as a JPEG or WebP, PNG otherwise; an animated GIF stays a GIF, re-encoded
   with only the changed part of each frame and every other frame left out
   until it fits in 1 MB; an animated WebP becomes its first frame.
   PictureForm reorders with earlier/later buttons, not drag. Apply asks
   the board which pictures it holds every time (it used to trust what it
   had sent, which the board's Clear cache broke).
   Left: the cropper. Pictures use their middle square; there's no pan and
   zoom, and no saved crop to redo. The board's free space isn't shown in
   PictureForm either.

**Cropper (Command Center), decided 2026-11-29:**
- The library keeps each picture's original (`pictures/originals/`, named
  by the original's own hash, so two crops of one photo share it) and its
  crop, so a picture can be cropped again. Pictures added before this have
  no original: they can't be re-cropped, only added again.
- A crop is a square in the upright original's pixels (`x`, `y`, `side`).
  It may reach past the picture's edges: zooming out shows the whole of a
  panorama or portrait, black around it. The middle square is the default,
  which makes exactly today's file.
- Re-cropping replaces the picture everywhere: the new file (a new hash)
  takes the old one's place in the library, in screen drafts and in saved
  profiles, and the next Apply sends it.
- The cropper opens when one picture is added; several dropped at once get
  the middle square, and any can be cropped later from its details.
- GIFs crop the same way, every frame.

**Phases:**
1. Rust: keep originals and crops in the library; `prepare` takes a crop;
   a `recrop_picture` command that replaces the picture and rewrites saved
   profiles; tests.
2. The cropper: a dialog with the original under a round 240 px window,
   drag to pan, wheel or slider to zoom, Reset; opens on a single add and
   from a picture's details. Screen drafts take the new hash.
3. Check on the board: a re-cropped picture applied, a profile using it,
   a GIF, a zoomed-out panorama.

Done (2026-11-29), all three; checked in the app and on the board. The
cropper is a dialog (`PictureCropper.tsx`): a 280 px window on a 360 px
stage, zoom on a log scale from a tenth of the picture's short side to its
long side, and the picture kept filling the window until it's smaller than
it. Saved crops are whole pixels, so the same crop always makes the same
file.

The board's free space (2026-11-29): PictureForm shows the room on the
orb, and how much Apply will send, from GET /pictures (asked again after
each apply). The orb's `roomBytes` counts unused pictures as room, so any
of those the screens are about to use is taken off it. When the pictures
won't fit the form says so, and Apply stops before sending any instead of
failing part way. Command Center 0.1.4.

### Web page (done)

The board's own page at `/`: a landing page, the API reference, and what's
stored on the board, at almost no cost.

**Decided (2026-11-28):**
- One static file, `web/index.html` (inline CSS and JS, no outside
  libraries or fonts: the network may have no internet). `scripts/web_page.py`
  gzips it into `src/core/WebPage.cpp` (gitignored) on every build; the board
  sends those bytes from flash with `Content-Encoding: gzip` and an ETag, so
  it costs no heap, and browsers re-check it with a 304.
- The browser fills it in from the existing JSON endpoints, one request at a
  time, refreshing every 10 s only while the Overview tab is showing.
- Tabs: Overview, API, Stored.
- The page has no login, like the API: the storage view never shows key or
  token values, only whether they're set.
- Picture thumbnails in the storage view load only when clicked.

**Phases:**
1. Build step, flash serving, Overview tab (screens 1-5, board stats, recent
   events). Done, 4.5 KB gzipped, checked on the board.
2. `GET /api/v1/storage` (read-only: NVS stats and namespace/key sizes,
   LittleFS used/total and files, partitions, under `health::pause`), and the
   Stored tab. Done (page now 6.9 KB gzipped), checked on the board.
   - The file walk uses `readdir` + `stat`: `File::openNextFile()` opens every
     file, and took 1.8 s for 15 files; this takes 0.6 s. The whole endpoint
     is about 1 s, on demand only.
   - GET /pictures got the same fix, plus a cache: the store's list is kept
     until `changes` moves (only Pictures.cpp writes /pictures, and every
     write bumps it, a failed replace included). 40 ms once read, about
     0.85 s to read again after an upload or delete. Checked with a test
     upload and delete.
   - Free space is the picture store's kept-up-to-date figure
     (`pictures::knownFreeBytes()`), not `LittleFS.usedBytes()`.
   - Which pictures are in use comes from `/screens`, not GET /pictures.
   - Picture gallery (added after phase 3): round thumbnails, 12 a page,
     in-use pictures first, tagged with their screens. Pictures load one at a
     time (the web server sends one file at a time, so a request from Command
     Center waits for one small file at most); over 200 KB waits for a click;
     click to hide, or to stop one loading (it cancels the download: a 953 KB
     picture takes 3.5-12 s to send). Show all / Hide all act on the page.
     GET /pictures/{hash} is sent `immutable`, so the browser keeps them.
     Checked in headless Chrome against the board: page 1 loads in about
     2 s after storage; a reload takes nothing from the board; the board
     answered another request in 103 ms after a big download was stopped.
   - Clear cache: `DELETE /orbit/api/v1/pictures` removes every picture no
     screen lists (`{removed, freedBytes, kept}`); the page's button asks
     with a second click within 5 s, no browser dialog. Pictures live in
     Command Center, so it uploads them again when a screen needs them.
     The page is the first part of it that can change the board.
3. The API tab (hand-written reference, try-it for GETs, controls list from
   live `/capabilities`), and the README's endpoint tables slimmed to point
   at it. Rule from then on: a new endpoint updates `web/index.html`.
   Done (page now 12.4 KB gzipped), checked on the board.
   - Endpoints and controls are data in the page's script (`EP`, `CTL`),
     rendered with a curl line using the board's own address; live params
     are marked. Only controls `/capabilities` lists are shown, so a build
     without one doesn't document it; one missing from `CTL` still appears.
   - Try it is GET only, so the page can never change the board.
   - The rule is in CLAUDE.md ("The web page documents the API").

### Stuck Makapix art and the font cache (0.5.1)

On 2026-11-30 both Makapix screens had shown the same art all night, with
58 KB of internal RAM free and a 32 KB largest block (about 117 KB and 67 KB
after a restart). The board had restarted itself the day before for
fragmented memory. Most likely HTTPS couldn't find room, but the log had
scrolled past the error.

- **First fixes (0.5.0 + `02a368a`):** the memory watch tests for both TLS
  buffers (above); Makapix logs what's keeping each feed from its art, with
  TLS's own error, when it starts or changes and every 15 minutes while it
  lasts; a feed waiting to retry no longer holds up screens on other feeds;
  picture loads log to serial only, so a slideshow can't push everything
  else out of the event log.
- **Soak build** (`env:s3-soak`, `src/soak/`, `scripts/soak_report.py`):
  traces every internal allocation still held (size, task, call stack) by
  wrapping the heap's own functions at link time, takes a sample a minute
  for 48 hours, and lists what sits where the largest block was each time
  it shrinks. Not in the normal firmware. `scripts/soak_readings.py` sends
  a new Claude reading every 10 s, and puts screen 4 back afterwards.
- **What it found:**
  - Idle, 27 h: no leak, free 116-118 KB, largest block 50-63 KB.
  - With Command Center open, 24 h: free fell to ~102 KB and the largest
    block to 37-45 KB (20 KB while a TLS connection was open). Three-quarters
    of what was lost was FreeType's glyph cache, growing as the Claude
    numbers drew new glyphs; the rest were connections closing.
  - Fast readings, 4 h, 1,440 writes: no cost per write; new glyphs only,
    and the largest block down to 35.8 KB.
  - FreeType was meant to use PSRAM, but `FileSupport.h` checked
    `CONFIG_SPIRAM_SUPPORT` before anything had read `sdkconfig.h`, and the
    S3 calls it `CONFIG_SPIRAM` anyway. So every glyph (all under 256 bytes)
    went to internal RAM, landing wherever there was room and splitting the
    block HTTPS needs. The cache can grow to 64 KB, more with varied text.
- **Fix:** `FileSupport.h` reads `sdkconfig.h` first and accepts either name.
  With Command Center open for 24 h: free 131 KB and flat, largest block
  63-78 KB (never under 49 KB with TLS open), no FreeType in internal RAM, no
  restarts.
- Not ours: from about midnight on 12-04 some Makapix downloads didn't
  finish within 20 s ("download cut short") and were skipped. Memory was fine
  throughout; probably Makapix's side.

### Giphy control (board done)

Animated GIFs from Giphy (api.giphy.com) on a screen, changing every so
often, as `makapix` does with pixel art.

**Decided (2026-12-12):**
- Feeds: `trending` and `search` (with `query`). Stickers maybe later.
- Added the same day: `random` (`query` an optional tag) and
  `trendingSearches` (Giphy's hot search terms, listed hourly, 4 GIFs of
  each in turn). Random costs an API call per GIF, so it changes at most
  every 40 s (90 calls an hour). One giphy screen is the expected use;
  Command Center warns when several screens are on it.
- Framing: `fill` (default; the short side spans 240, the middle square
  shows, captions at the edges can be cut) or `fit` (the whole GIF inside
  the 240 square, black around it; the circle still trims its corners).
- Screens on the same feed each show a different GIF, as Makapix does.
- The key is a board setting, `giphyApiKey`, in NVS like the weather and
  ticker keys (masked in GET, flagged secret on the Stored tab).

**What the samples showed (2026-12-12, scratchpad, not the board):**
- Giphy's GIFs come at 200 px (`fixed_height` for wide ones, `fixed_width`
  for tall), slightly soft at 240. GIF files ran 20 KB-6 MB (median about
  1 MB) for 1-203 frames; the WebP versions are 2-4x smaller, but the
  picture control measured animated WebP at 300-470 ms a frame, far too slow
  to play, so GIF it is.
- The API lists each rendition's size and frame count up front, so a GIF
  too big is skipped before downloading. Each rendition has a
  `_downsampled` GIF too (fewer frames, far smaller): the fallback when the
  full one is over the cap. Frame counts aren't always right.
- The `rating` filter rates content, not topic: news GIFs still trend.
- Beta keys allow about 100 calls an hour; a list call returns 50 GIFs.

**How it works:**
- `giphy/Giphy` (network side) runs on the Feeds task, which already makes
  HTTPS requests one at a time, rather than a task of its own: no new stack
  in internal RAM. It fetches each feed's list (50 at a time, trending again
  after an hour), and when a screen's GIF is due, downloads the next one that
  fits (`fixed_*` up to 1.5 MB, else `fixed_*_downsampled`) into PSRAM,
  leaving 1 MB of PSRAM free as Makapix does, and opens it with `GifPlayer`.
- The control plays it like the picture control plays a GIF: the file stays
  compressed, and the picture loader (core 1) decodes one frame at a time
  onto the GIF's own canvas, then scales it into a 240x240 sprite; the render
  task swaps finished frames in. The picture loader becomes shared
  (`orbit/Loader`) so this costs no new stack either.
- params (all settings, saved; nothing live): `feed`, `query`, `rating`
  (`g` default, `pg`, `pg-13`, `r`), `changeSeconds` (60, 10-86400), `fit`,
  `transition`. GET adds the GIF showing (`gif`: id and title), which is
  state, not params, so it's never saved.
- PSRAM per giphy screen: the GIF file (up to 1.5 MB), its canvas (80-140
  KB) and two 240x240 sprites (230 KB).

**Board steps:**
1. Settings key, the shared loader, `giphy/Giphy`, the control, the web
   page's API docs and Stored tab. Check on one screen, then all five:
   trending and search, fill and fit, changes and transitions, frame rates,
   PSRAM and the largest internal block, no layout save on a GIF change.
   Done, checked on the board (2026-12-12; screen 2 trending every 30 s,
   screen 3 searching "cats" with `fit` every 60 s, Makapix on the others):
   - GIFs come and go on time (change time + download), each screen
     reports its `gif`, and a GIF change never saves the layout. A GIF over
     1.5 MB came as its `_downsampled` version (Dog Smile: 6 MB -> 239 KB).
   - Downloads are slow: 60-70 KB/s (38 KB in 2 s, 636 KB in 11.5 s, 1.5 MB
     in 22.7 s), which holds the Feeds task (weather, prices) that long.
     Probably the TCP window, not Giphy; Makapix will see the same.
   - Frame rates: GIF screens 13-40 fps; with big GIFs changing most of
     each frame the sender runs ~95% busy and other screens dip to ~10 fps.
   - Bug found: each listed GIF's id, title and URL (~170 characters) were
     Strings, so three small internal-RAM blocks per GIF, 50 a feed, held
     for good: free internal RAM fell from 131 to 103 KB, the largest block
     from 76 to 43 KB (11 KB with TLS open). Now fixed-size fields (a page
     is one PSRAM block), lists are parsed with a PSRAM allocator, and the
     control builds its feed only when the params change, not per frame:
     130 KB free, largest 73-75 KB, never under 58 KB with TLS open.
   - Also found: a key with a stray character (a bad paste) reached the URL
     and Giphy answered 400, logged as "can't reach Giphy".
2. Docs: README control table, `docs/giphy.md` if needed, version 0.6.0.
   Done: the README's control table, keys, source layout, credits and
   Versions (0.6.0). No `docs/giphy.md`: the params fit in the README and
   the board's page, and there's no upload API to describe.

**Attribution:** Giphy's API docs require its "Powered By GIPHY" marks,
conspicuously, wherever the API is used. A GIF screen bends Giphy's own
mark (dark-background, with logo) round the foot of the circle, on a
curved black tab just big enough for it (16 px deep, out to the glass's
edge, rounded inner corners), so the GIF fills the rest. Its ~2,300 pixels
are worked out once (14 KB of PSRAM) and put over each frame.
Open: the docs also say not to cache API responses or media URLs; the
board keeps a list of 50 for up to an hour.

**Command Center:** done (0.3.0): a `GiphyForm` with all four feeds, a
warning when several screens are on giphy, and the docs. The key isn't in
it: Command Center has no board settings page yet.

## Open decisions

- None right now.
