"""Orbit Station carrier, version 3: version 1's compact card with through-hole connectors.

About 69 x 62 mm. The dev board lies across the middle on through-hole sockets (USB toward the
right edge, antenna past the left edge); screens 1-3 plug in below it and 4-5 above it, on
JST XH through-hole connectors. It adds two things the others don't have:

- a USB-C socket on the right edge for 5 V power only, through a Schottky diode, so a 2 A
  charger can run the board while the dev board's USB is used for flashing or not at all;
- a 6-pin expansion header (3V3, GND, I2C SDA/SCL with pull-ups, two spare GPIOs) for
  whoever wants sensors or buttons. The firmware doesn't use it; the screen bus is unchanged.

Run with KiCad's own Python, KiCad closed (see ../kicadgen.py and ../DESIGN.md):

    & "C:\\Program Files\\KiCad\\10.0\\bin\\python.exe" hardware\\v3-compact-th\\generate.py
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import kicadgen  # noqa: E402
from kicadgen import *  # noqa: E402,F403

d = Design(HERE, "orbit-station-v3", "Orbit Station carrier, version 3 (compact, through-hole)")

# Expansion pins: four neighbours on the J1 row, all free in include/pins.h and ADC-capable.
EXP = {"IO4": "I2C_SDA", "IO5": "I2C_SCL", "IO6": "EXP_IO6", "IO7": "EXP_IO7"}

GAP = 4.0  # between the dev board's sockets and the connector rows (holds each screen's caps)
SOCKET_HALF = 1.81  # through-hole socket courtyard half-width
XH_UP, XH_DOWN = 2.9, 3.94  # XH courtyard above / below its pin row
XH_LEFT, XH_LEN = 3.0, 21.0  # XH courtyard from pin 1 leftwards, and its length
pin_x = [-(DEV_PINS - 1) / 2 * DEV_PITCH + i * DEV_PITCH for i in range(DEV_PINS)]
ROW_Y = DEV_ROW_SPACING / 2  # J1 row at +ROW_Y, J3 row at -ROW_Y
SOCK_EDGE = ROW_Y + SOCKET_HALF
LEFT = pin_x[0] - 1.7  # the antenna end hangs 3 mm past this edge
DEV_RIGHT = LEFT - 3.0 + DEV_LENGTH  # the dev board's USB end
RIGHT = DEV_RIGHT + 9.3  # room beside it for the USB-C power socket and the header
SPARE = (RIGHT - LEFT - 0.6 - 3 * XH_LEN) / 2  # between connectors in a row
CONN_X = [LEFT + 0.3 + XH_LEFT + k * (XH_LEN + SPARE) for k in range(3)]  # pin 1 of each
YB = SOCK_EDGE + GAP + XH_UP  # bottom row pin line (screens 1-3)
YT = -(SOCK_EDGE + GAP + XH_DOWN)  # top row pin line (screens 4-5)
BOTTOM = YB + XH_DOWN + 0.3
TOP = YT - XH_UP - 0.3
GAP_Y = SOCK_EDGE + GAP / 2
SCREENS = [(CONN_X[0], YB), (CONN_X[1], YB), (CONN_X[2], YB), (CONN_X[1], YT), (CONN_X[2], YT)]
d.outline = (LEFT, TOP, RIGHT, BOTTOM)
d.keepouts = [(LEFT, -ROW_Y + 1.5, pin_x[0] + 4.2, ROW_Y - 1.5)]  # under the antenna
d.widths["VBUS_IN"] = 0.5
d.solid_zone = {"J8"}  # the USB-C shell pads sit among fine pads: join them to the pours solidly
d.solid_pads = {("J7", "21"), ("J7", "22"), ("J6", "22")}  # GND pins hemmed in by tracks

SOCK = "Connector_PinSocket_2.54mm:PinSocket_1x22_P2.54mm_Vertical"
d.part("J6", "DevJ1", "Socket 1x22 2.54mm", SOCK, "", pin_x[0], ROW_Y, 90,
       dev_nets(DEV_J1, EXP), "Dev board header J1 (all the screen signals, 5V, expansion)")
d.part("J7", "DevJ3", "Socket 1x22 2.54mm", SOCK, "", pin_x[0], -ROW_Y, 90,
       dev_nets(DEV_J3), "Dev board header J3 (GND, sense pins)")
for i, (x0, cy) in enumerate(SCREENS):
    n = i + 1
    gy = GAP_Y if cy > 0 else -GAP_Y
    cx = x0 + 7.5  # the connector's middle
    d.part(f"J{n}", "Screen", f"Screen {n}", "Connector_JST:JST_XH_B7B-XH-A_1x07_P2.50mm_Vertical",
           "C144398", x0, cy, 0, screen_pins(n), "JST XH 7-pin vertical, through-hole (B7B-XH-A)")
    d.part(f"C{3 + n}", "C", "100nF", C0603, "C14663", cx - 4.9, gy, 0, {"1": "+3V3_SCR", "2": "GND"})
    d.part(f"C{8 + n}", "C", "10uF", C0603, "C19702", cx - 8.0, gy, 180, {"1": "+3V3_SCR", "2": "GND"})
    d.part(f"R{10 + n}", "R", "10k", R0603, "C25804", cx + 7.5, gy, 0, {"1": f"CS{n}", "2": "+3V3_SCR"}, "CS pull-up")
    d.part(f"R{n}", "R", "22", R0603, "C23345", 8.5, -4 + 2 * i, 0, {"1": "SCLK", "2": f"SCL{n}"}, "SCLK series resistor")
    d.part(f"R{5 + n}", "R", "22", R0603, "C23345", 2.5, -4 + 2 * i, 0, {"1": "MOSI", "2": f"SDA{n}"}, "MOSI series resistor")
    d.silk.append((f"SCREEN {n}", cx + 1.5, gy, 0.8, 0))  # between the connector and the dev board

# Under the dev board: the screen supply, the bulk capacitor, the power input's diode.
d.part("R16", "R", "10k", R0603, "C25804", 13.0, 6.0, 90, {"1": "RST", "2": "+3V3_SCR"}, "RST pull-up")
d.part("U2", "AMS1117", "AMS1117-3.3", SOT223, "C6186", 15.5, -5.8, 0,
       {"1": "GND", "2": "+3V3_SCR", "3": "+5V"}, "Screen supply")
d.part("C1", "CP", "470uF 6.3V", "Capacitor_SMD:CP_Elec_6.3x7.7", "C72520", 25.6, -4.4, 0,
       {"1": "+5V", "2": "GND"}, "Bulk on 5V, 6.3 x 7.7 mm (fits under the dev board)")
d.part("C2", "C", "10uF", C0805, "C15850", 14.0, -0.9, 0, {"1": "+5V", "2": "GND"}, "Regulator input")
d.part("C3", "C", "22uF", C0805, "C45783", 18.2, -0.9, 0, {"1": "+3V3_SCR", "2": "GND"}, "Regulator output")

# Power input: USB-C, power only. 5.1k on each CC pin asks the charger for 5 V (up to 3 A).
USB_Y = 8.0
d.part("J8", "USBC", "USB-C power", "Connector_USB:USB_C_Receptacle_GCT_USB4125-xx-x_6P_TopMnt_Horizontal",
       "", RIGHT - 3.4, USB_Y, 90,
       {"A9": "VBUS_IN", "B9": "VBUS_IN", "A5": "CC1", "B5": "CC2", "A12": "GND", "B12": "GND", "SH": "GND"},
       "USB-C receptacle, power only (GCT USB4125 or equivalent 6-pin)")
d.part("D2", "D", "SS34", "Diode_SMD:D_SMA", "C8678", 24.5, 7.0, 0, {"1": "+5V", "2": "VBUS_IN"},
       "Schottky: USB-C power in, can't feed back into it")
d.part("R18", "R", "5.1k", R0603, "C23186", DEV_RIGHT - 1.4, USB_Y - 3.6, 90, {"1": "CC1", "2": "GND"}, "USB-C CC1")
d.part("R19", "R", "5.1k", R0603, "C23186", DEV_RIGHT - 1.4, USB_Y + 3.0, 90, {"1": "CC2", "2": "GND"}, "USB-C CC2")

# Expansion header, beside the dev board's USB end.
HDR_X = RIGHT - 2.4
HDR_Y = -12.0  # pin 1
d.part("J9", "Conn6", "Expansion", "Connector_PinHeader_2.54mm:PinHeader_1x06_P2.54mm_Vertical", "C37208",
       HDR_X, HDR_Y, 0, {"1": "+3V3_SCR", "2": "GND", "3": "I2C_SDA", "4": "I2C_SCL", "5": "EXP_IO6", "6": "EXP_IO7"},
       "Expansion: 3V3, GND, I2C, two GPIOs (IO4-IO7). Not used by the firmware")
d.part("R20", "R", "4.7k", R0603, "C23162", HDR_X - 3.0, -8.7, 90, {"1": "I2C_SDA", "2": "+3V3_SCR"}, "I2C pull-up")
d.part("R21", "R", "4.7k", R0603, "C23162", HDR_X - 3.0, -5.0, 90, {"1": "I2C_SCL", "2": "+3V3_SCR"}, "I2C pull-up")
for k, label in enumerate(["3V3", "GND", "SDA", "SCL", "IO6", "IO7"]):
    d.silk.append((label, HDR_X - 5.3 if k < 2 else HDR_X - 5.8, HDR_Y + 2.54 * k, 0.8, 0))

d.part("D1", "LED", "LED", LED0603, "C2286", -26.0, -GAP_Y + 0.4, 0, {"1": "GND", "2": "LED_A"}, "Screen power LED")
d.part("R17", "R", "1k", R0603, "C21190", -23.0, -GAP_Y + 0.4, 180, {"1": "+3V3_SCR", "2": "LED_A"})

TP_COLS = [-19.4, -16.4, -13.4, -10.4]
TP_ROWS = [TOP + 2.0, TOP + 5.3, TOP + 8.6]
for i, (net, label) in enumerate(TPS):
    d.part(f"TP{i + 1}", "TP", label, TP_PAD, "", TP_COLS[i % 4], TP_ROWS[i // 4], 0, {"1": net}, "Test point")
    d.silk.append((label, TP_COLS[i % 4], TP_ROWS[i // 4] + 1.6, 0.8, 0))
d.part("H1", "Hole", "M3", HOLE, "", LEFT + 3.8, TOP + 3.8, 0, {})
d.part("H2", "Hole", "M3", HOLE, "", -17.5, 0.0, 0, {},
       "Under the dev board: screw the carrier down before plugging the board in")

d.silk += [("ORBIT STATION v3", -3.0, -ROW_Y + 4.5, 1.2, 0), ("AGPL-3.0", -3.0, -ROW_Y + 6.3, 0.8, 0),
           ("Screen pin 1 = VCC", -10.0, -ROW_Y + 8.0, 0.8, 0),
           ("3V3: no connection", pin_x[0] + 7.0, ROW_Y - 3.6, 0.8, 0),
           ("<- ANTENNA", LEFT + 1.2, 0, 1.0, 90), ("5V IN", DEV_RIGHT + 0.9, USB_Y, 0.8, 90)]
d.fab.append((DEV_RIGHT - DEV_LENGTH, -DEV_WIDTH / 2, DEV_RIGHT, DEV_WIDTH / 2))
d.fab_text.append(("Dev board (ESP32-S3 N16R8)", 0, 0, 1.0))

# Schematic: the new parts go in the free space under the dev board's headers.
kicadgen.SCH_POS.update({"J8": (50.8, 162.56), "D2": (71.12, 162.56), "R18": (86.36, 162.56),
                         "R19": (99.06, 162.56), "J9": (129.54, 162.56), "R20": (149.86, 162.56),
                         "R21": (162.56, 162.56)})
d.notes += [(25.4, 147.32, "Power in: USB-C, 5 V only, through D2 so it can't feed back into the charger.", 1.8),
            (25.4, 152.4, "If the dev board ties its 5V pin straight to its own USB, don't plug both in at once.", 1.8),
            (114.3, 147.32, "Expansion: I2C on IO4/IO5 (4.7k pull-ups), spare IO6/IO7. Firmware doesn't use it.", 1.8)]

# The expansion nets go early: they cross the whole board to the header and get boxed in otherwise.
ROUTE = (["+5V", "VBUS_IN", "EXP_IO6", "EXP_IO7", "I2C_SDA", "I2C_SCL", "SCLK", "MOSI"]
         + [f"SCL{n}" for n in range(1, 6)] + [f"SDA{n}" for n in range(1, 6)]
         + [f"CS{n}" for n in range(1, 6)] + ["DC", "RST", "CC1", "CC2", "LED_A"] + [f"SENSE{n}" for n in range(1, 6)])

if __name__ == "__main__":
    d.run(ROUTE)
