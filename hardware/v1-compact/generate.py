"""Orbit Station carrier, version 1: compact, everything surface-mount on top.

About 60 x 59 mm. The dev board lies across the middle (USB at the right edge, antenna past the
left edge); screens 1-3 plug in below it and 4-5 above it, on JST PH surface-mount
connectors. The regulator, bulk capacitor and SPI resistors sit under the dev board.

Run with KiCad's own Python, KiCad closed (see ../kicadgen.py and ../DESIGN.md):

    & "C:\\Program Files\\KiCad\\10.0\\bin\\python.exe" hardware\\v1-compact\\generate.py
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from kicadgen import *  # noqa: E402,F403

d = Design(HERE, "orbit-station-v1", "Orbit Station carrier, version 1 (compact)")

GAP = 4.6  # between the dev board's sockets and the connector rows (holds each screen's caps)
SOCKET_HALF = 3.15  # socket courtyard half-width
CONN_UP, CONN_DOWN = 4.79, 3.79  # connector courtyard above / below its centre
pin_x = [-(DEV_PINS - 1) / 2 * DEV_PITCH + i * DEV_PITCH for i in range(DEV_PINS)]
ROW_Y = DEV_ROW_SPACING / 2  # J1 row at +ROW_Y, J3 row at -ROW_Y
SOCK_EDGE = ROW_Y + SOCKET_HALF
LEFT = pin_x[0] - 1.7
RIGHT = DEV_LENGTH / 2
CONN_X = [LEFT + 0.3 + 9.52, None, RIGHT - 9.7]
CONN_X[1] = (CONN_X[0] + CONN_X[2]) / 2
YB = SOCK_EDGE + GAP + CONN_UP  # bottom row (screens 1-3)
YT = -(SOCK_EDGE + GAP + CONN_DOWN)  # top row (screens 4-5)
BOTTOM = YB + CONN_DOWN + 0.3
TOP = YT - CONN_UP - 0.3
GAP_Y = SOCK_EDGE + GAP / 2
SCREENS = [(CONN_X[0], YB), (CONN_X[1], YB), (CONN_X[2], YB), (CONN_X[1], YT), (CONN_X[2], YT)]
d.outline = (LEFT, TOP, RIGHT, BOTTOM)
d.keepouts = [(LEFT, -ROW_Y + 1.5, pin_x[0] + 4.2, ROW_Y - 1.5)]  # under the antenna

SOCK = "Connector_PinSocket_2.54mm:PinSocket_1x22_P2.54mm_Vertical_SMD_Pin1"
d.part("J6", "DevJ1", "Socket 1x22 SMD 2.54mm", SOCK + "Left", "", 0, ROW_Y, 90,
       dev_nets(DEV_J1), "Dev board header J1 (all the screen signals, 5V)")
d.part("J7", "DevJ3", "Socket 1x22 SMD 2.54mm", SOCK + "Right", "", 0, -ROW_Y, 90,
       dev_nets(DEV_J3), "Dev board header J3 (GND, sense pins)")
for i, (cx, cy) in enumerate(SCREENS):
    n = i + 1
    gy = GAP_Y if cy > 0 else -GAP_Y
    d.part(f"J{n}", "Screen", f"Screen {n}", "Connector_JST:JST_PH_B7B-PH-SM4-TB_1x07-1MP_P2.00mm_Vertical",
           "C495700", cx, cy, 0, screen_pins(n), "JST PH 7-pin vertical SMD (B7B-PH-SM4-TB)")
    d.part(f"C{3 + n}", "C", "100nF", C0603, "C14663", cx - 4.9, gy, 0, {"1": "+3V3_SCR", "2": "GND"})
    d.part(f"C{8 + n}", "C", "10uF", C0603, "C19702", cx - 8.0, gy, 180, {"1": "+3V3_SCR", "2": "GND"})
    d.part(f"R{10 + n}", "R", "10k", R0603, "C25804", cx + 7.5, gy, 0, {"1": f"CS{n}", "2": "+3V3_SCR"}, "CS pull-up")
    d.part(f"R{n}", "R", "22", R0603, "C23345", 8.5, -4 + 2 * i, 0, {"1": "SCLK", "2": f"SCL{n}"}, "SCLK series resistor")
    d.part(f"R{5 + n}", "R", "22", R0603, "C23345", 2.5, -4 + 2 * i, 0, {"1": "MOSI", "2": f"SDA{n}"}, "MOSI series resistor")
    d.silk.append((f"SCREEN {n}", cx + 1.3, cy - CONN_UP - 0.75 if cy > 0 else cy + CONN_DOWN + 0.75, 0.8, 0))

d.part("R16", "R", "10k", R0603, "C25804", 13.0, 6.0, 90, {"1": "RST", "2": "+3V3_SCR"}, "RST pull-up")
d.part("U2", "AMS1117", "AMS1117-3.3", SOT223, "C6186", 24.0, 4.6, 0,
       {"1": "GND", "2": "+3V3_SCR", "3": "+5V"}, "Screen supply")
d.part("C1", "CP", "470uF 6.3V", "Capacitor_SMD:CP_Elec_6.3x7.7", "C72520", 24.6, -4.6, 0,
       {"1": "+5V", "2": "GND"}, "Bulk on 5V, 6.3 x 7.7 mm (fits under the dev board)")
d.part("C2", "C", "10uF", C0805, "C15850", 16.8, 7.4, 0, {"1": "+5V", "2": "GND"}, "Regulator input")
d.part("C3", "C", "22uF", C0805, "C45783", 16.8, 4.2, 0, {"1": "+3V3_SCR", "2": "GND"}, "Regulator output")
d.part("D1", "LED", "LED", LED0603, "C2286", -25.0, -GAP_Y + 0.6, 0, {"1": "GND", "2": "LED_A"}, "Screen power LED")
d.part("R17", "R", "1k", R0603, "C21190", -22.0, -GAP_Y + 0.6, 180, {"1": "+3V3_SCR", "2": "LED_A"})

TP_COLS = [-19.0, -16.0, -13.0, -10.2]
TP_ROWS = [TOP + 2.6, TOP + 6.1, TOP + 9.6]
for i, (net, label) in enumerate(TPS):
    d.part(f"TP{i + 1}", "TP", label, TP_PAD, "", TP_COLS[i % 4], TP_ROWS[i // 4], 0, {"1": net}, "Test point")
    d.silk.append((label, TP_COLS[i % 4], TP_ROWS[i // 4] + 1.7, 0.8, 0))
d.part("H1", "Hole", "M3", HOLE, "", LEFT + 4.3, TOP + 4.6, 0, {})
d.part("H2", "Hole", "M3", HOLE, "", -17.5, 0.0, 0, {},
       "Under the dev board: screw the carrier down before plugging the board in")

d.silk += [("ORBIT STATION v1", -3.0, -ROW_Y + 4.5, 1.2, 0), ("AGPL-3.0", -3.0, -ROW_Y + 6.3, 0.8, 0),
           ("Screen pin 1 = VCC", -10.0, -ROW_Y + 8.0, 0.8, 0),
           ("3V3: no connection", pin_x[0] + 7.0, ROW_Y - 3.6, 0.8, 0),
           ("<- ANTENNA", LEFT + 1.2, 0, 1.0, 90), ("USB ->", RIGHT - 1.3, 0, 1.0, 90)]
d.fab.append((RIGHT - DEV_LENGTH, -DEV_WIDTH / 2, RIGHT, DEV_WIDTH / 2))
d.fab_text.append(("Dev board (ESP32-S3 N16R8)", 0, 0, 1.0))

if __name__ == "__main__":
    d.run()
