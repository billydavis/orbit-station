#pragma once

// A credit bent round the foot of a round screen, on a black tab just big
// enough for it: the giphy control's "Powered By GIPHY" mark, and the
// makapix control's optional artist credit.
//
// build() takes the credit as a straight strip (RGB565 on black) and works
// out once which screen pixels the tab covers and their colours: about
// 2,000-3,000 pixels, 6 bytes each, in PSRAM. draw() then puts them over a
// frame in well under a millisecond. The tab runs from depth px inside the
// edge out to the glass, with rounded inner ends smoothed into the picture
// under it.

#include <LovyanGFX.hpp>

namespace ui {

    class CurvedTab {
    public:
        ~CurvedTab() { clear(); }
        // strip is w x h, RGB565; swapped: stored byte-swapped as in a
        // sprite's buffer. h at most depth. Returns false (and draws
        // nothing) if there's no memory.
        bool build(const uint16_t *strip, int w, int h, bool swapped, int depth);
        void draw(LGFX_Sprite &spr) const;
        void clear();
        bool ready() const { return pixels != nullptr; }

    private:
        struct Pixel {
            uint16_t at;     // y * 240 + x
            uint16_t colour; // byte-swapped like the sprites
            uint8_t cover;   // 255: all tab; less: its smoothed edge
        };
        Pixel *pixels = nullptr; // PSRAM
        int count = 0;
    };

}
