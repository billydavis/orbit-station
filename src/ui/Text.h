#pragma once

// TrueType text drawn into a screen's picture, with the same font and sizes
// as info-orbs (Roboto through OpenFontRender), so ported controls look the
// same. Only call from the task that draws the screens.

#include <LovyanGFX.hpp>
#include <OpenFontRender.h>

namespace text {

    // Loads the font. Call once before drawing.
    bool begin();

    // Draws text with (x, y) at the point given by align. size uses info-orbs'
    // font sizes (scaled the same way), so a control's numbers carry over.
    // Antialiasing blends into bg, so pass the colour the text sits on.
    void draw(LGFX_Sprite &spr, const String &str, int x, int y, unsigned size, Align align, uint16_t fg, uint16_t bg);

    // The same with the size as the font's own pixel size (CSS font-size),
    // not info-orbs' scaled sizes.
    void drawPx(LGFX_Sprite &spr, const String &str, int x, int y, unsigned px, Align align, uint16_t fg, uint16_t bg);

    // Text blended over whatever is already there (a picture), where draw()
    // can only blend its edges into one bg colour. Slower: it draws into a
    // scratch picture first, so keep it for cached layers.
    void drawOver(LGFX_Sprite &spr, const String &str, int x, int y, unsigned px, Align align, uint16_t fg);

    // Width in pixels the text would take at this size.
    int width(const String &str, unsigned size);
    // The same with the font's own pixel size, as drawPx takes.
    int widthPx(const String &str, unsigned px);

    // The largest text that fits in w x h pixels, like info-orbs'
    // drawFittedString.
    void drawFitted(LGFX_Sprite &spr, const String &str, int x, int y, int w, int h, Align align, uint16_t fg, uint16_t bg);

}
