"""Makes src/giphy/GiphyMark.h, the "Powered By GIPHY" mark the giphy
control bends round the foot of the circle.

The mark is Giphy's own, from its attribution marks pack
(https://media.giphy.com/giphy-attribution-marks.zip, linked from the API
docs' Attribution section): Static Logos/Large/Dark Backgrounds/
Poweredby_640px-Black_HorizLogo.png. Giphy's artwork, not this project's:
it isn't covered by the AGPL. Download the pack, then:

    python scripts/giphy_mark.py "<path to Poweredby_640px-Black_HorizLogo.png>"

Needs Pillow. The header keeps the mark at the ring's size, on black, as
RGB565, so the board only has to bend it.
"""

import os
import sys

from PIL import Image

RING_W = 16  # keep in step with RING_IN in GiphyControl.cpp (120 - 104)
MARK_H = 15


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    mark = Image.open(sys.argv[1]).convert("RGBA")
    mark = mark.crop(mark.getchannel("A").getbbox())
    width = round(mark.width * MARK_H / mark.height)
    mark = mark.resize((width, MARK_H), Image.LANCZOS)
    strip = Image.new("RGBA", (width, RING_W), (0, 0, 0, 255))
    strip.alpha_composite(mark, (0, (RING_W - MARK_H) // 2))
    raw = strip.convert("RGB").tobytes()
    pixels = [tuple(raw[i : i + 3]) for i in range(0, len(raw), 3)]

    words = [((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3) for r, g, b in pixels]
    rows = []
    for i in range(0, len(words), 12):
        rows.append("    " + ", ".join(f"0x{w:04X}" for w in words[i : i + 12]) + ",")

    out = os.path.join(os.path.dirname(__file__), "..", "src", "giphy", "GiphyMark.h")
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write(
            "#pragma once\n\n"
            "// Giphy's \"Powered By GIPHY\" attribution mark (its artwork, not this\n"
            "// project's), at the giphy ring's size, on black, RGB565. Made by\n"
            "// scripts/giphy_mark.py from Giphy's attribution marks pack.\n\n"
            "#include <stdint.h>\n\n"
            "namespace giphy {\n\n"
            f"    constexpr int MARK_W = {width}, MARK_H = {RING_W};\n\n"
            "    const uint16_t MARK[MARK_W * MARK_H] = {\n"
            + "\n".join("    " + r for r in rows)
            + "\n    };\n\n"
            "}\n"
        )
    print(f"wrote {os.path.normpath(out)}: {width}x{RING_W}")


if __name__ == "__main__":
    main()
