# Orbit Station PCB, rev A: design spec

What the rev A board has to do, worked out from the breadboard rig. There are
two layouts of the same circuit, each a KiCad project made by its own
`generate.py` (see [Generated layouts](#generated-layouts)):

- `hardware/v1-compact/`: about 60 × 59 mm, all surface-mount on top, flat back.
- `hardware/v2-wide/`: about 60 × 60 mm, all five screen connectors side by
  side along one edge, through-hole parts, plus version 3's USB-C power input
  and expansion header. (It replaced a 198 × 36 mm strip on 2026-12-04.)
- `hardware/v3-compact-th/`: version 1's compact card (69 × 51 mm) with
  version 2's through-hole parts, plus a USB-C power input and an expansion
  header.
- `hardware/v4-long/`: 118 × 43 mm, shaped like info-orbs: the dev board at one
  end, all five connectors along one long edge, and the name, a QR code to the
  repo, the expansion header and the USB-C power input past the antenna.

## Scope

Rev A is a **carrier for the dev board**, as the README's roadmap says: the
Lonely Binary ESP32-S3 N16R8 plugs into female headers on it. The carrier adds
what the breadboard has and nothing it doesn't prove:

- the screens' own 3.3 V supply, fed from 5 V;
- bulk capacitance for WiFi's current bursts;
- five keyed screen connectors placed for 20 cm cables in a star;
- tidy, short SPI wiring, aiming to run at 80 MHz instead of the breadboard's 40.

The dev board keeps its USB socket, its own 3.3 V regulator for the ESP32-S3,
and its BOOT and RESET buttons, so the carrier needs no USB, no buttons and no
RF layout. **The pin map doesn't change**, so the firmware runs on it as it is.

Soldering the ESP32-S3-WROOM-1 module directly onto the board is left for a
later revision, once rev A has proved the rest.

## Block diagram

```
                 USB (PC or 5 V supply)
                        |
           +------------v-------------+
           |  Lonely Binary ESP32-S3  |   own 3.3 V regulator: ESP32 only
           |  N16R8 dev board         |   3V3 pin: NOT CONNECTED on the carrier
           +--+------------------+----+
              | 5V, GND          | GPIO 12 11 13 14, 10 9 8 17 16
              v                  |
   470 µF + 10 µF on 5 V         |
              |                  |
        AMS1117-3.3              |
              |                  |
         +3V3_SCR rail           |
         (screens only)          |
              |                  |
   +----------+------------------+--------------+
   |   J1     J2     J3     J4     J5           |
   |  screen 1 ...                 screen 5     |
   +--------------------------------------------+
     each: VCC GND SCL SDA DC CS RST, 100 nF + 10 µF
```

## Nets

| Net | From | To | Notes |
|---|---|---|---|
| `+5V` | dev board 5V pin | AMS1117 VIN, bulk caps | The only power the carrier takes |
| `+3V3_SCR` | AMS1117 VOUT | VCC of J1-J5, pull-ups, power LED | Screens only |
| `GND` | every dev board GND pin | ground plane | Tie all of them |
| dev board `3V3` | | nothing | Mark it no-connect. Wiring it to `+3V3_SCR` makes two regulators fight; that browned out the bench rig |
| `SCLK` | GPIO 12 | SCL on J1-J5 | Through a series resistor per port (below) |
| `MOSI` | GPIO 11 | SDA on J1-J5 | Through a series resistor per port |
| `DC` | GPIO 13 | DC on J1-J5 | Shared |
| `RST` | GPIO 14 | RST on J1-J5 | Shared; 10 kΩ pull-up to `+3V3_SCR` |
| `CS1`-`CS5` | GPIO 10, 9, 8, 17, 16 | CS on J1, J2, J3, J4, J5 | One per screen; 10 kΩ pull-up each |
| `SENSE1`-`SENSE5` | GPIO 42, 41, 40, 39, 38 | test pads only | Reserved for plug detection (see open decisions) |

J1 is screen 1, which the firmware calls screen 0 in the API.

GPIOs to keep off: 19 and 20 (USB), 47 and 48, 0, 3, 45 and 46 (strapping
pins), and 33-37 (used by the octal PSRAM on N16R8).

### Why the pull-ups

While the ESP32-S3 boots, or is held in reset during a flash, its GPIOs float.
A 10 kΩ pull-up on each CS keeps every screen deselected so noise on the bus
can't write to it, and one on RST keeps the screens out of reset. Pull them to
`+3V3_SCR`, the screens' own supply.

### Series resistors on SCLK and MOSI

Five cables hang off each of these lines, and at 80 MHz their reflections are
what's most likely to stop it working. Give each port its own 0603 resistor on
SCLK and on MOSI, placed close to where the line splits near the dev board.
Fit 22 Ω to start; 0 Ω turns them off, and 33-47 Ω calms more ringing if
80 MHz is flaky. That's ten resistors, and the cheapest way to tune the bus
without a new board.

## Screen connector

7 pins, vertical, keyed so the plug can't go in the wrong way round.

- **Version 1:** JST PH, 2.0 mm pitch, surface-mount (B7B-PH-SM4-TB or a
  clone). XH has no 7-pin surface-mount part, and version 1 keeps the back
  flat. Ready-made PH leads are easy to find; crimping PH needs a fine tool.
- **Version 2:** JST XH, 2.5 mm pitch, through-hole (B7B-XH-A), the protoboard
  plan's connector. Stronger, easy to crimp, and its leads show on the back.

The pin order follows the screen's own header, so a harness is
straight-through:

| Pin | Signal |
|---|---|
| 1 | VCC (`+3V3_SCR`) |
| 2 | GND |
| 3 | SCL (`SCLK`) |
| 4 | SDA (`MOSI`) |
| 5 | DC |
| 6 | CS (that port's) |
| 7 | RST |

The silkscreen labels each connector "SCREEN 1" to "SCREEN 5" and says that pin
1 is VCC. The screen cables' colours don't follow convention (black is VCC, red
is GND), so check pin 1 rather than the wire colour.

Per connector: 100 nF ceramic and 10 µF ceramic across VCC and GND, right at
the pins.

## Power

### Budget

| Load | Typical | Peak | Notes |
|---|---|---|---|
| ESP32-S3 (WiFi on) | ~100 mA | ~350 mA | WiFi transmit bursts, from the datasheet |
| Each screen | ~30-50 mA (estimate) | | Backlight always on, there's no BL pin |
| Five screens | ~150-250 mA | | **Measure before ordering**, below |
| Total from USB | ~250-350 mA | ~600 mA | |

**Measure the screen current before ordering.** On the breadboard, put the
multimeter (on its mA or A range) in series between the AMS1117's OUT and the
3.3 V rail, with all five screens showing something bright. Write the result
here.

The peak can go over the 500 mA a USB 2.0 port promises. That has been fine
on the bench, and the bulk capacitance covers WiFi's short bursts, but a weak
port or long cable may not cope (see open decisions).

### Regulator

AMS1117-3.3 in SOT-223: the same part the breadboard proved. It takes up to
1 A; at 300 mA it turns about 0.5 W into heat, so give its tab a copper area
of a few cm² on both layers, joined with vias. It's soldered on the board, so
the reverse-polarity mistake made twice with the plug-in module can't happen.

- Input: 10 µF ceramic at VIN.
- Output: 22 µF at VOUT. The datasheet asks for some ESR (tantalum); the
  ceramic-capped modules on the bench work, but a 22 µF tantalum is the safe
  choice if the parts list allows it.

### Bulk capacitance

470 µF electrolytic on `+5V`, near the dev board's 5V pin, as PLAN.md's power
notes ask. It sits under the dev board, so it has to be low: a 6.3 × 7.7 mm
surface-mount can (6.3 mm across, 7.7 mm tall, 6.3 V; LCSC C72520). The dev
board sits about 11 mm above the carrier (8.5 mm socket plus the 2.5 mm
plastic of its own pins), which leaves about 3 mm; check that on the real
parts. A 10 V part would want a taller can that might not fit.

### Power LED

A small LED with a 1 kΩ resistor on `+3V3_SCR`, so you can see at a glance that
the screens have power.

## Dev board footprint

**Measure the dev board before drawing its footprint.** Count the pins on each
side, and measure the distance between the two rows (centre to centre) with
calipers. ESP32-S3 DevKitC-style boards are usually 2 × 22 pins at 2.54 mm
pitch, but the row spacing varies between makers. Check every pin's label
against the board's silkscreen and note the GPIO numbers in the schematic.

- Female 2.54 mm sockets (1 × 22, vertical) so the board plugs in and can be
  swapped. That matters: one board's regulator has already died. Version 1
  uses surface-mount sockets (support the dev board when plugging USB in);
  version 2 uses through-hole ones, which are stronger.
- **Antenna:** the dev board's antenna end must hang over the carrier's edge,
  or sit over a cut-out with no copper on any layer under it. Copper there
  detunes it and weakens WiFi.
- Keep the dev board's USB socket reachable at the board's edge.

## Layout

- **Four layers** (signal, ground, power, signal): a solid ground right under
  the SPI lines makes 80 MHz much more likely. The second layer is all `GND`,
  the third all `+3V3_SCR`.
- **SPI as a short trunk then a star:** SCLK and MOSI run from the dev board to
  one point, split there through their series resistors, and each branch runs
  to its connector. Keep SCLK away from the other lines, or put ground on both
  sides of it.
- **One side.** The dev board, the connectors and every part are on the top
  side. Version 1 is all surface-mount, so its back is flat; version 2's
  through-hole leads show on the back.
- **Test points:** `+5V`, `+3V3_SCR`, `GND`, `SCLK`, `MOSI`, `DC`, `RST`, and
  the five sense pads.
- **Mounting holes:** M3; two on version 1, four corner holes on version 2.
- **Silkscreen:** board name, revision (rev A), "AGPL-3.0", and "3V3: no
  connection" next to the dev board's 3V3 pins.

Design rules for JLCPCB's standard service: 0.127 mm (5 mil) traces and spacing
minimum, 0.3 mm vias (0.6 mm pad). Use 0.2 mm or more for signals where
there's room, and 0.5 mm or more for `+5V` and `+3V3_SCR`.

## Parts

LCSC numbers looked up on 2026-12-04 (the passives were checked against
third-party copies of JLC's basic-parts list). Stock and basic/extended status
change, so check them in JLC's parts library when ordering. Basic parts have
no extra fee; each extended part type adds about $1.50-3 per order.

| Part | Qty | Package | LCSC | Notes |
|---|---|---|---|---|
| AMS1117-3.3 | 1 | SOT-223 | C6186 (basic) | Screen regulator |
| 470 µF electrolytic: 10 V RS RVT1A471M0607 (version 4), or 6.3 V ROQANG RVT0J471M0607 | 1 | SMD can 6.3 × 7.7 mm | C19077962 (extended; JLC Economic OK) / C72520 (extended; JLC Standard PCBA only) | Bulk on 5 V, under the dev board. Version 4 uses C19077962 so Economic assembly can fit it; versions 1-3 still name C72520 |
| 22 µF ceramic | 1 | 0805 | C45783 (basic) | Regulator output |
| 10 µF ceramic | 1 | 0805 | C15850 (basic) | Regulator input |
| 10 µF ceramic | 5 | 0603 | C19702 (basic) | One per connector |
| 100 nF ceramic | 5 | 0603 | C14663 (basic) | One per connector |
| 10 kΩ | 6 | 0603 | C25804 (basic) | Pull-ups, five CS and RST |
| 22 Ω | 10 | 0603 | C23345 (basic) | SPI series resistors |
| 1 kΩ | 1 | 0603 | C21190 (basic) | Power LED |
| LED, red | 1 | 0603 | C2286 (basic) | Power LED |
| JST B7B-PH-SM4-TB | 5 | SMD, vertical | C495700 | Screen connectors, version 1 |
| JST B7B-XH-A | 5 | Through-hole, vertical | C144398 | Screen connectors, versions 2 and 3 (not the B7B-XH-AM, C161874) |
| USB-C 6-pin power-only receptacle, GCT USB4125-GF-A | 1 | SMD + through-hole shell, horizontal | C3151650 (extended; low LCSC stock, about 68 when checked) | Power input. Version 4 has it; versions 2 and 3 use the same footprint and can take the same number. KiCad's footprint is drawn for this exact part. Cheaper clones (SHOU HAN TYPE-C 6P, C456012 / C668623) would need their own footprint |
| SS34 Schottky, 3 A 40 V | 1 | SMA | C8678 (basic) | Power input diode, versions 2, 3 and 4 |
| 5.1 kΩ | 2 | 0603 | C23186 (basic) | USB-C CC pull-downs, versions 2 and 3 |
| 4.7 kΩ | 2 | 0603 | C23162 (basic) | I2C pull-ups, versions 2 and 3 |
| Pin header 1 × 6, 2.54 mm, male (BOOMELE 2.54-1x6P) | 1 | Through-hole | C37208 | Expansion header, versions 2 and 3 (can be left off) |
| Female socket, 2.54 mm, 1 × 22, 8.5 mm tall: Sullins NPPC221LFBN-RC | 2 | Through-hole (v2, v3, v4) / SMD (v1) | C7016042 (extended; gold, 8.51 mm; JLC can assemble it) | For the dev board. Version 4 has the number; versions 2 and 3 take the same part. JLC keeps parts bought for assembly and won't ship them loose, so to solder them yourself buy the Sullins PPTC221LFBN-RC (tin, 8.51 mm) from DigiKey or Mouser. Older fallback: a 1 × 20 (C124410) plus a 1 × 2 (C124411) per row. SMD 22-pin sockets are hard to find anywhere |

## Open decisions

1. **Plug detection.** The README roadmap lists it, but 7-pin cables have no
   spare wire to sense with. Options: an 8-pin connector with a sense wire
   that the screen end ties to GND (the GPIO uses its pull-up and reads low
   when a screen is plugged in), which means re-making the harnesses; or stay
   7-pin and keep the firmware's periodic re-init. Rev A as written stays
   7-pin, with the sense GPIOs on pads so the idea can be tested with a wire.
2. **Separate 5 V input.** Version 3 has one (below); versions 1 and 2 don't. If the screens and WiFi together are too much for a
   USB port, the carrier could take 5 V from a USB-C power-only socket or a
   barrel jack. Then the dev board's USB and that input both feed 5 V, and they
   need a diode or ideal-diode switch between them. Only worth it if the
   measured current or a weak port makes it necessary.
3. **Board shape and connector placement** depend on where the board sits in
   the pillar enclosure (in the base, or behind the pods). That's why there
   are two layouts; move connectors or holes in their `generate.py` once the
   enclosure is decided.
4. **Vertical or side-entry connectors.** Vertical connectors keep the board
   compact and send the cables straight up. Side-entry ones
   (S7B-PH-SM4-TB) would lead them out flat along the mounting surface, but
   each one needs a board edge.

## Generated layouts

Each layout's `generate.py` lists its parts and where they go; the shared
`hardware/kicadgen.py` writes the schematic and the board, routes every track
and runs ERC and DRC. Run it with KiCad's own Python, with KiCad closed:

```powershell
& "C:\Program Files\KiCad\10.0\bin\python.exe" hardware\v1-compact\generate.py
& "C:\Program Files\KiCad\10.0\bin\python.exe" hardware\v2-wide\generate.py
```

It prints unrouted connections and every ERC and DRC problem, and leaves the
reports, the netlist, renders of both sides and a schematic PDF in the layout's
`out/` folder (ignored by git). The design rules in the `.kicad_pro` are kept.
Changes made by hand in KiCad are lost the next time it runs, so either change
the script, or stop using it and edit in KiCad from then on.

To see a layout as it will look built, run `hardware\render.py` the same way
with the layout's folder (`v1-compact`, `v2-wide`, `v3-compact-th` or `v4-long`). It
writes `preview-top.png` and `preview-iso.png` with a stand-in dev board
plugged in, and `board-iso.png` and `board-back.png` of the bare carrier, to
that layout's `out/`. KiCad has no model of the whole dev board, so the
stand-in is a plain board of the assumed size with the WROOM module, a USB
socket and its pin headers; it goes in a copy of the board, never the real one.

All of them are 4-layer boards (GND on the second layer, `+3V3_SCR` on the third, GND
pours on the outer layers).

### Version 1: compact (`v1-compact/`)

About 60 × 59 mm, everything surface-mount on top.

- The dev board lies across the middle with its USB end at the right edge and
  its antenna end past the left edge, over a copper keep-out on every layer.
- Screens 1-3 plug in below it, screens 4 and 5 above it, each with its two
  capacitors and its CS pull-up between the connector and the dev board.
- Under the dev board: the regulator, the bulk capacitor, the ten SPI series
  resistors, the RST pull-up and one mounting hole. You reach the hole by
  unplugging the dev board.
- Top left, outside the dev board: the twelve test points, the power LED and
  the other mounting hole.

### Version 2: wide, connectors on one edge (`v2-wide/`)

About 60 × 60 mm, through-hole sockets and JST XH connectors.

- The dev board runs along the top edge, its USB end flush with the left edge
  and its antenna hanging 3 mm past the right edge over the keep-out.
- Screens 1-5 stand side by side along the bottom edge, 9 mm apart, turned so
  every cable leaves the same way. Pin 1 (VCC) is at the top of each, nearest
  its 100 nF, 10 µF and CS pull-up. The plugs are close together: unplug one
  by gripping its plug, not by reaching between them.
- Each screen's two 22 Ω resistors sit just above it, under the dev board's
  edge; SCLK and MOSI run along a short trunk and drop to each one.
- Under the dev board: the regulator and its capacitors, the bulk capacitor,
  the power input's diode, the RST pull-up, the test points (by the sense
  pins) and two mounting holes. Reach those with the dev board unplugged.
- Bottom left: the USB-C power input ("5V IN") with its CC resistors, the
  power LED, and the third mounting hole. Bottom right: the expansion header
  with its I2C pull-ups. Both work as on version 3 (below).

### Version 3: compact, through-hole (`v3-compact-th/`)

69 × 51 mm. Version 1's arrangement with version 2's through-hole sockets and
JST XH connectors; everything on top, through-hole leads on the back.

- The dev board lies across the middle, antenna past the left edge over the
  keep-out. Screens 1-3 plug in below it, screens 4 and 5 above it, with the
  test points, power LED and a mounting hole in the top-left corner. The
  second hole is under the dev board.
- The board runs 9 mm past the dev board's USB end, and that strip holds the
  two additions:
  - **USB-C power input** (`J8`, right edge, "5V IN"): power only, with
    5.1 kΩ on each CC pin so a charger gives 5 V, and an SS34 Schottky (`D2`)
    into `+5V` so the board can't feed back into the charger. The dev board's
    USB still works for flashing and serial. The diode drops about 0.4 V, so
    `+5V` is about 4.6 V when powered this way. That's plenty for the AMS1117.
  - **Expansion header** (`J9`, 1 × 6, 2.54 mm): `+3V3_SCR`, GND, I2C SDA
    (IO4) and SCL (IO5) with 4.7 kΩ pull-ups, and IO6 and IO7 spare (all
    four can read analog values too). The firmware doesn't use it, and the
    screen bus is unchanged. Leave the header unfitted if nobody needs it.
- **Powering it.** Any of the three USB-C sockets will do: either of the
  dev board's two (its 5V pin then feeds the carrier, as on versions 1 and 2)
  or the carrier's own (D2 then feeds `+5V`, and the dev board runs from its
  5V pin). Plugging several in at once is safe if the dev board has a diode
  from each of its USB sockets to its 5V rail, as Espressif's DevKitC-1
  does: the supplies are then diode-OR'd and none feeds another. Whichever
  is a little higher carries the load, so with a PC on the dev board and a
  charger on the carrier, the PC may still supply most of the current. If
  that matters, a charger on the carrier alone is the cleanest.
- **Checked 2026-12-05:** the dev board's 5V pin reads 4.61 V powered from
  its native USB port and 4.60 V from its UART port, about 0.4 V under the USB
  supply: a Schottky diode on each port, so the supplies
  are diode-OR'd and the carrier's USB-C can be plugged in alongside the dev
  board's USB. (Lonely Binary's S3 page doesn't say; its classic ESP32 page
  does, "through a Schottky diode".)

### Version 4: long, connectors on one edge (`v4-long/`)

**Ordered from JLCPCB on 2026-12-06** (Economic assembly, top side), not yet
built or tested. JLC fits every part except J6/J7, the dev board sockets (out
of stock there; Sullins PPTC221LFBN-RC soldered by hand). C1 is the 10 V
C19077962, which Economic assembly allows. In JLC's placement preview, C1 and
J9 needed their rotations changed from Fabrication Toolkit's output (C1 0°,
J9 0°); check them again on a re-order.

118 × 43 mm, through-hole sockets and JST XH connectors, version 3's
additions.

- The dev board sits at the left end, its USB sockets flush with the left
  edge; its antenna points along the board over a keep-out that runs 10 mm
  past it (±9.5 mm across, the module's width).
- Screens 1-5 lie along the bottom edge, pins in a row along it, 24 mm apart,
  so all five cables leave the same edge. Each has its 10 µF, 100 nF, two
  22 Ω resistors and CS pull-up in a row just above it. SCLK and MOSI run as a
  trunk along the board (about 10 cm to screen 5).
- Screens 3 and 4 sit about 11 mm below the antenna; their plugs and cables
  may cost a little WiFi range.
- Under the dev board: the regulator, its capacitors, the bulk capacitor, the
  RST pull-up and a mounting hole.
- Past the antenna: "ORBIT STATION", the repo's address, a 12 mm QR code to
  it (KiCad draws it on the silkscreen; no vias are allowed under it), the
  expansion header with its pull-ups, the power LED, the twelve test points,
  and at the right end the USB-C power input ("5V IN") with its diode and CC
  resistors, plus two mounting holes.

**The dev board's pin names are checked; its size is still assumed.** On
2026-12-04 both rows in `kicadgen.py` (`DEV_J1`, `DEV_J3`) matched Lonely
Binary's own pinout page for the S3 Gold board pin for pin (their L1-L22 and
R1-R22, https://learn.lonelybinary.com/pinouts/esp32-s3). Like Espressif's
DevKitC-1, it has two USB-C sockets: the ESP32-S3's own USB (GPIO19/20) and a
USB-UART bridge (GPIO43/44). The page doesn't give the board's size, the row
spacing, or which end pin 1 is at. Measured with calipers on 2026-12-05: the
rows are **22.86 mm (0.9") apart**, not the DevKitC-1's 25.4 mm (23.6 mm
outside to outside across, 53.9 mm along a row, so 2.54 mm pitch). A 1:1 print
made with 25.4 mm didn't line up; all four layouts now use 22.86 mm. The board's
size (62.74 × 28 mm) and pin 1 (3V3) at the antenna end are still the
DevKitC-1's figures. Lonely Binary's pinout image (2026-12-05) confirms every
pin of both rows and pin 1 (3V3) at the antenna end, opposite the two USB-C
sockets. The board itself measures 62.6 × 25.6 mm, 70.2 mm long counting the
antenna and USB sockets that stick out past its ends. A true 1:1 print of
version 4 (2026-12-06) lined up with every pin, so the footprint matches the
real board.

## Before ordering

- [x] Dev board's 5V pin has a diode from its USB on each port (4.61 V native USB, 4.60 V UART)
- [ ] Screen current measured and the budget filled in
- [x] Dev board row spacing measured (22.86 mm) and pitch confirmed (2.54 mm)
- [x] Pin 1 (3V3) at the antenna end, every pin name matched (Lonely Binary's image)
- [x] Dev board size measured (62.6 × 25.6 mm, 70.2 mm with antenna and USB)
- [x] Footprint checked on a true 1:1 print (2026-12-06): every pin lines up
- [x] Antenna clear of copper (a keep-out in every layout)
- [x] Dev board 3V3 pin not connected to anything
- [x] Each connector's pin 1 and screen number on the silkscreen, matching the
      firmware's order (J1 = GPIO 10 ... J5 = GPIO 16)
- [x] DRC and ERC clean in KiCad (all four layouts, 2026-12-05)
- [ ] Gerbers checked in the manufacturer's viewer
