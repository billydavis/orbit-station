"""Pictures of a layout as it will look built, with a stand-in dev board plugged in.

KiCad has 3D models for the carrier's parts but none for a whole dev board, so this adds one
to a copy of the board (out/preview.kicad_pcb): a board of the dev board's size sitting on the
sockets, with the ESP32-S3-WROOM-1 module at the antenna end, two USB-C sockets at the other end
and pin headers underneath. The real .kicad_pcb is never changed. Run with KiCad's own Python:

    & "C:\\Program Files\\KiCad\\10.0\\bin\\python.exe" hardware\\render.py v3-compact-th

It writes into the layout's out/ folder:
    preview-top.png   straight down, dev board fitted
    preview-iso.png   angled, dev board fitted
    board-iso.png     angled, bare carrier (what comes back from the factory)
    board-back.png    the back
"""

import glob
import math
import os
import subprocess
import sys

import pcbnew

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from kicadgen import CLI, DEV_END_TO_PIN, DEV_LENGTH, DEV_PINS, DEV_WIDTH, FPLIB  # noqa: E402

SOCKET_TOP = 8.5  # the sockets' height: the dev board's pin header plastic sits on them
HEADER = 2.5  # the dev board's own pin header plastic
PCB_T = 1.6
Z0 = SOCKET_TOP + HEADER  # underside of the dev board
COLOUR = (0.05, 0.05, 0.08)  # the dev board's solder mask (near black)


def box_wrl(path, length, width, z0, z1, colour):
    """A plain box as VRML. KiCad reads VRML in units of 0.1 inch."""
    u = 1 / 2.54
    x, y = length / 2 * u, width / 2 * u
    a, b = z0 * u, z1 * u
    pts = [(-x, -y, a), (x, -y, a), (x, y, a), (-x, y, a), (-x, -y, b), (x, -y, b), (x, y, b), (-x, y, b)]
    faces = "0,3,2,1,-1, 4,5,6,7,-1, 0,1,5,4,-1, 1,2,6,5,-1, 2,3,7,6,-1, 3,0,4,7,-1"
    with open(path, "w") as f:
        f.write("#VRML V2.0 utf8\nShape {\n appearance Appearance { material Material { diffuseColor "
                f"{colour[0]} {colour[1]} {colour[2]} specularColor 0.2 0.2 0.2 shininess 0.3 }} }}\n"
                " geometry IndexedFaceSet { creaseAngle 0.5 coord Coordinate { point [ "
                + ", ".join("%.4f %.4f %.4f" % p for p in pts) + f" ] }} coordIndex [ {faces} ] }}\n}}\n")


def model_only(board, lib, name, pos, rot, z=0.0, model_rot=(0, 0, 0)):
    """A library footprint with its pads and drawings removed: just its 3D model."""
    src = pcbnew.FootprintLoad(os.path.join(FPLIB, lib + ".pretty"), name)
    fp = pcbnew.FOOTPRINT(board)
    for sm in src.Models():
        m = pcbnew.FP_3DMODEL()
        m.m_Filename = sm.m_Filename
        m.m_Offset = pcbnew.VECTOR3D(sm.m_Offset.x, sm.m_Offset.y, sm.m_Offset.z + z)
        m.m_Rotation = pcbnew.VECTOR3D(*model_rot)
        fp.Add3DModel(m)
    fp.SetPosition(pos)
    fp.SetOrientationDegrees(rot)
    fp.SetAttributes(pcbnew.FP_BOARD_ONLY | pcbnew.FP_EXCLUDE_FROM_BOM | pcbnew.FP_EXCLUDE_FROM_POS_FILES)
    board.Add(fp)
    return fp


def main(folder):
    folder = os.path.abspath(folder)
    pcb = glob.glob(os.path.join(folder, "*.kicad_pcb"))[0]
    out = os.path.join(folder, "out")
    os.makedirs(out, exist_ok=True)
    board = pcbnew.LoadBoard(pcb)

    def pad(ref, num):
        p = [q for q in board.FindFootprintByReference(ref).Pads() if q.GetNumber() == num][0].GetPosition()
        return pcbnew.ToMM(p.x), pcbnew.ToMM(p.y)
    j6_1, j6_22, j7_1, j7_22 = pad("J6", "1"), pad("J6", str(DEV_PINS)), pad("J7", "1"), pad("J7", str(DEV_PINS))
    p1 = ((j6_1[0] + j7_1[0]) / 2, (j6_1[1] + j7_1[1]) / 2)
    p22 = ((j6_22[0] + j7_22[0]) / 2, (j6_22[1] + j7_22[1]) / 2)
    span = math.hypot(p22[0] - p1[0], p22[1] - p1[1])
    eu = ((p22[0] - p1[0]) / span, (p22[1] - p1[1]) / span)  # antenna end -> USB end
    rot = board.FindFootprintByReference("J6").GetOrientationDegrees()  # its +y runs along eu

    def at(u, v=0.0):  # u mm from the dev board's antenna end, v mm off its centre line
        return pcbnew.VECTOR2I(pcbnew.FromMM(p1[0] + eu[0] * (u - DEV_END_TO_PIN) - eu[1] * v),
                               pcbnew.FromMM(p1[1] + eu[1] * (u - DEV_END_TO_PIN) + eu[0] * v))

    wrl = os.path.join(out, "devboard.wrl")
    box_wrl(wrl, DEV_LENGTH, DEV_WIDTH, Z0, Z0 + PCB_T, COLOUR)
    fp = pcbnew.FOOTPRINT(board)
    m = pcbnew.FP_3DMODEL()
    m.m_Filename = wrl.replace("\\", "/")
    fp.Add3DModel(m)
    fp.SetPosition(at(DEV_LENGTH / 2))
    fp.SetOrientationDegrees(rot + 90)
    fp.SetAttributes(pcbnew.FP_BOARD_ONLY | pcbnew.FP_EXCLUDE_FROM_BOM | pcbnew.FP_EXCLUDE_FROM_POS_FILES)
    board.Add(fp)
    model_only(board, "RF_Module", "ESP32-S3-WROOM-1", at(12.9 + 0.3), rot, Z0 + PCB_T)
    for v in (-7.0, 7.0):  # two USB-C sockets: the ESP32-S3's own USB and the USB-UART bridge
        model_only(board, "Connector_USB", "USB_C_Receptacle_GCT_USB4105-xx-A_16P_TopMnt_Horizontal",
                   at(DEV_LENGTH - 3.4, v), rot, Z0 + PCB_T)
    for ref in ("J6", "J7"):  # the dev board's own headers, plastic up against it, pins down
        model_only(board, "Connector_PinHeader_2.54mm", "PinHeader_1x22_P2.54mm_Vertical",
                   pcbnew.VECTOR2I(*[pcbnew.FromMM(v) for v in pad(ref, str(DEV_PINS))]), rot, Z0,
                   (180, 0, 0))
    preview = os.path.join(out, "preview.kicad_pcb")
    pcbnew.SaveBoard(preview, board)

    def render(src, name, *args):
        subprocess.run([CLI, "pcb", "render", "--quality", "high", "--floor", "--width", "2400", "--height",
                        "1800", "--background", "opaque", "-o", os.path.join(out, name)] + list(args) + [src],
                       capture_output=True)
        print("wrote", os.path.join(out, name))
    render(preview, "preview-top.png", "--side", "top", "--zoom", "0.9")
    render(preview, "preview-iso.png", "--perspective", "--rotate", "-50,0,-25", "--zoom", "0.85")
    render(pcb, "board-iso.png", "--perspective", "--rotate", "-50,0,-25", "--zoom", "0.85")
    render(pcb, "board-back.png", "--side", "bottom", "--zoom", "0.9")


if __name__ == "__main__":
    main(os.path.join(os.path.dirname(os.path.abspath(__file__)), sys.argv[1] if len(sys.argv) > 1 else "v3-compact-th"))
