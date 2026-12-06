"""Orbit Station carrier, version 4: long, every screen connector along one edge.

About 118 x 43 mm, shaped like the info-orbs board. The dev board sits at the left end on
through-hole sockets, its USB end flush with the left edge. The five JST XH connectors lie
along the bottom edge, pins in a row along it, so all five cables leave the same edge; each
has its capacitors, SPI resistors and CS pull-up just above it. Past the dev board's antenna
end, over the keep-out and beyond, is room for the board's name, a QR code to the repo, the
expansion header, the test points and the USB-C power input (right end).

Run with KiCad's own Python, KiCad closed (see ../kicadgen.py and ../DESIGN.md):

    & "C:\\Program Files\\KiCad\\10.0\\bin\\python.exe" hardware\\v4-long\\generate.py
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import kicadgen  # noqa: E402
from kicadgen import *  # noqa: E402,F403

d = Design(HERE, "orbit-station-v4", "Orbit Station carrier, version 4 (long, connectors on one edge)")

REPO = "https://github.com/billydavis/orbit-station"
EXP = {"IO4": "I2C_SDA", "IO5": "I2C_SCL", "IO6": "EXP_IO6", "IO7": "EXP_IO7"}

# x along the board from the dev board's USB end (the left edge); y down, 0 on the dev board's middle.
ROW_Y = DEV_ROW_SPACING / 2  # J1 row (signals) at +ROW_Y, nearest the connectors
PIN22_X = DEV_END_TO_PIN
PIN1_X = PIN22_X + (DEV_PINS - 1) * DEV_PITCH
TOP = -15.6
PARTS_Y = 17.0  # each screen's parts, in a row above its connector
CONN_Y = 23.4  # the connectors' pin row
BOTTOM = CONN_Y + 3.94 + 0.3
PITCH = 24.0
X0 = [3.6 + PITCH * k for k in range(5)]  # pin 1 of each connector
RIGHT = X0[-1] + 18.0 + 0.6
d.outline = (0.0, TOP, RIGHT, BOTTOM)
ANTENNA = (PIN1_X - 2.0, -9.5, DEV_LENGTH + 10.0, 9.5)  # no copper under it or just past it
d.keepouts = [ANTENNA]
d.widths["VBUS_IN"] = 0.5
d.solid_zone = {"J8"}

SOCK = "Connector_PinSocket_2.54mm:PinSocket_1x22_P2.54mm_Vertical"
d.part("J6", "DevJ1", "Socket 1x22 2.54mm", SOCK, "C7016042", PIN1_X, ROW_Y, 270,
       dev_nets(DEV_J1, EXP), "Dev board header J1 (all the screen signals, 5V, expansion)")
d.part("J7", "DevJ3", "Socket 1x22 2.54mm", SOCK, "C7016042", PIN1_X, -ROW_Y, 270,
       dev_nets(DEV_J3), "Dev board header J3 (GND, sense pins)")

for i, x0 in enumerate(X0):
    n = i + 1
    # One value for all five connectors, so the BOM has one line; the screen number is on the silkscreen.
    d.part(f"J{n}", "Screen", "JST XH 7P", "Connector_JST:JST_XH_B7B-XH-A_1x07_P2.50mm_Vertical",
           "C144398", x0, CONN_Y, 0, screen_pins(n), "JST XH 7-pin vertical, through-hole (B7B-XH-A)")
    d.part(f"C{8 + n}", "C", "10uF", C0603, "C19702", x0 - 1.6, PARTS_Y, 180, {"1": "+3V3_SCR", "2": "GND"})
    d.part(f"C{3 + n}", "C", "100nF", C0603, "C14663", x0 + 1.6, PARTS_Y, 0, {"1": "+3V3_SCR", "2": "GND"})
    d.part(f"R{n}", "R", "22", R0603, "C23345", x0 + 4.8, PARTS_Y, 0, {"1": "SCLK", "2": f"SCL{n}"}, "SCLK series resistor")
    d.part(f"R{5 + n}", "R", "22", R0603, "C23345", x0 + 8.0, PARTS_Y, 0, {"1": "MOSI", "2": f"SDA{n}"}, "MOSI series resistor")
    d.part(f"R{10 + n}", "R", "10k", R0603, "C25804", x0 + 12.5, PARTS_Y, 0, {"1": f"CS{n}", "2": "+3V3_SCR"}, "CS pull-up")
    d.silk.append((f"SCREEN {n}", x0 + 7.5, CONN_Y - 4.0, 0.8, 0))

# Under the dev board, near its 5V pin: the screen supply.
d.part("C1", "CP", "470uF 10V", "Capacitor_SMD:CP_Elec_6.3x7.7", "C19077962", 12.5, -4.5, 0,
       {"1": "+5V", "2": "GND"}, "Bulk on 5V, 6.3 x 7.7 mm (fits under the dev board)")
d.part("U2", "AMS1117", "AMS1117-3.3", SOT223, "C6186", 20.5, 3.0, 0,
       {"1": "GND", "2": "+3V3_SCR", "3": "+5V"}, "Screen supply")
d.part("C2", "C", "10uF", C0805, "C15850", 19.0, -4.8, 0, {"1": "+5V", "2": "GND"}, "Regulator input")
d.part("C3", "C", "22uF", C0805, "C45783", 23.0, -4.8, 0, {"1": "+3V3_SCR", "2": "GND"}, "Regulator output")
d.part("R16", "R", "10k", R0603, "C25804", 27.0, 3.0, 90, {"1": "RST", "2": "+3V3_SCR"}, "RST pull-up")
d.part("H1", "Hole", "M3", HOLE, "", 4.0, 0.0, 0, {}, "Under the dev board")

# Right end: USB-C power in, opening on the right edge, its CC resistors and diode behind it.
USB_Y = -3.0
d.part("J8", "USBC", "USB-C power", "Connector_USB:USB_C_Receptacle_GCT_USB4125-xx-x_6P_TopMnt_Horizontal",
       "C3151650", RIGHT - 3.4, USB_Y, 90,
       {"A9": "VBUS_IN", "B9": "VBUS_IN", "A5": "CC1", "B5": "CC2", "A12": "GND", "B12": "GND", "SH": "GND"},
       "USB-C receptacle, power only: GCT USB4125-GF-A, the part this footprint is drawn for")
d.part("R18", "R", "5.1k", R0603, "C23186", RIGHT - 9.3, USB_Y - 3.3, 90, {"1": "CC1", "2": "GND"}, "USB-C CC1")
d.part("R19", "R", "5.1k", R0603, "C23186", RIGHT - 9.3, USB_Y + 3.3, 90, {"1": "CC2", "2": "GND"}, "USB-C CC2")
d.part("D2", "D", "SS34", "Diode_SMD:D_SMA", "C8678", RIGHT - 12.2, USB_Y + 2.0, 90, {"1": "+5V", "2": "VBUS_IN"},
       "Schottky: USB-C power in, can't feed back into it")
d.silk.append(("5V IN", RIGHT - 3.6, USB_Y + 6.3, 0.8, 0))
d.part("H2", "Hole", "M3", HOLE, "", RIGHT - 3.7, TOP + 3.5, 0, {})
d.part("H3", "Hole", "M3", HOLE, "", RIGHT - 3.7, 10.0, 0, {})

# Past the antenna: the name, the QR code, the expansion header, the test points.
QR_X = ANTENNA[2] + 7.0
d.qr.append((REPO, QR_X, -6.5, 12.0))
d.silk.append(("Scan for the code", QR_X, 1.9, 0.8, 0))
NAME_X = 100.0
d.silk += [("ORBIT STATION", NAME_X, -12.3, 1.6, 0), ("github.com/billydavis/orbit-station", NAME_X, -9.8, 0.8, 0),
           ("Carrier v4  |  AGPL-3.0", NAME_X, -8.2, 0.8, 0), ("Screen pin 1 = VCC", NAME_X, -6.6, 0.8, 0)]

HDR_X = 92.0  # pin 1, header lying along the board
d.part("J9", "Conn6", "Expansion", "Connector_PinHeader_2.54mm:PinHeader_1x06_P2.54mm_Vertical", "C37208",
       HDR_X, 4.6, 90,
       {"1": "+3V3_SCR", "2": "GND", "3": "I2C_SDA", "4": "I2C_SCL", "5": "EXP_IO6", "6": "EXP_IO7"},
       "Expansion: 3V3, GND, I2C, two GPIOs (IO4-IO7). Not used by the firmware")
for k, label in enumerate(["3V3", "GND", "SDA", "SCL", "IO6", "IO7"]):
    d.silk.append((label, HDR_X + 2.54 * k, 8.1, 0.8, 90))  # sideways, one under each pin
d.silk.append(("EXPANSION", HDR_X + 6.35, 2.0, 0.8, 0))
d.part("R20", "R", "4.7k", R0603, "C23162", HDR_X - 3.2, 3.4, 90, {"1": "I2C_SDA", "2": "+3V3_SCR"}, "I2C pull-up")
d.part("R21", "R", "4.7k", R0603, "C23162", HDR_X - 3.2, 7.0, 90, {"1": "I2C_SCL", "2": "+3V3_SCR"}, "I2C pull-up")

TP_X0 = ANTENNA[2] + 2.5
for i, (net, label) in enumerate(TPS):
    x = TP_X0 + 3.0 * i
    d.part(f"TP{i + 1}", "TP", label, TP_PAD, "", x, 10.6, 0, {"1": net}, "Test point")
    d.silk.append((label, x, 12.4, 0.8, 0))
LED_X = 84.2
d.part("D1", "LED", "LED", LED0603, "C2286", LED_X, 5.6, 90, {"1": "GND", "2": "LED_A"}, "Screen power LED")
d.part("R17", "R", "1k", R0603, "C21190", LED_X + 2.0, 5.6, 90, {"1": "+3V3_SCR", "2": "LED_A"})
d.silk.append(("3V3 ON", LED_X - 3.6, 5.6, 0.8, 0))

d.silk += [("3V3: no connection", PIN1_X - 4.0, ROW_Y + 2.9, 0.8, 0), ("ANTENNA", DEV_LENGTH + 3.0, 0, 1.0, 90)]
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
