#pragma once

// The ambient fit's backdrop (giphy and makapix): round a picture that
// doesn't cover the screen, a dim blur of its own colours instead of black.
//
// A CELLS x CELLS grid, each cell the average of 4x4 pixels of what a
// covering fit would show there, blended smoothly across the screen. The
// grid follows the picture a little on each new frame, but the drawn one
// only catches up once a cell has drifted 6 levels (of 255, on screen):
// between those the backdrop stays exactly the same, so it costs nothing on
// the wire. Drawing it takes a few ms, and only the bands are drawn.

#include <cstdint>

namespace ui {

    class Glow {
    public:
        Glow() = default;
        Glow(const Glow &) = delete;
        Glow &operator=(const Glow &) = delete;
        ~Glow();
        // A new frame: px is w x h RGB565, swapped if stored byte-swapped as
        // in a sprite's buffer. restart: a new picture (or a new fit), so the
        // glow starts from this frame. Returns false (nothing to draw) if
        // there's no memory for the grids (1.2 KB of PSRAM, made on first use).
        bool follow(const uint16_t *px, int w, int h, bool swapped, bool restart);
        // Onto a 240x240 byte-swapped picture, outside x0-x1 by y0-y1.
        void draw(uint16_t *dst, int x0, int x1, int y0, int y1) const;
        bool ready() const { return grids != nullptr; }

    private:
        int16_t *grids = nullptr; // the one following the picture, then the one drawn
    };

}
