#include "CurvedTab.h"
#include <esp_heap_caps.h>

namespace ui {

    namespace {
        constexpr int SIZE = 240;
        constexpr float END = 3; // black past each end of the credit, px
    }

    void CurvedTab::clear() {
        heap_caps_free(pixels);
        pixels = nullptr;
        count = 0;
    }

    bool CurvedTab::build(const uint16_t *strip, int w, int h, bool swapped, int depth) {
        clear();
        if (w <= 0 || h <= 0 || h > depth) return false;
        // The strip's red, green and blue (0-255) at (x, y); black off it.
        auto stripAt = [&](int x, int y, float out[3]) {
            if (x < 0 || y < 0 || x >= w || y >= h) {
                out[0] = out[1] = out[2] = 0;
                return;
            }
            uint16_t c = strip[y * w + x];
            if (swapped) c = __builtin_bswap16(c);
            out[0] = (c >> 11) * (255 / 31.0f);
            out[1] = ((c >> 5) & 63) * (255 / 63.0f);
            out[2] = (c & 31) * (255 / 31.0f);
        };
        const int in = SIZE / 2 - depth;
        const float mid = in + depth / 2.0f, half = depth / 2.0f, len = w / 2.0f + END, top = (depth - h) / 2.0f;
        // Twice: count, then fill.
        for (int pass = 0; pass < 2; pass++) {
            int n = 0;
            for (int y = SIZE / 2; y < SIZE; y++) {
                for (int x = 0; x < SIZE; x++) {
                    const float dx = x + 0.5f - SIZE / 2, dy = y + 0.5f - SIZE / 2, rad = sqrtf(dx * dx + dy * dy);
                    if (rad < in - 1 || rad > SIZE / 2 + 1) continue; // nowhere near, or off the glass
                    // Along the arc from the bottom (left of it is the start of
                    // the credit), and out from the middle of the tab.
                    const float s = (atan2f(dy, dx) - (float) M_PI_2) * mid, t = rad - mid;
                    // Round the ends on the inside, and out to the edge of the
                    // glass: distance outside that, smoothed over a pixel.
                    const float ds = fabsf(s) > len ? fabsf(s) - len : 0, dt = t > 0 ? 0 : t;
                    const float cover = constrain(0.5f - (sqrtf(ds * ds + dt * dt) - half), 0.0f, 1.0f);
                    if (cover <= 0) continue;
                    if (pass == 1) {
                        // The top of the credit faces the middle of the screen.
                        const float u = w / 2.0f - s - 0.5f, v = rad - in - top - 0.5f;
                        const int ux = floorf(u), vy = floorf(v);
                        const float fu = u - ux, fv = v - vy;
                        float p[4][3];
                        stripAt(ux, vy, p[0]);
                        stripAt(ux + 1, vy, p[1]);
                        stripAt(ux, vy + 1, p[2]);
                        stripAt(ux + 1, vy + 1, p[3]);
                        const float k[4] = {(1 - fu) * (1 - fv), fu * (1 - fv), (1 - fu) * fv, fu * fv};
                        float rgb[3];
                        for (int ch = 0; ch < 3; ch++) rgb[ch] = p[0][ch] * k[0] + p[1][ch] * k[1] + p[2][ch] * k[2] + p[3][ch] * k[3];
                        pixels[n] = {(uint16_t) (y * SIZE + x), __builtin_bswap16(lgfx::color565(rgb[0], rgb[1], rgb[2])), (uint8_t) (cover * 255 + 0.5f)};
                    }
                    n++;
                }
            }
            if (pass == 0) {
                pixels = (Pixel *) heap_caps_malloc(n * sizeof(Pixel), MALLOC_CAP_SPIRAM);
                if (!pixels) return false;
            }
            count = n;
        }
        return true;
    }

    void CurvedTab::draw(LGFX_Sprite &spr) const {
        if (!pixels) return;
        uint16_t *dst = (uint16_t *) spr.getBuffer();
        for (int i = 0; i < count; i++) {
            const Pixel &p = pixels[i];
            if (p.cover == 255) {
                dst[p.at] = p.colour;
                continue;
            }
            // The edge: the tab over the picture, by how much of the pixel it covers.
            const uint16_t g = __builtin_bswap16(dst[p.at]), m = __builtin_bswap16(p.colour);
            const int a = p.cover, na = 255 - a;
            const int r = ((g >> 11) * na + (m >> 11) * a) / 255, gr = (((g >> 5) & 63) * na + ((m >> 5) & 63) * a) / 255,
                      b = ((g & 31) * na + (m & 31) * a) / 255;
            dst[p.at] = __builtin_bswap16((r << 11) | (gr << 5) | b);
        }
    }

}
