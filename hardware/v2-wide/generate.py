"""Orbit Station carrier, version 2: wide, every screen connector along one edge.

About 60 x 60 mm. The dev board runs along the top on through-hole sockets, its USB end flush
with the left edge and its antenna hanging past the right edge over a copper keep-out. The
five JST XH connectors stand side by side along the bottom edge, 9 mm apart, so all five
cables leave together; each has its capacitors and CS pull-up just above it. Version 3's
additions are here too: a USB-C power input (bottom left) and the 6-pin expansion header
(bottom right). The regulator, bulk capacitor, SPI resistors and test points sit under the
dev board.

Run with KiCad's own Python, KiCad closed (see ../kicadgen.py and ../DESIGN.md):

    & "C:\\Program Files\\KiCad\\10.0\\bin\\python.exe" hardware\\v2-wide\\generate.py
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import kicadgen  # noqa: E402
from kicadgen import *  # noqa: E402,F403

d = Design(HERE, "orbit-station-v2", "Orbit Station carrier, version 2 (wide, connectors on one edge)")

EXP = {"IO4": "I2C_SDA", "IO5": "I2C_SCL", "IO6": "EXP_IO6", "IO7": "EXP_IO7"}

# x along the dev board from its USB end (the left edge); y down, 0 on the dev board's middle.
ROW_Y = DEV_ROW_SPACING / 2  # J1 row (signals) at +ROW_Y, nearest the connectors
PIN22_X = DEV_END_TO_PIN  # pin 22 is at the USB end
PIN1_X = PIN22_X + (DEV_PINS - 1) * DEV_PITCH
LEFT, RIGHT = 0.0, PIN1_X + 1.7  # the antenna end hangs 3 mm past the right edge
TOP = -15.6
SOCK_EDGE = ROW_Y + 1.81
PARTS_Y = 18.8  # each screen's capacitors and pull-up, standing upright
CONN_TOP = 23.0  # top of the connectors' courtyards
PIN1_Y = CONN_TOP + 3.0  # XH turned 270: pin 1 (VCC) at the top, nearest its capacitors
BOTTOM = PIN1_Y + 18.0 + 0.3
PITCH = 9.0
X0 = [12.6 + PITCH * k for k in range(5)]  # each connector's pin column
HDR_X = RIGHT - 2.3
SER_Y = 8.6  # each screen's two SPI resistors, under the dev board just above its connector
d.outline = (LEFT, TOP, RIGHT, BOTTOM)
d.keepouts = [(PIN1_X - 4.2, -ROW_Y + 1.5, RIGHT, ROW_Y - 1.5)]  # under the antenna
d.widths["VBUS_IN"] = 0.5
d.solid_zone = {"J8"}
d.solid_pads = {("J9", "2")}  # the header's GND pin, hemmed in by tracks

SOCK = "Connector_PinSocket_2.54mm:PinSocket_1x22_P2.54mm_Vertical"
d.part("J6", "DevJ1", "Socket 1x22 2.54mm", SOCK, "", PIN1_X, ROW_Y, 270,
       dev_nets(DEV_J1, EXP), "Dev board header J1 (all the screen signals, 5V, expansion)")
d.part("J7", "DevJ3", "Socket 1x22 2.54mm", SOCK, "", PIN1_X, -ROW_Y, 270,
       dev_nets(DEV_J3), "Dev board header J3 (GND, sense pins)")

for i, x0 in enumerate(X0):
    n = i + 1
    d.part(f"J{n}", "Screen", f"Screen {n}", "Connector_JST:JST_XH_B7B-XH-A_1x07_P2.50mm_Vertical",
           "C144398", x0, PIN1_Y, 270, screen_pins(n), "JST XH 7-pin vertical, through-hole (B7B-XH-A)")
    d.part(f"C{3 + n}", "C", "100nF", C0603, "C14663", x0 - 2.6, PARTS_Y, 90, {"1": "+3V3_SCR", "2": "GND"})
    d.part(f"C{8 + n}", "C", "10uF", C0603, "C19702", x0 - 0.4, PARTS_Y, 90, {"1": "+3V3_SCR", "2": "GND"})
    d.part(f"R{10 + n}", "R", "10k", R0603, "C25804", x0 + 1.8, PARTS_Y, 90, {"1": f"CS{n}", "2": "+3V3_SCR"}, "CS pull-up")
    d.part(f"R{n}", "R", "22", R0603, "C23345", x0 - 1.6, SER_Y, 0, {"1": "SCLK", "2": f"SCL{n}"}, "SCLK series resistor")
    d.part(f"R{5 + n}", "R", "22", R0603, "C23345", x0 + 1.6, SER_Y, 0, {"1": "MOSI", "2": f"SDA{n}"}, "MOSI series resistor")
    d.silk.append((f"SCREEN {n}", x0 - 0.4, CONN_TOP - 1.3, 0.8, 0))

# Under the dev board, at its USB end: the power input's diode, the bulk capacitor, the regulator.
# (D2 stands upright, its cathode toward the 5V pin on the J6 row.)
d.part("D2", "D", "SS34", "Diode_SMD:D_SMA", "C8678", 6.0, 4.5, 90, {"1": "+5V", "2": "VBUS_IN"},
       "Schottky: USB-C power in, can't feed back into it")
d.part("C1", "CP", "470uF 6.3V", "Capacitor_SMD:CP_Elec_6.3x7.7", "C72520", 12.5, -4.5, 0,
       {"1": "+5V", "2": "GND"}, "Bulk on 5V, 6.3 x 7.7 mm (fits under the dev board)")
d.part("U2", "AMS1117", "AMS1117-3.3", SOT223, "C6186", 20.5, 1.0, 0,
       {"1": "GND", "2": "+3V3_SCR", "3": "+5V"}, "Screen supply")
d.part("C2", "C", "10uF", C0805, "C15850", 19.0, -4.8, 0, {"1": "+5V", "2": "GND"}, "Regulator input")
d.part("C3", "C", "22uF", C0805, "C45783", 23.0, -4.8, 0, {"1": "+3V3_SCR", "2": "GND"}, "Regulator output")
d.part("R16", "R", "10k", R0603, "C25804", 26.5, 5.0, 90, {"1": "RST", "2": "+3V3_SCR"}, "RST pull-up")

# Bottom left: USB-C power in, opening on the left edge, with its CC resistors and the power LED above it.
USB_Y = 31.0
d.part("J8", "USBC", "USB-C power", "Connector_USB:USB_C_Receptacle_GCT_USB4125-xx-x_6P_TopMnt_Horizontal",
       "", LEFT + 3.4, USB_Y, 270,
       {"A9": "VBUS_IN", "B9": "VBUS_IN", "A5": "CC1", "B5": "CC2", "A12": "GND", "B12": "GND", "SH": "GND"},
       "USB-C receptacle, power only (GCT USB4125 or equivalent 6-pin)")
d.part("R18", "R", "5.1k", R0603, "C23186", 1.5, PARTS_Y, 90, {"1": "CC1", "2": "GND"}, "USB-C CC1")
d.part("R19", "R", "5.1k", R0603, "C23186", 3.4, PARTS_Y, 90, {"1": "CC2", "2": "GND"}, "USB-C CC2")
d.part("D1", "LED", "LED", LED0603, "C2286", 5.3, PARTS_Y, 90, {"1": "GND", "2": "LED_A"}, "Screen power LED")
d.part("R17", "R", "1k", R0603, "C21190", 7.2, PARTS_Y, 90, {"1": "+3V3_SCR", "2": "LED_A"})
d.silk += [("5V IN", LEFT + 3.4, CONN_TOP + 1.0, 0.8, 0), ("3V3 ON", 4.3, PARTS_Y - 2.4, 0.8, 0)]

# Bottom right: the expansion header, its I2C pull-ups above it.
d.part("J9", "Conn6", "Expansion", "Connector_PinHeader_2.54mm:PinHeader_1x06_P2.54mm_Vertical", "C37208",
       HDR_X, PIN1_Y + 1.0, 0,
       {"1": "+3V3_SCR", "2": "GND", "3": "I2C_SDA", "4": "I2C_SCL", "5": "EXP_IO6", "6": "EXP_IO7"},
       "Expansion: 3V3, GND, I2C, two GPIOs (IO4-IO7). Not used by the firmware")
d.part("R20", "R", "4.7k", R0603, "C23162", HDR_X - 3.4, PARTS_Y, 90, {"1": "I2C_SDA", "2": "+3V3_SCR"}, "I2C pull-up")
d.part("R21", "R", "4.7k", R0603, "C23162", HDR_X - 1.2, PARTS_Y, 90, {"1": "I2C_SCL", "2": "+3V3_SCR"}, "I2C pull-up")
for k, label in enumerate(["3V3", "GND", "SDA", "SCL", "IO6", "IO7"]):
    d.silk.append((label, HDR_X - 4.0, PIN1_Y + 1.0 + 2.54 * k, 0.8, 0))

# Under the dev board, by the J7 row's sense pins: the test points (reach them with the dev board
# unplugged, or probe its own pins).
TP_COLS = [35.6, 38.6, 41.6, 44.6]
TP_ROWS = [-8.2, -4.8, -1.4]
for i, (net, label) in enumerate(TPS):
    d.part(f"TP{i + 1}", "TP", label, TP_PAD, "", TP_COLS[i % 4], TP_ROWS[i // 4], 0, {"1": net}, "Test point")
    d.silk.append((label, TP_COLS[i % 4], TP_ROWS[i // 4] + 1.6, 0.8, 0))
d.part("H1", "Hole", "M3", HOLE, "", 4.0, -6.0, 0, {}, "Under the dev board")
d.part("H2", "Hole", "M3", HOLE, "", 50.0, -5.5, 0, {}, "Under the dev board")
d.part("H3", "Hole", "M3", HOLE, "", 3.8, BOTTOM - 3.8, 0, {})

d.silk += [("ORBIT STATION v2", 25.0, -8.9, 1.2, 0), ("AGPL-3.0", 27.0, -7.3, 0.8, 0),
           ("Screen pin 1 = VCC", 36.0, 5.4, 0.8, 0), ("3V3 N/C", 56.0, SOCK_EDGE + 1.2, 0.8, 0)]
d.fab.append((0.0, -DEV_WIDTH / 2, DEV_LENGTH, DEV_WIDTH / 2))
d.fab_text.append(("Dev board (ESP32-S3 N16R8)", DEV_LENGTH / 2, 0, 1.0))

kicadgen.SCH_POS.update({"J8": (50.8, 162.56), "D2": (71.12, 162.56), "R18": (86.36, 162.56),
                         "R19": (99.06, 162.56), "J9": (129.54, 162.56), "R20": (149.86, 162.56),
                         "R21": (162.56, 162.56)})
d.notes += [(25.4, 147.32, "Power in: USB-C, 5 V only, through D2 so it can't feed back into the charger.", 1.8),
            (25.4, 152.4, "If the dev board ties its 5V pin straight to its own USB, don't plug both in at once.", 1.8),
            (114.3, 147.32, "Expansion: I2C on IO4/IO5 (4.7k pull-ups), spare IO6/IO7. Firmware doesn't use it.", 1.8)]

ROUTE = (["+5V", "VBUS_IN", "SCLK", "MOSI"] + [f"SCL{n}" for n in range(1, 6)] + [f"SDA{n}" for n in range(1, 6)]
         + [f"CS{n}" for n in range(1, 6)] + ["DC", "RST", "CC1", "CC2", "I2C_SDA", "I2C_SCL", "EXP_IO6",
                                              "EXP_IO7", "LED_A"] + [f"SENSE{n}" for n in range(1, 6)])

if __name__ == "__main__":
    d.run(ROUTE)
