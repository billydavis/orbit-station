<div align="center">
  <img src="docs/logo.svg" alt="Orbit Station logo: a white hub with five coloured orbs on a cyan orbit" width="120" />

  <h1>Orbit Station</h1>

  <p>Five round screens on an ESP32-S3,<br><strong>each one showing whatever you send it</strong><br>— clocks, gauges, weather, prices, countdowns, live PC stats, your own drawings, animated pixel art from <a href="https://makapix.club">Makapix Club</a>, or trending GIFs from <a href="https://giphy.com">Giphy</a>.</p>

  <p>
    <img src="https://img.shields.io/badge/ESP32--S3-N16R8-E7352C?logo=espressif&logoColor=white" />
    <img src="https://img.shields.io/badge/PlatformIO-Arduino-F5822A?logo=platformio&logoColor=white" />
    <img src="https://img.shields.io/badge/display-LovyanGFX-2f5fb0" />
    <img src="https://img.shields.io/badge/screens-5%C3%97%20GC9A01-6a4fb0" />
    <img src="https://img.shields.io/badge/license-AGPL--3.0-green" />
  </p>
</div>

Firmware for a desk display of five 1.28" round screens, built around one
idea: every screen is a slot you fill over the network. There are no buttons
and no fixed widgets; a client (the
[OrbIt Command Center](https://github.com/billydavis/OrbIt-Command-Center)
desktop app, a script, `curl`) tells each screen what to show through a small
REST API, and the board remembers it.

<p align="center">
  <img src="docs/orbit-station.gif" alt="The breadboard prototype: five round screens in a row showing pixel art, the screensaver, an analog clock, Claude usage tanks and more pixel art" width="720" />
</p>

> **Status:** works on a breadboard prototype and has been through each of its
> build phases on real hardware (see [PLAN.md](PLAN.md)). Custom PCB layouts
> are in [hardware/](#circuit-boards-not-built-yet) but none has been built;
> until one has, build it on a breadboard as below.

## Where it came from

Orbit Station grew out of [**info-orbs**](https://github.com/brettdottech/info-orbs)
by [brett.tech](https://github.com/brettdottech), the open-source five-orb
desk display. Its OrbIt widget, which turned the orbs into five screens you
assign over an API, worked so well that it outgrew the original ESP32: there
wasn't the memory to decode Makapix's animated pixel art (images had to be
capped at 128 px and only the first frame shown) alongside everything else.

So this is OrbIt on its own, with more horsepower: an ESP32-S3 with 8 MB of
PSRAM and 16 MB of flash, new firmware with OrbIt at its core rather than one
widget among many, and the same orbit-api, so clients written for the info-orbs
OrbIt widget work unchanged. Thank you to brett.tech and everyone who has
contributed to info-orbs for the idea, the hardware it started on, and the
code this builds on.

## Parts

For the breadboard build. Quantities are for one Orbit Station.

| Part                                 | Qty | Notes                                                                                                                                                |
| ------------------------------------ | --- | ---------------------------------------------------------------------------------------------------------------------------------------------------- |
| ESP32-S3 N16R8 dev board             | 1   | 16 MB flash, 8 MB octal PSRAM. Built and tested on the Lonely Binary ESP32-S3 (Gold Edition, ESP32-S3-WROOM-1). Use its **USB** socket, not **UART** |
| ESP32-S3 screw terminal base         | 1   | Lonely Binary's base for that board; optional, but it makes the wiring much easier                                                                   |
| GC9A01 1.28" round TFT, 240×240      | 5   | The common 7-pin SPI modules: VCC, GND, SCL, SDA, DC, CS, RST (no backlight pin)                                                                     |
| AMS1117-3.3 regulator module         | 1   | Powers the screens. Pins are labelled VIN, OUT, GND (in that order on the common module)                                                             |
| Capacitor, 10 µF                     | 1   | Across the 3.3 V rail, at the regulator                                                                                                              |
| Capacitor, 100 nF ceramic            | 5   | One across VCC–GND at each screen's plug                                                                                                             |
| Solderless breadboard                | 1   | Half-size or larger, with power rails                                                                                                                |
| 7-wire cable per screen, up to 20 cm | 5   | Tested at 20 cm and 40 MHz SPI; keep them that short                                                                                                 |
| Jumper wires                         | —   | Board to breadboard                                                                                                                                  |
| 5 V USB-C power supply, 2 A or more  | 1   | Five screens plus WiFi need more than a laptop port reliably gives; a phone charger or powered hub is fine                                           |

A multimeter is very handy for checking the 3.3 V rail before connecting
screens.

## Wiring

<p align="center">
  <img src="docs/wiring.svg" alt="Wiring diagram: the ESP32-S3's GPIO12 (SCLK), GPIO11 (MOSI), GPIO13 (DC) and GPIO14 (RST) are shared by all five screens; GPIO10, 9, 8, 17 and 16 are each one screen's CS. The board's 5V pin feeds an AMS1117-3.3 module whose OUT and GND form the 3.3 V and GND rails that power the screens. The board's 3V3 pin is not used." width="900" />
</p>

| Signal       | ESP32-S3                  | Screens                               |
| ------------ | ------------------------- | ------------------------------------- |
| SPI clock    | GPIO12                    | SCL on all five                       |
| SPI data     | GPIO11                    | SDA on all five                       |
| Data/command | GPIO13                    | DC on all five                        |
| Reset        | GPIO14                    | RST on all five                       |
| Chip select  | GPIO10, 9, 8, 17, 16      | CS of screen 1, 2, 3, 4, 5 (one each) |
| 3.3 V        | AMS1117 **OUT**           | VCC on all five                       |
| Ground       | board GND and AMS1117 GND | GND on all five                       |
| 5 V          | board **5V**              | AMS1117 **VIN**                       |

Things that matter (each one learned the hard way on the prototype):

- **Power the screens from the AMS1117, never from the board's 3V3 pin.** The
  board's own regulator can't carry five screens and the WiFi radio together,
  and wiring both regulators to the same rail makes them fight. One board's
  regulator didn't survive it.
- **Check the AMS1117's orientation by its labels.** Turned round, VIN and GND
  swap places: it gets hot, the 5 V supply collapses and the board resets in a
  loop.
- **Wire by the labels, not the cable colours.** Screen cables don't agree on
  colours; on the prototype's, black is VCC and red is GND. Mark each plug's
  VCC side.
- **Plug screens in with the power off** where you can. A screen that is
  replugged while running recovers by itself within a few minutes.
- Keep screen cables to about 20 cm; the bus runs at 40 MHz.

## Build and flash

Requires [PlatformIO](https://platformio.org/) (the VS Code extension or the
`pio` command line). There are no prebuilt binaries; build it yourself:

```bash
pio run -e s3 -t upload        # build and flash over USB
pio device monitor             # serial log, 115200 baud
```

**First start.** With no WiFi saved, the board opens a hotspot called
`OrbitStation-xx` and the first screen shows what to do: join it from a phone,
pick your network on the page that opens (or browse to `192.168.4.1`), and
enter its password. Once it's online the screen shows its address,
`orbit-station-xx.local`. If it can't reach its network for a few minutes, the
hotspot opens again so you can fix it.

**Updates over WiFi.** After the first USB flash:

```bash
pio run -e s3-ota -t upload --upload-port orbit-station-xx.local
```

The board connects back to your PC to fetch the firmware, so allow incoming
TCP connections on port **47269** through your PC's firewall (Windows asks the
first time).

**Factory reset, without buttons.** Power the board on and off three times in
a row, each time for less than 10 seconds. The third start erases all
settings, WiFi included. Crashes, brownouts and flashing never count towards
this.

## Using it

Each screen shows one **control**, set with
`POST /orbit/api/v1/screens/{n}` (screens are numbered 0–4):

```bash
curl -X POST http://orbit-station-xx.local/orbit/api/v1/screens/2 \
     -H "Content-Type: application/json" \
     -d '{"control":"time","params":{"showDate":true,"showDay":true}}'
```

| Control       | Shows                                                                                                                                                                                                                                 |
| ------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `time`        | Digital time, optionally with date and weekday                                                                                                                                                                                        |
| `analogClock` | A clock face with hour, minute and second hands                                                                                                                                                                                       |
| `gauge`       | A ring, speedometer or instrument gauge for any value                                                                                                                                                                                 |
| `sysMonitor`  | CPU, GPU, RAM and drive temperature at a glance                                                                                                                                                                                       |
| `countdown`   | A timer that flashes "TIME'S UP"; `stop` puts back what was there                                                                                                                                                                     |
| `weather`     | Current conditions, temperature or forecast text (Visual Crossing)                                                                                                                                                                    |
| `ticker`      | A stock, crypto or forex price card (twelvedata)                                                                                                                                                                                      |
| `custom`      | Your own drawing: text, lines, shapes and arcs                                                                                                                                                                                        |
| `screensaver` | Asteroids, matrix rain, warp, an orrery or radar, or all in turn                                                                                                                                                                      |
| `makapix`     | Animated pixel art from Makapix Club, crisp or filling the screen, with a transition between pieces (`transition`: `random`, `none`, or an effect listed in `/orbit/api/v1/capabilities`). `credit: true` adds "art by *artist* · makapix.club" along the bottom (off by default). GET reports the artwork showing (`art`) |
| `claudeUsage` | Claude session and weekly limit use, reset countdowns, and whether the week is on pace (`session`, `week` in percent; `sessionResetsAt`, `weekResetsAt` in Unix seconds). `style`: `pace` (bars), `orbit` (rings) or `tanks` (liquid) |
| `picture`     | Your own pictures, uploaded by a client and cropped to the screen: one, or a slideshow (`seconds`, `order`, `transition`). Animated GIFs play. See [`docs/pictures.md`](docs/pictures.md)                                             |
| `giphy`       | Animated GIFs from Giphy: trending, a search, random (optionally by tag) or today's trending searches, changing every so often (`feed`, `query`, `rating`, `changeSeconds`, `fit`, `transition`). Needs a Giphy API key; shows Giphy's "Powered By GIPHY" mark at the bottom |
| `blank`       | Nothing                                                                                                                                                                                                                               |

The full request and response formats are the **orbit-api v1** spec, shared
with info-orbs' OrbIt widget: see
[`docs/orbit-api.md`](https://github.com/billydavis/OrbIt-Command-Center/blob/master/docs/orbit-api.md)
in OrbIt Command Center. `makapix`, `claudeUsage`, `picture` and `giphy` are Orbit
Station's additions, and so are clock face files for `analogClock`; their
details are in [`docs/pictures.md`](docs/pictures.md) and
[`docs/clock-faces.md`](docs/clock-faces.md).

**The board's own page**, at `http://orbit-station-xx.local/`, shows what
each screen is doing, memory and recent events; documents every endpoint and
control the firmware has, with a "Try it" for each GET (`#api`); and lists
what's stored on the board, by name and size, never values (`#storage`). The
board-wide endpoints are under `/api/v1`: `system`, `settings` (timezone,
units, weather location, and the API keys, reported masked), `log`,
`storage`, `makapix` and `capabilities`.

**Weather, prices and GIFs** need free API keys from
[Visual Crossing](https://www.visualcrossing.com/),
[twelvedata](https://twelvedata.com/) and
[Giphy](https://developers.giphy.com/) (create an app, choose API), set once:

```bash
curl -X POST http://orbit-station-xx.local/api/v1/settings \
     -H "Content-Type: application/json" \
     -d '{"weatherApiKey":"…","tickerApiKey":"…","giphyApiKey":"…","weatherLocation":"London, UK"}'
```

**Giphy's rules.** Using Giphy's API means agreeing to its
[API terms](https://developers.giphy.com/docs/api/). What that means here:

- **Attribution.** Giphy requires its "Powered By GIPHY" mark wherever its
  GIFs show. A giphy screen always shows Giphy's own mark, curved along the
  bottom on a black tab; the GIF fills the rest. Keep it there.
- **Calls.** A new key is a beta key, allowed 100 API calls an hour.
  Downloading the GIFs themselves doesn't count. For one screen changing
  every minute, trending and search use about 2 calls an hour (one call
  lists 50 GIFs), trending searches about 16, and random about 55 (one per
  GIF). Random changes at most every 40 s, so one random screen stays
  inside the limit. Plan on **one giphy screen**: several share the key's
  calls and the board's memory, and the key can run out (the board then
  waits 10 minutes and tries again). More calls need a production key,
  which Giphy grants on application.
- **Content.** Searches go to Giphy exactly as typed, and `rating` is
  Giphy's own content rating (`g` by default). It rates what's in a GIF,
  not its subject: news GIFs can still trend.
- **Caching.** Giphy's docs ask apps not to cache API responses. To stay
  inside the call limit, the board keeps the list of GIFs it's working
  through (up to 50) for up to an hour; the GIFs themselves are only held
  in memory while they play.

**Makapix** needs no keys. The first time a screen is set to `makapix`, it
shows a six-character code: register the board at
[makapix.club](https://makapix.club) with it, and art starts appearing. The
board keeps its own credentials from then on.

What each screen shows (and its settings) is saved on the board and comes
back after a restart. Live values a client keeps sending, like a gauge's
value, sysMonitor's readings or claudeUsage's percentages, are never written to flash, so updating them
every few seconds forever does no harm.

## How it works

| Piece        | What it does                                                                                                                                                                                                                                                                     |
| ------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Display core | Each screen has two 240×240 pictures in PSRAM. Controls draw a whole picture on one core; a sender on the other compares it with what the screen shows, 16×16 tiles at a time, and sends only the tiles that changed. About 20 frames per second on each of five screens at once |
| Controls     | One class per control: checks its params, draws its picture, and says which of its params are settings (saved) and which are live data (not saved)                                                                                                                               |
| Layout       | Which control each screen shows, saved in NVS only when it actually changes; drawings in their own LittleFS files                                                                                                                                                                |
| Feeds        | A background task fetches weather and prices, only for what a screen is showing, one HTTPS connection at a time                                                                                                                                                                  |
| Makapix      | Pairs the board as a Makapix player, fetches each feed's posts, and decodes PNG, GIF, WebP and BMP art into PSRAM for playback                                                                                                                                                   |
| Health       | A watchdog over every task, a memory watch, a quiet refresh of one screen every 30 s (so a replugged screen recovers), and an event log                                                                                                                                          |

## Circuit boards (not built yet)

> [!WARNING]
> **None of these boards has been made or tested.** They pass KiCad's
> electrical and design-rule checks, but no one has ordered one, soldered it,
> or run the firmware on it. The dev board's size and the USB-C socket's
> footprint are still unchecked against real parts. Don't order one expecting
> it to work: if you build one, open an issue and say how it went.

`hardware/` holds four layouts of the same carrier for the ESP32-S3 dev board,
each made by a script (`generate.py`) that writes the KiCad schematic and
board:

| Folder | Shape |
|---|---|
| `v1-compact` | 60 × 59 mm, all surface-mount, flat back |
| `v2-wide` | 60 × 60 mm, connectors side by side on one edge |
| `v3-compact-th` | 69 × 51 mm, through-hole connectors, USB-C power, expansion header |
| `v4-long` | 118 × 43 mm, like info-orbs, connectors along one edge, QR code |

[hardware/DESIGN.md](hardware/DESIGN.md) has the circuit, the parts with their
LCSC numbers, what each layout does, and the checks to make before ordering.

## Files

- `src/display/` — the five-screen driver: LovyanGFX setup, the tile-diff
  sender, re-initialising a screen without disturbing the others
- `src/orbit/` — the layout, saving and restoring it, the orbit-api routes,
  and the render task; `controls/` has one file pair per control
- `src/net/` — WiFi, the setup hotspot, mDNS, updates over WiFi, factory reset
- `src/data/Feeds` — weather and price fetching (the same task serves Giphy)
- `src/giphy/` — the Giphy client: lists, picking a size, downloads, and
  `GiphyMark.h`, Giphy's attribution mark (made by `scripts/giphy_mark.py`)
- `src/makapix/` — the Makapix player client and the image decoders
- `src/core/` — settings, timekeeping (SNTP and timezones), health
- `src/api/` — the board-wide endpoints
- `web/index.html` — the board's own page, gzipped into the firmware by
  `scripts/web_page.py`
- `lib/` — OpenFontRender (TrueType text) and libwebp (decode only), vendored
- `docs/wiring.svg` — the wiring diagram above, generated by
  `docs/make_wiring.py`
- `PLAN.md` — the build phases and what each one found on real hardware
- `hardware/` — the circuit board layouts (above): `kicadgen.py` is shared by
  each layout's `generate.py`, and `render.py` draws 3D pictures of one with a
  stand-in dev board; also the 3D-printed pod test and screen holder

## Versions

The version is on the board's page, in `GET /api/v1/system` (`firmware`) and
at the top of the serial log. Each major feature moves the minor number.

| Version | What it added |
|---------|---------------|
| 0.6.1 | Giphy's own "Powered By GIPHY" mark on giphy screens, curved along the bottom, as its API terms require; makapix screens report the artwork showing, so OrbIt Command Center can show it, and can credit the artist along the bottom (`credit`, off by default) |
| 0.6.2 | A GIF that won't download whole is skipped after a few tries, instead of holding a giphy screen on the last one |
| 0.6.3 | Fixes an occasional crash in a DNS lookup (every lookup now runs on lwIP's own thread); a crash dump waiting in flash is logged at startup, summarized in `/api/v1/system`, and can be downloaded (`GET /api/v1/crashdump`) and erased (`DELETE`) over WiFi |
| 0.6.4 | A giphy `fit` of `ambient`: the whole GIF, on a dim blur of its own colours instead of black. The blur follows the GIF, but is only redrawn when its colour has moved, so it costs little more on the wire than `fit` |
| 0.6.5 | The ambient fit for makapix too (`fit`: `ambient`): crisp art on a dim blur of its own colours instead of black |
| 0.6.0 | The giphy control: trending GIFs, a search, random or trending searches, a different GIF on each screen |
| 0.5.1 | Fix: Makapix art stuck after a day or two. The font cache was in internal RAM and split the memory HTTPS needs; Makapix now logs why art is stuck |
| 0.5.0 | The board's own web page: overview, API reference, what's stored, picture gallery and Clear cache |
| 0.4.0 | The picture control: your own photos and GIFs, one or a slideshow, uploaded from OrbIt Command Center |
| 0.3.0 | Analog clock faces: built-in faces, face files from Command Center's builder, sweep, second time zone |
| 0.2.0 | The claudeUsage control: Claude plan usage in three styles |
| 0.1.0 | The display core, WiFi setup and recovery, orbit-api v1 with its controls, Makapix art, transitions |

Versions before 0.5.0 were numbered afterwards, by the commits each feature
finished in; the firmware called itself 0.0.1 until then.

## Roadmap

- **A custom PCB**: a carrier for the dev board with its own 3.3 V supply for
  the screens, bulk capacitance for WiFi's current bursts, and five screen
  connectors laid out for short cables. Four layouts are drawn (see
  [Circuit boards](#circuit-boards-not-built-yet)); next is choosing one,
  checking it against the real parts and building it.
- Plug detection, so a screen is re-initialised the moment it's connected
- An enclosure

## Credits

- [info-orbs](https://github.com/brettdottech/info-orbs) by brett.tech and
  contributors: the project this grew out of, its OrbIt widget and orbit-api,
  and the weather icons
- [Makapix Club](https://makapix.club) ([fabkury/makapix](https://github.com/fabkury/makapix)):
  the pixel art and its player API
- [GIPHY](https://giphy.com): the GIFs, through its API. The "Powered By GIPHY" mark round a giphy screen (`src/giphy/GiphyMark.h`, made by `scripts/giphy_mark.py`) is Giphy's artwork from its attribution marks pack, not covered by this project's license
- [LovyanGFX](https://github.com/lovyan03/LovyanGFX) (MIT / BSD-2-Clause),
  [OpenFontRender](https://github.com/takkaO/OpenFontRender) with FreeType,
  [libwebp](https://github.com/webmproject/libwebp) (BSD),
  [PNGdec](https://github.com/bitbank2/PNGdec) and
  [AnimatedGIF](https://github.com/bitbank2/AnimatedGIF) (Apache 2.0),
  [ArduinoJson](https://arduinojson.org/) (MIT),
  [WiFiManager](https://github.com/tzapu/WiFiManager) (MIT)
- [Roboto](https://fonts.google.com/specimen/Roboto) (Apache 2.0) and
  timezone rules from [posix_tz_db](https://github.com/nayarsystems/posix_tz_db) (MIT)

## License

[GNU AGPLv3](LICENSE.txt), the license
[info-orbs](https://github.com/brettdottech/info-orbs) itself uses.
