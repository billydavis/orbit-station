"""Shared code for the Orbit Station board generators (hardware/*/generate.py).

Each layout's generate.py describes its parts, where they go and what's printed on the
board; this module writes the schematic, builds the board, routes it and runs ERC and DRC.
It runs under KiCad's own Python, which has the pcbnew module and numpy:

    & "C:\\Program Files\\KiCad\\10.0\\bin\\python.exe" hardware\\v2-wide\\generate.py

Close the project in KiCad first: the schematic and board files are rewritten (the design
rules in the .kicad_pro are kept).
"""

import heapq
import json
import math
import os
import re
import subprocess
import uuid

import numpy as np
import pcbnew

KICAD = r"C:\Program Files\KiCad\10.0"
CLI = os.path.join(KICAD, "bin", "kicad-cli.exe")
FPLIB = os.path.join(KICAD, "share", "kicad", "footprints")

# ---------------------------------------------------------------------------
# The dev board, shared by every layout: Lonely Binary's ESP32-S3 Gold. Pin names and pin 1
# (3V3, antenna end) checked against its pinout page and image (L1-L22 = DEV_J1, R1-R22 =
# DEV_J3); row spacing and size measured with calipers on 2026-12-05; a 1:1 print lined up
# with every pin on 2026-12-06.
DEV_PINS = 22
DEV_PITCH = 2.54
DEV_ROW_SPACING = 22.86  # measured on the Lonely Binary board 2026-12-05 (0.9"); the DevKitC-1 is 25.4
DEV_LENGTH = 62.6  # the board itself
DEV_WIDTH = 25.6
DEV_OVERALL = 70.2  # with the antenna and USB sockets sticking out past both ends
DEV_END_TO_PIN = (DEV_LENGTH - (DEV_PINS - 1) * DEV_PITCH) / 2  # board end to the last pin
# Silkscreen names, pin 1 first. Row "J1" carries every signal; row "J3" is the other one.
DEV_J1 = ["3V3", "3V3", "RST", "IO4", "IO5", "IO6", "IO7", "IO15", "IO16", "IO17", "IO18",
          "IO8", "IO3", "IO46", "IO9", "IO10", "IO11", "IO12", "IO13", "IO14", "5V", "GND"]
DEV_J3 = ["GND", "TX", "RX", "IO1", "IO2", "IO42", "IO41", "IO40", "IO39", "IO38", "IO37",
          "IO36", "IO35", "IO0", "IO45", "IO48", "IO47", "IO21", "IO20", "IO19", "GND", "GND"]
# What the firmware uses (include/pins.h). Screen n's CS is CS[n-1]. The dev board's 3V3
# pins stay unconnected: never tie them to the screen rail.
GPIO_NET = {"IO12": "SCLK", "IO11": "MOSI", "IO13": "DC", "IO14": "RST",
            "IO10": "CS1", "IO9": "CS2", "IO8": "CS3", "IO17": "CS4", "IO16": "CS5",
            "IO42": "SENSE1", "IO41": "SENSE2", "IO40": "SENSE3", "IO39": "SENSE4",
            "IO38": "SENSE5", "5V": "+5V", "GND": "GND"}


def dev_nets(names, extra=None):
    """The socket's pin -> net map. `extra` wires more dev board pins (a layout's own)."""
    m = dict(GPIO_NET, **(extra or {}))
    return {str(i + 1): m.get(n) for i, n in enumerate(names)}


def screen_pins(n):
    """Screen connector pin order: the screen's own header, so harnesses are straight-through."""
    return {"1": "+3V3_SCR", "2": "GND", "3": f"SCL{n}", "4": f"SDA{n}", "5": "DC", "6": f"CS{n}",
            "7": "RST"}


TPS = [("+5V", "5V"), ("+3V3_SCR", "3V3"), ("GND", "GND"), ("SCLK", "SCK"), ("MOSI", "MOSI"),
       ("DC", "DC"), ("RST", "RST"), ("SENSE1", "S1"), ("SENSE2", "S2"), ("SENSE3", "S3"),
       ("SENSE4", "S4"), ("SENSE5", "S5")]

R0603 = "Resistor_SMD:R_0603_1608Metric"
C0603 = "Capacitor_SMD:C_0603_1608Metric"
C0805 = "Capacitor_SMD:C_0805_2012Metric"
LED0603 = "LED_SMD:LED_0603_1608Metric"
SOT223 = "Package_TO_SOT_SMD:SOT-223-3_TabPin2"
HOLE = "MountingHole:MountingHole_3.2mm_M3"
TP_PAD = "TestPoint:TestPoint_Pad_D1.5mm"

# ---------------------------------------------------------------------------
# Schematic symbols (all pins passive, so ERC has no power-driver opinions).


def _two(name, ref, body):
    pins = [("1", "~", 0, 3.81, 270, 1.27), ("2", "~", 0, -3.81, 90, 1.27)]
    return dict(name=name, ref=ref, pins=pins, body=body, hide_names=True)


SYMS = {
    "R": _two("R", "R", [("rect", -1.016, -2.54, 1.016, 2.54)]),
    "C": _two("C", "C", [("line", -2.032, 0.762, 2.032, 0.762), ("line", -2.032, -0.762, 2.032, -0.762)]),
    "CP": _two("CP", "C", [("line", -2.032, 0.762, 2.032, 0.762), ("line", -2.032, -0.762, 2.032, -0.762),
                           ("line", -1.27, 1.778, -0.254, 1.778), ("line", -0.762, 2.286, -0.762, 1.27)]),
    "LED": dict(name="LED", ref="D", hide_names=True,
                pins=[("1", "K", 0, -3.81, 90, 2.54), ("2", "A", 0, 3.81, 270, 2.54)],
                body=[("line", -1.27, -1.27, 1.27, -1.27), ("line", -1.27, 1.27, 1.27, 1.27),
                      ("line", -1.27, 1.27, 0, -1.27), ("line", 1.27, 1.27, 0, -1.27)]),
    "TP": dict(name="TP", ref="TP", hide_names=True, pins=[("1", "1", 0, -2.54, 90, 1.27)],
               body=[("rect", -0.762, -1.27, 0.762, 0.254)]),
    "Hole": dict(name="Hole", ref="H", hide_names=True, pins=[], body=[("rect", -1.27, -1.27, 1.27, 1.27)]),
    "AMS1117": dict(name="AMS1117", ref="U", hide_names=False,
                    pins=[("3", "VI", -7.62, 0, 0, 2.54), ("2", "VO", 7.62, 0, 180, 2.54),
                          ("1", "GND", 0, -7.62, 90, 2.54)],
                    body=[("rect", -5.08, -5.08, 5.08, 2.54)]),
    "Screen": dict(name="Screen", ref="J", hide_names=False,
                   pins=[(str(k + 1), nm, -7.62, 7.62 - 2.54 * k, 0, 2.54)
                         for k, nm in enumerate(["VCC", "GND", "SCL", "SDA", "DC", "CS", "RST"])],
                   body=[("rect", -5.08, -10.16, 5.08, 10.16)]),
}
SYMS["D"] = dict(name="D", ref="D", hide_names=True,
                pins=[("1", "K", 0, -3.81, 90, 2.54), ("2", "A", 0, 3.81, 270, 2.54)],
                body=[("line", -1.27, -1.27, 1.27, -1.27), ("line", -1.27, 1.27, 1.27, 1.27),
                      ("line", -1.27, 1.27, 0, -1.27), ("line", 1.27, 1.27, 0, -1.27)])
SYMS["USBC"] = dict(name="USBC", ref="J", hide_names=False,
                    pins=[(num, nm, -7.62, 7.62 - 2.54 * k, 0, 2.54) for k, (num, nm) in enumerate(
                        [("A9", "VBUS"), ("B9", "VBUS"), ("A5", "CC1"), ("B5", "CC2"), ("A12", "GND"),
                         ("B12", "GND"), ("SH", "SHIELD")])],
                    body=[("rect", -5.08, -10.16, 5.08, 10.16)])
SYMS["Conn6"] = dict(name="Conn6", ref="J", hide_names=False,
                     pins=[(str(k + 1), str(k + 1), -7.62, 6.35 - 2.54 * k, 0, 2.54) for k in range(6)],
                     body=[("rect", -5.08, -8.89, 5.08, 8.89)])
for _key, _names, _side in (("DevJ1", DEV_J1, -1), ("DevJ3", DEV_J3, 1)):
    SYMS[_key] = dict(name=_key, ref="J", hide_names=False,
                      pins=[(str(k + 1), nm, _side * 10.16, 26.67 - 2.54 * k, 0 if _side < 0 else 180, 2.54)
                            for k, nm in enumerate(_names)],
                      body=[("rect", -7.62, -29.21, 7.62, 29.21)])

# Where the common circuit goes on the sheet (A3). Layouts share one schematic arrangement.
SCH_POS = {"J6": (60.96, 101.6), "J7": (139.7, 101.6), "C1": (190.5, 45.72), "C2": (210.82, 45.72),
           "U2": (236.22, 45.72), "C3": (266.7, 45.72), "R17": (289.56, 45.72), "D1": (304.8, 45.72),
           "R16": (325.12, 45.72)}
for _i in range(5):
    SCH_POS[f"J{_i + 1}"] = (355.6, 88.9 + 38.1 * _i)
    SCH_POS[f"R{_i + 1}"] = (190.5 + 17.78 * _i, 96.52)
    SCH_POS[f"R{6 + _i}"] = (190.5 + 17.78 * _i, 139.7)
    SCH_POS[f"R{11 + _i}"] = (190.5 + 17.78 * _i, 182.88)
    SCH_POS[f"C{4 + _i}"] = (190.5 + 17.78 * _i, 226.06)
    SCH_POS[f"C{9 + _i}"] = (190.5 + 17.78 * _i, 264.16)
for _i in range(12):
    SCH_POS[f"TP{_i + 1}"] = (30.48 + 17.78 * (_i % 6), 210.82 + 33.02 * (_i // 6))
for _i in range(6):
    SCH_POS[f"H{_i + 1}"] = (360.68 + 12.7 * (_i % 3), 30.48 + 12.7 * (_i // 3))

SCH_NOTES = [
    (25.4, 33.02, "Dev board: ASSUMED ESP32-S3-DevKitC-1 pinout and size. Check against the Lonely Binary board.", 1.8),
    (25.4, 38.1, "Its 3V3 pins stay unconnected: never tie the dev board's 3V3 to the screen rail.", 1.8),
    (182.88, 30.48, "Screen supply: AMS1117-3.3 from the dev board's 5V. +3V3_SCR feeds the screens only.", 1.8),
    (182.88, 81.28, "SPI series resistors, one per screen. 22 ohm to start; 0 to 47 to tune.", 1.8),
    (182.88, 167.64, "Pull-ups: each CS and the shared RST, so the screens ignore the bus while the ESP32 boots.", 1.8),
    (182.88, 210.82, "At each screen connector: 100 nF + 10 uF across VCC and GND.", 1.8),
    (25.4, 200.66, "Test points (and the plug-detect sense pins, not used yet).", 1.8),
    (330.2, 66.04, "Screen connectors J1-J5 = screens 1-5 (API 0-4).", 1.8),
    (330.2, 71.12, "Pin order matches the screen's own header.", 1.8),
]


def _u():
    return str(uuid.uuid4())


def _fmt(v):
    return f"{v:.4f}".rstrip("0").rstrip(".")


def _eff(hide=False, justify=None, size=1.27):
    j = f" (justify {justify})" if justify else ""
    return f"(effects (font (size {size} {size})){j}{' hide' if hide else ''})"


def _lib_symbol(s, prefix):
    nm = s["name"]
    out = [f'(symbol "{prefix}{nm}"']
    out.append("(pin_numbers hide) (pin_names (offset 0) hide)" if s["hide_names"] else "(pin_names (offset 0.508))")
    out.append("(exclude_from_sim no) (in_bom yes) (on_board yes)")
    out.append(f'(property "Reference" "{s["ref"]}" (at 0 0 0) {_eff()})')
    out.append(f'(property "Value" "{nm}" (at 0 0 0) {_eff()})')
    for p in ("Footprint", "Datasheet", "Description"):
        out.append(f'(property "{p}" "" (at 0 0 0) {_eff(True)})')
    g = [f'(symbol "{nm}_0_1"']
    for b in s["body"]:
        if b[0] == "rect":
            g.append(f"(rectangle (start {_fmt(b[1])} {_fmt(b[2])}) (end {_fmt(b[3])} {_fmt(b[4])}) "
                     "(stroke (width 0.254) (type default)) (fill (type background)))")
        else:
            g.append(f"(polyline (pts (xy {_fmt(b[1])} {_fmt(b[2])}) (xy {_fmt(b[3])} {_fmt(b[4])})) "
                     "(stroke (width 0.254) (type default)) (fill (type none)))")
    g.append(")")
    out.append(" ".join(g))
    pins = [f'(symbol "{nm}_1_1"']
    for num, pname, x, y, a, ln in s["pins"]:
        pins.append(f'(pin passive line (at {_fmt(x)} {_fmt(y)} {a}) (length {ln}) '
                    f'(name "{pname}" {_eff()}) (number "{num}" {_eff()}))')
    pins.append(")")
    out.append(" ".join(pins))
    out.append(")")
    return " ".join(out)


def _sexpr(s):
    """A small S-expression reader: lists, quoted strings and bare atoms."""
    tokens = re.findall(r'\(|\)|"(?:[^"\\]|\\.)*"|[^\s()"]+', s)
    stack = [[]]
    for t in tokens:
        if t == "(":
            stack.append([])
        elif t == ")":
            done = stack.pop()
            stack[-1].append(done)
        else:
            stack[-1].append(t[1:-1].replace('\\"', '"').replace("\\\\", "\\") if t.startswith('"') else t)
    return stack[0][0]


# ---------------------------------------------------------------------------
# Routing.
MM = pcbnew.FromMM
TW = 0.25  # signal track
VIA_D, VIA_HOLE = 0.6, 0.3
CLR = 0.15  # routing clearance (the rules allow 0.127)
EDGE = 0.5
GRID = 0.2
SLACK = 0.06  # covers diagonal steps between grid points
DIRS = [(1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1)]


class Grid:
    """Per-layer maps of which net owns the space around each copper item (-1 free, -2 nobody)."""

    def __init__(self, box):
        self.x0, self.y0 = box[0], box[1]
        self.nx = int((box[2] - box[0]) / GRID) + 1
        self.ny = int((box[3] - box[1]) / GRID) + 1
        self.T = [np.full((self.nx, self.ny), -1, np.int32) for _ in range(2)]  # track centres
        self.V = np.full((self.nx, self.ny), -1, np.int32)  # via centres
        self.padmask = np.zeros((self.nx, self.ny), bool)
        xs = self.x0 + np.arange(self.nx) * GRID
        ys = self.y0 + np.arange(self.ny) * GRID
        self.X, self.Y = np.meshgrid(xs, ys, indexing="ij")

    def xy(self, i, j):
        return self.x0 + i * GRID, self.y0 + j * GRID

    def ij(self, x, y):
        return int(round((x - self.x0) / GRID)), int(round((y - self.y0) / GRID))

    def window(self, x1, y1, x2, y2):
        i1, j1 = self.ij(x1, y1)
        i2, j2 = self.ij(x2, y2)
        return slice(max(i1 - 1, 0), min(i2 + 2, self.nx)), slice(max(j1 - 1, 0), min(j2 + 2, self.ny))

    def claim(self, arr, dist, bbox, net, r):
        sl = self.window(bbox[0] - r, bbox[1] - r, bbox[2] + r, bbox[3] + r)
        m = dist(self.X[sl], self.Y[sl]) < r + SLACK
        a = arr[sl]
        if net is None:
            a[m] = -2
            return
        own = m & ((a == -1) | (a == net))
        a[m & ~own] = -2
        a[own] = net

    def rect(self, x1, y1, x2, y2, layers, net):
        def f(X, Y):
            dx = np.maximum(np.maximum(x1 - X, X - x2), 0)
            dy = np.maximum(np.maximum(y1 - Y, Y - y2), 0)
            return np.hypot(dx, dy)
        for l in layers:
            self.claim(self.T[l], f, (x1, y1, x2, y2), net, CLR + TW / 2)
        self.claim(self.V, f, (x1, y1, x2, y2), net, CLR + VIA_D / 2)

    def seg(self, a, b, layer, net, w):
        (ax, ay), (bx, by) = a, b

        def f(X, Y):
            vx, vy = bx - ax, by - ay
            L2 = vx * vx + vy * vy or 1e-9
            t = np.clip(((X - ax) * vx + (Y - ay) * vy) / L2, 0, 1)
            return np.hypot(X - (ax + t * vx), Y - (ay + t * vy))
        bb = (min(ax, bx), min(ay, by), max(ax, bx), max(ay, by))
        self.claim(self.T[layer], f, bb, net, w / 2 + CLR + TW / 2)
        self.claim(self.V, f, bb, net, w / 2 + CLR + VIA_D / 2)

    def circle(self, x, y, rad, layers, net, hole=False):
        def f(X, Y):
            return np.maximum(np.hypot(X - x, Y - y) - rad, 0)
        bb = (x - rad, y - rad, x + rad, y + rad)
        c = 0.25 if hole else CLR
        for l in layers:
            self.claim(self.T[l], f, bb, net, c + TW / 2)
        self.claim(self.V, f, bb, net, c + VIA_D / 2)


class Router:
    """A grid A* router on the two outer layers; the inner layers are GND and +3V3_SCR planes."""

    def __init__(self, design, board, grid, nets):
        self.d, self.board, self.g = design, board, grid
        self.netid = {n: i for i, n in enumerate(nets)}
        self.failed = []
        self.vias = set()  # grid cells holding a via

    def passable(self, net, width):
        n = self.netid[net]
        T = [(t == -1) | (t == n) for t in self.g.T]
        V = (self.g.V == -1) | (self.g.V == n)
        for _ in range(int(math.ceil(((width - TW) / 2) / GRID - 1e-9))):  # wide tracks
            for idx in range(2):
                t = T[idx].copy()
                t[1:, :] &= T[idx][:-1, :]
                t[:-1, :] &= T[idx][1:, :]
                t[:, 1:] &= T[idx][:, :-1]
                t[:, :-1] &= T[idx][:, 1:]
                T[idx] = t
        return T, V

    def astar(self, net, sources, targets, width, extra_target=None):
        T, V = self.passable(net, width)
        tl = list(targets)
        tbox = None
        if tl:
            tbox = (min(t[1] for t in tl), min(t[2] for t in tl), max(t[1] for t in tl), max(t[2] for t in tl))
        open_, best, prev = [], {}, {}
        for l, i, j in sources:
            if T[l][i, j]:
                st = (l, i, j, 8)
                best[st] = 0
                heapq.heappush(open_, (self.h(i, j, tbox), 0, st))
        tset = set(tl)
        while open_:
            _, g, st = heapq.heappop(open_)
            if best.get(st, 1e18) < g:
                continue
            l, i, j, d = st
            if (l, i, j) in tset or (extra_target and extra_target(l, i, j, V)):
                path = [(l, i, j)]
                while st in prev:
                    st = prev[st]
                    path.append(st[:3])
                return path[::-1]
            nxt = []
            for k, (di, dj) in enumerate(DIRS):
                tc = 0
                if d != 8:
                    turn = min((k - d) % 8, (d - k) % 8)
                    if turn > 2:
                        continue
                    tc = (0, 0.4, 1.5)[turn]
                ni, nj = i + di, j + dj
                if not (0 <= ni < self.g.nx and 0 <= nj < self.g.ny) or not T[l][ni, nj]:
                    continue
                if di and dj and not (T[l][i + di, j] or T[l][i, j + dj]):
                    continue
                step = (1.414 if di and dj else 1.0) * (1.25 if l == 1 else 1.0)
                nxt.append(((l, ni, nj, k), g + step + tc))
            if V[i, j] and T[1 - l][i, j]:
                nxt.append(((1 - l, i, j, 8), g + 12))
            for ns, ng in nxt:
                if ng < best.get(ns, 1e18):
                    best[ns] = ng
                    prev[ns] = st
                    heapq.heappush(open_, (ng + 1.2 * self.h(ns[1], ns[2], tbox), ng, ns))
        return None

    @staticmethod
    def h(i, j, box):
        if box is None:
            return 0
        dx = max(box[0] - i, 0, i - box[2])
        dy = max(box[1] - j, 0, j - box[3])
        return max(dx, dy) + 0.414 * min(dx, dy)

    def commit(self, net, path, width):
        """Turn a grid path into tracks and vias, and claim their space."""
        netinfo = self.board.FindNet(net)
        n = self.netid[net]
        layers = [pcbnew.F_Cu, pcbnew.B_Cu]
        for a, b in zip(path, path[1:]):
            if a[0] != b[0]:
                if (a[1], a[2]) in self.vias:  # one already there (same net): share it
                    continue
                self.vias.add((a[1], a[2]))
                x, y = self.g.xy(a[1], a[2])
                v = pcbnew.PCB_VIA(self.board)
                v.SetPosition(self.d.P(x, y))
                v.SetDrill(MM(VIA_HOLE))
                v.SetWidth(MM(VIA_D))
                v.SetNet(netinfo)
                self.board.Add(v)
                self.g.circle(x, y, VIA_D / 2, (0, 1), n)
        runs, run = [], [path[0]]
        for pt in path[1:]:
            if pt[0] != run[-1][0]:
                runs.append(run)
                run = [pt]
            else:
                run.append(pt)
        runs.append(run)
        for run in runs:
            if len(run) < 2:
                continue
            pts = [run[0]]
            for k in range(1, len(run) - 1):
                d1 = (run[k][1] - pts[-1][1], run[k][2] - pts[-1][2])
                d2 = (run[k + 1][1] - run[k][1], run[k + 1][2] - run[k][2])
                if d1[0] * d2[1] - d1[1] * d2[0] != 0:
                    pts.append(run[k])
            pts.append(run[-1])
            for a, b in zip(pts, pts[1:]):
                ax, ay = self.g.xy(a[1], a[2])
                bx, by = self.g.xy(b[1], b[2])
                t = pcbnew.PCB_TRACK(self.board)
                t.SetStart(self.d.P(ax, ay))
                t.SetEnd(self.d.P(bx, by))
                t.SetWidth(MM(width))
                t.SetLayer(layers[a[0]])
                t.SetNet(netinfo)
                self.board.Add(t)
                self.g.seg((ax, ay), (bx, by), a[0], n, width)

    def pad_cells(self, pad):
        x1, y1, x2, y2 = self.d.pad_box(pad)
        layers = (0, 1) if is_th(pad) else (0,)
        out = set()
        i1, j1 = self.g.ij(x1, y1)
        i2, j2 = self.g.ij(x2, y2)
        for i in range(i1, i2 + 1):
            for j in range(j1, j2 + 1):
                x, y = self.g.xy(i, j)
                # on the pad's real shape (round and oval pads too), with a little margin
                if all(pad.HitTest(self.d.P(x + dx, y + dy)) for dx, dy in
                       ((0, 0), (0.07, 0), (-0.07, 0), (0, 0.07), (0, -0.07))):
                    for l in layers:
                        out.add((l, i, j))
        return out

    def route_net(self, net, pads, width):
        pads = sorted(pads, key=lambda p: (p.GetPosition().x, p.GetPosition().y))
        tree = set(self.pad_cells(pads[0]))
        todo = pads[1:]
        while todo:
            sample = list(tree)[::7] or list(tree)

            def dist(p):
                pi, pj = self.g.ij(*self.d.pad_xy(p))
                return min(abs(c[1] - pi) + abs(c[2] - pj) for c in sample)
            todo.sort(key=dist)
            p = todo.pop(0)
            tg = self.pad_cells(p)
            path = self.astar(net, tree, tg, width)
            if not path:
                self.failed.append((net, ref_pad(p)))
                continue
            self.commit(net, path, width)
            tree |= set(path) | tg

    def drop_vias(self, net, pad, count=1):
        """Join a surface-mount pad to its plane: a short track and a via (or several)."""
        ok = ~self.g.padmask
        for _ in range(count):
            def done(l, i, j, V):
                return l == 0 and V[i, j] and ok[i, j]
            path = self.astar(net, self.pad_cells(pad), (), TW, extra_target=done)
            if not path:
                self.failed.append((net, ref_pad(pad)))
                return
            self.commit(net, path + [(1, path[-1][1], path[-1][2])], TW)


def is_th(pad):
    return pad.GetAttribute() == pcbnew.PAD_ATTRIB_PTH


def ref_pad(pad):
    return pad.GetParentFootprint().GetReference() + "." + pad.GetNumber()


# ---------------------------------------------------------------------------


class Design:
    """One board layout: its parts, outline, keep-outs and silkscreen."""

    def __init__(self, folder, name, title, origin=(150.0, 100.0)):
        self.folder, self.name, self.title = folder, name, title
        self.sch = os.path.join(folder, name + ".kicad_sch")
        self.pcb = os.path.join(folder, name + ".kicad_pcb")
        self.out = os.path.join(folder, "out")
        self.ox, self.oy = origin
        self.parts = []
        self.outline = None  # (left, top, right, bottom), mm
        self.corner = 1.5
        self.keepouts = []  # rectangles with no copper on any layer (antenna)
        self.silk = []  # (text, x, y, size, angle)
        self.fab = []  # rectangles on the assembly layer
        self.fab_text = []
        self.widths = {"+5V": 0.5}
        self.multi_via = {("U2", "2"): 3}  # pads that get more than one via to their plane
        self.notes = list(SCH_NOTES)
        self.solid_zone = set()  # footprints whose pads join the pours without thermal spokes
        self.solid_pads = set()  # (ref, pad): single pads that join the pours solidly (no room for spokes)
        self.qr = []  # (text, x, y, size): QR codes on the silkscreen (no vias under them)

    def part(self, ref, sym, value, fp, lcsc, x, y, rot, pins, desc=""):
        self.parts.append(dict(ref=ref, sym=sym, value=value, fp=fp, lcsc=lcsc, x=x, y=y, rot=rot,
                               pins=pins, desc=desc))

    def P(self, x, y):
        return pcbnew.VECTOR2I(MM(self.ox + x), MM(self.oy + y))

    def pad_box(self, pad):
        bb = pad.GetBoundingBox()
        return (pcbnew.ToMM(bb.GetX()) - self.ox, pcbnew.ToMM(bb.GetY()) - self.oy,
                pcbnew.ToMM(bb.GetRight()) - self.ox, pcbnew.ToMM(bb.GetBottom()) - self.oy)

    def pad_xy(self, pad):
        v = pad.GetPosition()
        return pcbnew.ToMM(v.x) - self.ox, pcbnew.ToMM(v.y) - self.oy

    # -- schematic ---------------------------------------------------------
    def write_schematic(self):
        root = None
        if os.path.exists(self.sch):
            m = re.search(r'\(uuid "?([0-9a-f-]{36})"?\)', open(self.sch, encoding="utf-8").read())
            root = m.group(1) if m else None
        root = root or _u()
        items = []
        for p in self.parts:
            s = SYMS[p["sym"]]
            X, Y = SCH_POS[p["ref"]]
            body_right = max([b[3] for b in s["body"] if b[0] == "rect"] + [2.54])
            props = [("Reference", p["ref"], X + body_right + 1.27, Y - 1.27, False),
                     ("Value", p["value"], X + body_right + 1.27, Y + 1.27, False),
                     ("Footprint", p["fp"], X, Y, True), ("Datasheet", "~", X, Y, True),
                     ("Description", p["desc"], X, Y, True)]
            if p["lcsc"]:
                props.append(("LCSC", p["lcsc"], X, Y, True))
            in_bom = "no" if p["sym"] in ("Hole", "TP") else "yes"
            lines = [f'(symbol (lib_id "{self.name}:{s["name"]}") (at {_fmt(X)} {_fmt(Y)} 0) (unit 1) '
                     f'(exclude_from_sim no) (in_bom {in_bom}) (on_board yes) (dnp no) (uuid "{_u()}")']
            for k, v, x, y, hide in props:
                lines.append(f'(property "{k}" "{v}" (at {_fmt(x)} {_fmt(y)} 0) {_eff(hide, None if hide else "left")})')
            for num, *_ in s["pins"]:
                lines.append(f'(pin "{num}" (uuid "{_u()}"))')
            lines.append(f'(instances (project "{self.name}" (path "/{root}" (reference "{p["ref"]}") (unit 1))))')
            lines.append(")")
            items.append(" ".join(lines))
            for num, pname, x, y, a, ln in s["pins"]:  # a label or a no-connect at every pin
                px, py = X + x, Y - y
                net = p["pins"].get(num)
                if not net:
                    items.append(f'(no_connect (at {_fmt(px)} {_fmt(py)}) (uuid "{_u()}"))')
                    continue
                ang = {0: 180, 180: 0, 270: 90, 90: 270}[a]
                just = "right" if ang in (180, 270) else "left"
                items.append(f'(global_label "{net}" (shape passive) (at {_fmt(px)} {_fmt(py)} {ang}) '
                             f'(fields_autoplaced yes) {_eff(False, just)} (uuid "{_u()}") '
                             f'(property "Intersheetrefs" "${{INTERSHEET_REFS}}" (at {_fmt(px)} {_fmt(py)} 0) {_eff(True)}))')
        notes = [(25.4, 25.4, f"{self.title}. Generated by generate.py: change the script, not this sheet.", 2.5)]
        for x, y, t, sz in notes + self.notes:
            items.append(f'(text "{t}" (exclude_from_sim no) (at {_fmt(x)} {_fmt(y)} 0) {_eff(False, "left", sz)} (uuid "{_u()}"))')
        libs = " ".join(_lib_symbol(s, self.name + ":") for s in SYMS.values())
        doc = (f'(kicad_sch (version 20231120) (generator "eeschema") (generator_version "8.0") '
               f'(uuid "{root}") (paper "A3") (title_block (title "{self.title}") (rev "A") '
               f'(comment 1 "AGPL-3.0")) (lib_symbols {libs}) {" ".join(items)} '
               f'(sheet_instances (path "/" (page "1"))))')
        open(self.sch, "w", encoding="utf-8").write(doc)
        lib = ('(kicad_symbol_lib (version 20231120) (generator "kicad_symbol_editor") (generator_version "8.0") '
               + " ".join(_lib_symbol(s, "") for s in SYMS.values()) + ")")
        open(os.path.join(self.folder, self.name + ".kicad_sym"), "w", encoding="utf-8").write(lib)
        open(os.path.join(self.folder, "sym-lib-table"), "w", encoding="utf-8").write(
            f'(sym_lib_table (version 7) (lib (name "{self.name}") (type "KiCad") '
            f'(uri "${{KIPRJMOD}}/{self.name}.kicad_sym") (options "") (descr "Orbit Station symbols")))\n')

    def load_netlist(self):
        os.makedirs(self.out, exist_ok=True)
        net_file = os.path.join(self.out, self.name + ".net")
        subprocess.run([CLI, "sch", "export", "netlist", "--format", "kicadsexpr", "-o", net_file, self.sch],
                       check=True, capture_output=True)
        tree = _sexpr(open(net_file, encoding="utf-8").read())

        def find(node, key):
            return [c for c in node[1:] if isinstance(c, list) and c and c[0] == key]

        def val(node, key):
            f = find(node, key)
            return f[0][1] if f and len(f[0]) > 1 else None
        comps = {val(c, "ref"): val(c, "tstamps") for c in find(find(tree, "components")[0], "comp")}
        nets = {val(n, "name"): [(val(x, "ref"), val(x, "pin")) for x in find(n, "node")]
                for n in find(find(tree, "nets")[0], "net")}
        return comps, nets

    # -- board helpers -----------------------------------------------------
    def text(self, board, s, x, y, size=1.0, angle=0, layer=pcbnew.F_SilkS):
        t = pcbnew.PCB_TEXT(board)
        t.SetText(s)
        t.SetPosition(self.P(x, y))
        t.SetLayer(layer)
        t.SetTextSize(pcbnew.VECTOR2I(MM(size), MM(size)))
        t.SetTextThickness(MM(max(0.15, size * 0.15)))
        if angle:
            t.SetTextAngleDegrees(angle)
        board.Add(t)

    def line(self, board, a, b, layer, w=0.12):
        s = pcbnew.PCB_SHAPE(board)
        s.SetShape(pcbnew.SHAPE_T_SEGMENT)
        s.SetStart(self.P(*a))
        s.SetEnd(self.P(*b))
        s.SetLayer(layer)
        s.SetWidth(MM(w))
        board.Add(s)

    def zone(self, board, net, layer, pts, rule=False):
        z = pcbnew.ZONE(board)
        if rule:
            z.SetIsRuleArea(True)
            z.SetDoNotAllowTracks(True)
            z.SetDoNotAllowVias(True)
            z.SetDoNotAllowPads(False)
            z.SetDoNotAllowFootprints(False)
            z.SetDoNotAllowZoneFills(True)
            z.SetLayerSet(pcbnew.LSET.AllCuMask())
            z.SetZoneName("Antenna keep-out")
        else:
            z.SetLayer(layer)
            z.SetNet(board.FindNet(net))
            z.SetMinThickness(MM(0.2))
            z.SetLocalClearance(MM(0.2))
            z.SetThermalReliefGap(MM(0.3))
            z.SetThermalReliefSpokeWidth(MM(0.4))
            z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
            z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
        o = z.Outline()
        o.NewOutline()
        for x, y in pts:
            o.Append(MM(self.ox + x), MM(self.oy + y))
        board.Add(z)

    # -- board -------------------------------------------------------------
    def build_board(self, route_order):
        comps, nets = self.load_netlist()
        if os.path.exists(self.pcb):
            os.remove(self.pcb)
        board = pcbnew.NewBoard(self.pcb)  # a fresh board with the .kicad_pro's rules
        board.SetCopperLayerCount(4)
        names = sorted(nets)
        for n in names:
            board.Add(pcbnew.NETINFO_ITEM(board, n))
        pin_net = {(ref, pin): n for n, nodes in nets.items() for ref, pin in nodes}

        fps = {}
        for p in self.parts:
            lib, fname = p["fp"].split(":")
            fp = pcbnew.FootprintLoad(os.path.join(FPLIB, lib + ".pretty"), fname)
            fp.SetReference(p["ref"])
            fp.SetValue(p["value"])
            fp.SetPosition(self.P(p["x"], p["y"]))
            fp.SetOrientationDegrees(p["rot"])
            fp.SetPath(pcbnew.KIID_PATH("/" + comps[p["ref"]]))
            fp.SetFPIDAsString(p["fp"])
            fp.SetSheetname("/")
            fp.SetSheetfile(self.name + ".kicad_sch")
            if p["lcsc"]:
                fp.SetField("LCSC", p["lcsc"])
                fp.GetField("LCSC").SetVisible(False)
            if fp.HasField("Description"):
                fp.GetField("Description").SetText(p["desc"])
            if p["ref"] in self.solid_zone:
                fp.SetLocalZoneConnection(pcbnew.ZONE_CONNECTION_FULL)
            fp.Reference().SetLayer(pcbnew.F_Fab)  # designators on the assembly layer
            fp.Value().SetLayer(pcbnew.F_Fab)
            fp.Value().SetVisible(False)
            board.Add(fp)
            fps[p["ref"]] = fp
            for pad in fp.Pads():
                if (p["ref"], pad.GetNumber()) in self.solid_pads:
                    pad.SetLocalZoneConnection(pcbnew.ZONE_CONNECTION_FULL)
                n = pin_net.get((p["ref"], pad.GetNumber()))
                if n:
                    pad.SetNet(board.FindNet(n))
        self.fps = fps

        L, T, R, B = self.outline
        r = self.corner
        for a, b in [((L + r, T), (R - r, T)), ((R, T + r), (R, B - r)), ((R - r, B), (L + r, B)), ((L, B - r), (L, T + r))]:
            self.line(board, a, b, pcbnew.Edge_Cuts, 0.1)
        for cx, cy, sx, sy in [(L + r, T + r, -1, -1), (R - r, T + r, 1, -1), (R - r, B - r, 1, 1), (L + r, B - r, -1, 1)]:
            arc = pcbnew.PCB_SHAPE(board)
            arc.SetShape(pcbnew.SHAPE_T_ARC)
            arc.SetArcGeometry(self.P(cx, cy + sy * r), self.P(cx + sx * r / math.sqrt(2), cy + sy * r / math.sqrt(2)),
                               self.P(cx + sx * r, cy))
            arc.SetLayer(pcbnew.Edge_Cuts)
            arc.SetWidth(MM(0.1))
            board.Add(arc)

        g = Grid(self.outline)
        rt = Router(self, board, g, names)
        X, Y = g.X, g.Y
        for l in (0, 1):
            g.T[l][(X < L + EDGE + TW / 2) | (X > R - EDGE - TW / 2) | (Y < T + EDGE + TW / 2) | (Y > B - EDGE - TW / 2)] = -2
        g.V[(X < L + EDGE + VIA_D / 2) | (X > R - EDGE - VIA_D / 2) | (Y < T + EDGE + VIA_D / 2) | (Y > B - EDGE - VIA_D / 2)] = -2
        for k in self.keepouts:
            self.zone(board, None, None, [(k[0], k[1]), (k[2], k[1]), (k[2], k[3]), (k[0], k[3])], rule=True)
            m = (X >= k[0] - 0.4) & (X <= k[2] + 0.4) & (Y >= k[1] - 0.4) & (Y <= k[3] + 0.4)
            g.T[0][m] = g.T[1][m] = g.V[m] = -2
        for _t, qx, qy, qs in self.qr:  # silkscreen can't print over a via
            r = qs / 2 + 1.0
            g.V[(X > qx - r - VIA_D / 2) & (X < qx + r + VIA_D / 2) & (Y > qy - r - VIA_D / 2) & (Y < qy + r + VIA_D / 2)] = -2
        for fp in fps.values():
            for pad in fp.Pads():
                x1, y1, x2, y2 = self.pad_box(pad)
                if pad.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH:
                    g.circle((x1 + x2) / 2, (y1 + y2) / 2, (x2 - x1) / 2, (0, 1), None, hole=True)
                    continue
                net = pad.GetNetname()
                nid = rt.netid.get(net) if net in rt.netid and not net.startswith("unconnected") else -100
                g.rect(x1, y1, x2, y2, (0, 1) if is_th(pad) else (0,), nid)
                if is_th(pad):  # the drill: keep vias a hole-clearance away
                    g.circle((x1 + x2) / 2, (y1 + y2) / 2, pad.GetDrillSize().x / 2e6, (), nid, hole=True)
                i1, j1 = g.ij(x1 - VIA_D / 2, y1 - VIA_D / 2)
                i2, j2 = g.ij(x2 + VIA_D / 2, y2 + VIA_D / 2)
                g.padmask[max(i1, 0):i2 + 1, max(j1, 0):j2 + 1] = True

        def pads_of(net):
            return [pad for fp in fps.values() for pad in fp.Pads() if pad.GetNetname() == net]

        # Every surface-mount GND and +3V3_SCR pad drops a via to its plane; through-hole pads
        # reach the planes themselves.
        for net in ("GND", "+3V3_SCR"):
            for pad in sorted(pads_of(net), key=ref_pad):
                if not is_th(pad):
                    key = (pad.GetParentFootprint().GetReference(), pad.GetNumber())
                    big = self.pad_box(pad)[2] - self.pad_box(pad)[0] > 2.5
                    rt.drop_vias(net, pad, self.multi_via.get(key, 1) if big else 1)
        for net in route_order:
            pads = pads_of(net)
            if len(pads) > 1:
                rt.route_net(net, pads, self.widths.get(net, TW))

        outline = [(L, T), (R, T), (R, B), (L, B)]
        self.zone(board, "GND", pcbnew.In1_Cu, outline)
        self.zone(board, "+3V3_SCR", pcbnew.In2_Cu, outline)
        self.zone(board, "GND", pcbnew.F_Cu, outline)
        self.zone(board, "GND", pcbnew.B_Cu, outline)

        for s, x, y, size, angle in self.silk:
            self.text(board, s, x, y, size, angle)
        for (x1, y1, x2, y2) in self.fab:
            for a, b in [((x1, y1), (x2, y1)), ((x2, y1), (x2, y2)), ((x2, y2), (x1, y2)), ((x1, y2), (x1, y1))]:
                self.line(board, a, b, pcbnew.F_Fab, 0.1)
        for text, x, y, size in self.qr:
            b = pcbnew.PCB_BARCODE(board)
            b.SetKind(pcbnew.BARCODE_T_QR_CODE)
            b.SetErrorCorrection(pcbnew.BARCODE_ECC_T_M)
            b.SetText(text)
            b.SetShowText(False)
            b.SetLayer(pcbnew.F_SilkS)
            b.SetWidth(MM(size))
            b.SetHeight(MM(size))
            b.SetPosition(self.P(x, y))
            b.AssembleBarcode()
            board.Add(b)
        for s, x, y, size in self.fab_text:
            self.text(board, s, x, y, size, 0, pcbnew.F_Fab)
        pcbnew.SaveBoard(self.pcb, board)
        return rt.failed

    def check(self):
        def run(args):
            subprocess.run([CLI] + args, capture_output=True, text=True)

        def show(v):
            print("  ", v.get("severity"), v.get("type"), v.get("description"),
                  [i.get("description") for i in v.get("items", [])][:2])
        erc_file = os.path.join(self.out, "erc.json")
        run(["sch", "erc", "--format", "json", "-o", erc_file, self.sch])
        ev = [v for s in json.load(open(erc_file, encoding="utf-8")).get("sheets", []) for v in s.get("violations", [])]
        print(f"ERC: {len(ev)} violations")
        for v in ev[:30]:
            show(v)
        drc_file = os.path.join(self.out, "drc.json")
        run(["pcb", "drc", "--schematic-parity", "--refill-zones", "--save-board", "--format", "json",
             "-o", drc_file, self.pcb])
        drc = json.load(open(drc_file, encoding="utf-8"))
        for key in ("violations", "unconnected_items", "schematic_parity"):
            items = drc.get(key, [])
            print(f"DRC {key}: {len(items)}")
            for v in items[:40]:
                show(v)
        for side in ("top", "bottom"):
            run(["pcb", "render", "--side", side, "--width", "2000", "--height", "1500", "--quality", "basic",
                 "-o", os.path.join(self.out, side + ".png"), self.pcb])
        run(["sch", "export", "pdf", "-o", os.path.join(self.out, "schematic.pdf"), self.sch])

    def run(self, route_order=None):
        if route_order is None:
            route_order = (["+5V", "SCLK", "MOSI"] + [f"SCL{n}" for n in range(1, 6)] + [f"SDA{n}" for n in range(1, 6)]
                           + [f"CS{n}" for n in range(1, 6)] + ["DC", "RST", "LED_A"] + [f"SENSE{n}" for n in range(1, 6)])
        self.write_schematic()
        failed = self.build_board(route_order)
        print("unrouted:", failed or "none")
        self.check()
