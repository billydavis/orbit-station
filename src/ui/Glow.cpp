#include "Glow.h"
#include <Arduino.h>
#include <esp_heap_caps.h>

namespace ui {

    namespace {
        constexpr int SIZE = 240;
        constexpr int CELLS = 10;
        constexpr int GRID = CELLS * CELLS * 3; // values in a grid: on-screen 0-255 levels, x16
        constexpr int GLOW = 90;                // brightness, /256 (35%)
        constexpr int SATURATION = 307;         // /256 (120%)
        constexpr int FOLLOW = 4;               // the grid moves 1/FOLLOW of the way each frame
        constexpr int MOVE = 6 * 16;            // 6 levels

        void sample(const uint16_t *px, int w, int h, bool swapped, int16_t *g) {
            // Where the picture would sit covering the screen: the short side spans it.
            int dw, dh;
            if (w >= h) {
                dh = SIZE;
                dw = (w * SIZE + h / 2) / h;
            } else {
                dw = SIZE;
                dh = (h * SIZE + w / 2) / w;
            }
            const int ox = (SIZE - dw) / 2, oy = (SIZE - dh) / 2;
            constexpr int N = CELLS * 4; // samples across the screen
            for (int gy = 0; gy < CELLS; gy++) {
                for (int gx = 0; gx < CELLS; gx++) {
                    int r = 0, gr = 0, b = 0;
                    for (int j = 0; j < 4; j++) {
                        const int ys = ((gy * 4 + j) * 2 + 1) * SIZE / (2 * N);
                        const uint16_t *row = px + constrain((ys - oy) * h / dh, 0, h - 1) * w;
                        for (int i = 0; i < 4; i++) {
                            const int xs = ((gx * 4 + i) * 2 + 1) * SIZE / (2 * N);
                            uint16_t v = row[constrain((xs - ox) * w / dw, 0, w - 1)];
                            if (swapped) v = __builtin_bswap16(v);
                            r += v >> 11;
                            gr += (v >> 5) & 63;
                            b += v & 31;
                        }
                    }
                    // The 16 samples' average, as 0-255.
                    const int rgb[3] = {r * 255 / (31 * 16), gr * 255 / (63 * 16), b * 255 / (31 * 16)};
                    const int l = (77 * rgb[0] + 150 * rgb[1] + 29 * rgb[2]) >> 8;
                    int16_t *cell = g + (gy * CELLS + gx) * 3;
                    for (int k = 0; k < 3; k++) {
                        const int v = constrain(l + (rgb[k] - l) * SATURATION / 256, 0, 255);
                        cell[k] = (v * GLOW) >> 4; // x16 / 256
                    }
                }
            }
        }
    }

    Glow::~Glow() { heap_caps_free(grids); }

    bool Glow::follow(const uint16_t *px, int w, int h, bool swapped, bool restart) {
        if (!grids) {
            grids = (int16_t *) heap_caps_malloc(2 * GRID * sizeof(int16_t), MALLOC_CAP_SPIRAM);
            if (!grids) return false;
            restart = true;
        }
        int16_t fresh[GRID];
        sample(px, w, h, swapped, fresh);
        int16_t *live = grids, *shown = grids + GRID;
        if (restart) {
            memcpy(live, fresh, sizeof fresh);
            memcpy(shown, fresh, sizeof fresh);
            return true;
        }
        int drift = 0;
        for (int i = 0; i < GRID; i++) {
            live[i] += (fresh[i] - live[i]) / FOLLOW;
            drift = max(drift, abs(live[i] - shown[i]));
        }
        if (drift > MOVE) memcpy(shown, live, sizeof fresh);
        return true;
    }

    // Each pixel lies between two cell centres on each axis; the weights are
    // eased (smoothstep), so the cells don't show as creases.
    void Glow::draw(uint16_t *dst, int x0, int x1, int y0, int y1) const {
        if (!grids) return;
        const int16_t *g = grids + GRID;
        uint8_t cell[SIZE];
        uint16_t t[SIZE];
        for (int x = 0; x < SIZE; x++) {
            const int f = constrain((2 * x + 1) * CELLS * 256 / (2 * SIZE) - 128, 0, (CELLS - 1) * 256);
            const int i = min(f >> 8, CELLS - 2), u = f - i * 256;
            cell[x] = i;
            t[x] = (u * u * (768 - 2 * u)) >> 16;
        }
        int16_t row[CELLS * 3];
        for (int y = 0; y < SIZE; y++) {
            const bool inside = y >= y0 && y < y1;
            if (inside && x0 <= 0 && x1 >= SIZE) continue;
            const int16_t *a = g + cell[y] * CELLS * 3, *b = a + CELLS * 3;
            for (int k = 0; k < CELLS * 3; k++) row[k] = a[k] + (((b[k] - a[k]) * t[y]) >> 8);
            uint16_t *out = dst + y * SIZE;
            auto px = [&](int x) {
                const int16_t *p = row + cell[x] * 3;
                int v[3];
                for (int k = 0; k < 3; k++) v[k] = constrain((p[k] + (((p[k + 3] - p[k]) * t[x]) >> 8)) >> 4, 0, 255);
                out[x] = __builtin_bswap16(((v[0] & 0xF8) << 8) | ((v[1] & 0xFC) << 3) | (v[2] >> 3));
            };
            if (inside) {
                for (int x = 0; x < x0; x++) px(x);
                for (int x = x1; x < SIZE; x++) px(x);
            } else {
                for (int x = 0; x < SIZE; x++) px(x);
            }
        }
    }

}
