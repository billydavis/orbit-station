#include "GiphyControl.h"
#include "orbit/Loader.h"
#include "orbit/Transition.h"
#include "giphy/GiphyMark.h"
#include "ui/CurvedTab.h"
#include "ui/Text.h"

namespace orbit {

    namespace {
        constexpr int SIZE = 240;
        constexpr size_t PICTURE_BYTES = SIZE * SIZE * 2;
        // The quickest a GIF plays (a 200 px frame takes 10-40 ms to decode
        // and scale).
        constexpr uint32_t MIN_FRAME_MS = 30;
        // How often a screen looks for its next GIF while one is up.
        constexpr uint32_t TICK_MS = 250;
        constexpr uint32_t SPINNER_MS = 50;
        const char *const FEEDS[] = {"trending", "search", "random", "trendingSearches", nullptr};
        const char *const RATINGS[] = {"g", "pg", "pg-13", "r", nullptr};
        const char *const FITS[] = {"fill", "fit", "ambient", nullptr};

        LGFX_Sprite *newSprite() {
            auto *s = new LGFX_Sprite();
            s->setPsram(true);
            s->setColorDepth(16);
            return s;
        }

        bool ensureBuffer(LGFX_Sprite *&s) {
            if (!s) s = newSprite();
            return s->getBuffer() || s->createSprite(SIZE, SIZE);
        }

        // Where a w x h picture sits on the screen, scaled.
        //   cover: the short side spans the screen, centred; the long edges are trimmed
        //   else:  the long side spans the screen, centred, bands around it
        struct Place {
            int dw, dh, ox, oy;
        };

        Place place(int w, int h, bool cover) {
            Place p;
            if (cover == (w >= h)) {
                p.dh = SIZE;
                p.dw = (w * SIZE + h / 2) / h;
            } else {
                p.dw = SIZE;
                p.dh = (h * SIZE + w / 2) / w;
            }
            p.ox = (SIZE - p.dw) / 2;
            p.oy = (SIZE - p.dh) / 2;
            return p;
        }

        // ---- Ambient fit ----
        // The bands round the GIF show a dim blur of its colours: a CELLS x
        // CELLS grid, each cell the average of 4x4 pixels of what fill would
        // show there, blended smoothly across the screen. Only the bands are
        // drawn, a few ms a frame. The grid follows the GIF a little each
        // frame, but the drawn one only catches up once a cell has drifted
        // MOVE: between those the bands stay exactly the same, so they cost
        // nothing on the wire.
        constexpr int CELLS = 10;
        constexpr int GRID = CELLS * CELLS * 3; // values in a grid: on-screen 0-255 levels, x16
        constexpr int GLOW = 90;                // brightness, /256 (35%)
        constexpr int SATURATION = 307;         // /256 (120%)
        constexpr int FOLLOW = 4;               // the grid moves 1/FOLLOW of the way each frame
        constexpr int MOVE = 6 * 16;            // 6 levels

        void sampleGlow(const giphy::Clip &c, int16_t *g) {
            const Place p = place(c.width, c.height, true);
            constexpr int N = CELLS * 4; // samples across the screen
            for (int gy = 0; gy < CELLS; gy++) {
                for (int gx = 0; gx < CELLS; gx++) {
                    int r = 0, gr = 0, b = 0;
                    for (int j = 0; j < 4; j++) {
                        const int ys = ((gy * 4 + j) * 2 + 1) * SIZE / (2 * N);
                        const int sy = constrain((ys - p.oy) * c.height / p.dh, 0, c.height - 1);
                        const uint16_t *row = c.canvas + sy * c.width;
                        for (int i = 0; i < 4; i++) {
                            const int xs = ((gx * 4 + i) * 2 + 1) * SIZE / (2 * N);
                            const uint16_t v = __builtin_bswap16(row[constrain((xs - p.ox) * c.width / p.dw, 0, c.width - 1)]);
                            r += v >> 11;
                            gr += (v >> 5) & 63;
                            b += v & 31;
                        }
                    }
                    // The 16 samples' average, as 0-255.
                    int rgb[3] = {r * 255 / (31 * 16), gr * 255 / (63 * 16), b * 255 / (31 * 16)};
                    const int l = (77 * rgb[0] + 150 * rgb[1] + 29 * rgb[2]) >> 8;
                    int16_t *cell = g + (gy * CELLS + gx) * 3;
                    for (int k = 0; k < 3; k++) {
                        const int v = constrain(l + (rgb[k] - l) * SATURATION / 256, 0, 255);
                        cell[k] = (v * GLOW) >> 4; // x16 / 256
                    }
                }
            }
        }

        // On each frame: moves the screen's grids on. A new GIF (or a new
        // fit) starts from the frame it's on.
        void followGlow(GiphyControl::Screen &s, const giphy::Clip &c) {
            int16_t fresh[GRID];
            sampleGlow(c, fresh);
            int16_t *live = s.glow, *shown = s.glow + GRID;
            if (s.swapNow) {
                memcpy(live, fresh, sizeof fresh);
                memcpy(shown, fresh, sizeof fresh);
                return;
            }
            int drift = 0;
            for (int i = 0; i < GRID; i++) {
                live[i] += (fresh[i] - live[i]) / FOLLOW;
                drift = max(drift, abs(live[i] - shown[i]));
            }
            if (drift > MOVE) memcpy(shown, live, sizeof fresh);
        }

        // The grid onto the screen outside x0-x1 by y0-y1. Each pixel lies
        // between two cell centres on each axis; the weights are eased
        // (smoothstep), so the cells don't show as creases.
        void drawGlow(const int16_t *g, uint16_t *dst, int x0, int x1, int y0, int y1) {
            uint8_t cell[SIZE];
            uint16_t t[SIZE];
            for (int x = 0; x < SIZE; x++) {
                const int f = constrain((2 * x + 1) * CELLS * 256 / (2 * SIZE) - 128, 0, (CELLS - 1) * 256);
                const int i = min(f >> 8, CELLS - 2), u = f - i * 256;
                cell[x] = i;
                t[x] = (u * u * (768 - 2 * u)) >> 16;
            }
            int16_t row[GRID / CELLS];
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

        // The GIF's canvas onto a 240x240 picture, nearest pixel (both hold
        // byte-swapped RGB565, so it's a plain copy).
        //   fill: the short side spans the screen, centred; the long edges are trimmed
        //   else: the long side spans the screen, centred, on glow (or black)
        void scale(const giphy::Clip &c, uint16_t *dst, bool fill, const int16_t *glow) {
            const int w = c.width, h = c.height;
            const Place p = place(w, h, fill);
            const int x0 = max(p.ox, 0), x1 = min(p.ox + p.dw, SIZE), y0 = max(p.oy, 0), y1 = min(p.oy + p.dh, SIZE);
            if (!fill) {
                if (glow) drawGlow(glow, dst, x0, x1, y0, y1);
                else memset(dst, 0, PICTURE_BYTES); // fit leaves bands
            }
            uint16_t xs[SIZE];
            for (int x = x0; x < x1; x++) xs[x] = (x - p.ox) * w / p.dw;
            for (int y = y0; y < y1; y++) {
                const uint16_t *src = c.canvas + ((y - p.oy) * h / p.dh) * w;
                uint16_t *row = dst + y * SIZE;
                for (int x = x0; x < x1; x++) row[x] = src[xs[x]];
            }
        }

        // On the loader: the target GIF's next frame (or the one it's on,
        // rescaled), into the screen's frame sprite.
        void frameJob(void *arg, int) {
            GiphyControl::Screen &s = *(GiphyControl::Screen *) arg;
            const giphy::ClipPtr clip = s.target.lock(); // kept alive until the job is done
            if (!clip || !ensureBuffer(s.frame)) {
                s.state = GiphyControl::Failed;
                return;
            }
            if (s.advance) s.frameDelay = max(clip->player.next(clip->canvas), MIN_FRAME_MS);
            const int16_t *glow = nullptr;
            if (s.fit == GiphyControl::FitAmbient) {
                if (!s.glow) s.glow = (int16_t *) heap_caps_malloc(2 * GRID * sizeof(int16_t), MALLOC_CAP_SPIRAM);
                if (s.glow) { // else black, as fit
                    followGlow(s, *clip);
                    glow = s.glow + GRID;
                }
            }
            scale(*clip, (uint16_t *) s.frame->getBuffer(), s.fit == GiphyControl::FitFill, glow);
            s.state = GiphyControl::Ready;
        }

        void request(GiphyControl::Screen &s, const giphy::ClipPtr &clip, bool advance, bool swapNow, uint8_t fit) {
            s.target = clip;
            s.advance = advance;
            s.swapNow = swapNow;
            s.fit = fit;
            if (!advance) s.frameDelay = s.shownDelay;
            s.state = GiphyControl::Loading;
            if (!loader::post(frameJob, &s, 0)) s.state = GiphyControl::Idle; // full: asked again next draw
        }

        // FNV-1a over what picks the GIFs: checked on every draw, so it
        // allocates nothing.
        uint32_t feedKeyOf(JsonObjectConst p) {
            uint32_t h = 2166136261u;
            for (const char *key : {"feed", "query", "rating"}) {
                for (const char *c = p[key] | ""; *c; c++) h = (h ^ (uint8_t) *c) * 16777619u;
                h = (h ^ '|') * 16777619u;
            }
            return h;
        }

        // Giphy asks apps to show its "Powered By GIPHY" mark: its own artwork
        // (giphy/GiphyMark.h), bent round the foot of the circle on a black
        // tab just big enough for it, so the GIF fills the rest. Worked out
        // once, then put over each frame; it never changes, so it costs
        // nothing on the wire.
        ui::CurvedTab credit;
        bool creditTried = false;

        void drawCredit(LGFX_Sprite &spr) {
            if (!creditTried) {
                creditTried = true;
                credit.build(giphy::MARK, giphy::MARK_W, giphy::MARK_H, false, giphy::MARK_H);
            }
            credit.draw(spr);
        }

        uint32_t idOf(const String &gifId) {
            uint32_t h = 2166136261u;
            for (char c : gifId) h = (h ^ (uint8_t) c) * 16777619u;
            return h | 1; // never 0, which means nothing showing
        }
    }

    int GiphyControl::parse(JsonObjectConst in, JsonObject out, String &error) const {
        int status;
        if ((status = optionalChoice(in, out, "feed", FEEDS, error))) {
            error = "unknown giphy feed '" + in["feed"].as<String>() + "' (trending, search, random or trendingSearches)";
            return status;
        }
        if ((status = optionalChoice(in, out, "rating", RATINGS, error))) {
            error = "unknown giphy rating '" + in["rating"].as<String>() + "' (g, pg, pg-13 or r)";
            return status;
        }
        if ((status = optionalChoice(in, out, "fit", FITS, error))) {
            error = "unknown giphy fit '" + in["fit"].as<String>() + "' (fill, fit or ambient)";
            return status;
        }
        if ((status = optionalChoice(in, out, "transition", transition::CHOICES, error))) return status;
        const bool search = out["feed"] == "search";
        if (search || out["feed"] == "random") {
            if ((status = optionalString(in, out, "query", "", 50, error))) return status;
            String q = out["query"].as<String>();
            q.trim();
            if (search && q.isEmpty()) {
                error = "giphy feed 'search' requires params.query";
                return 400;
            }
            if (q.isEmpty()) out.remove("query"); // random: any GIF
            else out["query"] = q;
        }
        JsonVariantConst change = in["changeSeconds"];
        if (!change.isNull() && !change.is<long>()) {
            error = "params.changeSeconds must be a whole number";
            return 400;
        }
        out["changeSeconds"] = constrain(change.isNull() ? 60L : change.as<long>(), 10L, 86400L);
        return 0;
    }

    uint32_t GiphyControl::refreshMs(int screen, JsonObjectConst) const {
        const Screen &s = screens[screen];
        if (s.state == Loading) return 10;
        if (s.state == Ready) {
            if (s.swapNow) return 1;
            const uint32_t on = millis() - s.frameAt;
            return on >= s.shownDelay ? 1 : min(s.shownDelay - on, TICK_MS);
        }
        return s.hasPicture ? TICK_MS : SPINNER_MS;
    }

    void GiphyControl::draw(LGFX_Sprite &spr, JsonObjectConst p, const DrawContext &ctx) {
        Screen &s = screens[ctx.screen];
        const uint32_t feedKey = feedKeyOf(p);
        if (feedKey != s.feedKey) {
            // Another feed: what's up came from the old one.
            s.feedKey = feedKey;
            s.hasPicture = false;
            s.playing.reset();
            s.contentId = 0;
            s.gifId = s.gifTitle = s.gifTerm = "";
            // Built only when the params change: an animation draws ~30
            // times a second, and Strings made each time churn internal RAM.
            s.feed.kind = p["feed"] | "trending";
            s.feed.query = p["query"] | "";
            s.feed.rating = p["rating"] | "g";
        }
        s.feed.changeMs = (p["changeSeconds"] | 60) * 1000UL;
        const giphy::Showing showing = giphy::show(ctx.screen, s.feed);
        const char *fitName = p["fit"] | "fill";
        const uint8_t fit = !strcmp(fitName, "fit") ? FitWhole : !strcmp(fitName, "ambient") ? FitAmbient : FitFill;

        // ---- A finished frame goes up when it's due ----
        if (s.state == Failed) s.state = Idle;
        if (s.state == Ready && (s.swapNow || ctx.nowMs - s.frameAt >= s.shownDelay)) {
            const giphy::ClipPtr target = s.target.lock();
            const giphy::ClipPtr playing = s.hasPicture ? s.playing.lock() : nullptr;
            // Only a frame of what the screen should show now: not one decoded
            // for a GIF that has since been replaced, or came from the feed
            // before a change.
            const bool wanted = target && (s.swapNow ? target == showing.clip : target == playing);
            if (!wanted) s.state = Idle;
        }
        if (s.state == Ready && (s.swapNow || ctx.nowMs - s.frameAt >= s.shownDelay)) {
            const giphy::ClipPtr target = s.target.lock();
            if (s.swapNow && (!s.hasPicture || target != s.playing.lock())) {
                // A new GIF: its time starts now, and the transition plays.
                giphy::started(ctx.screen, target);
                s.contentId = idOf(target->id);
                s.gifId = target->id;
                s.gifTitle = target->title;
                s.gifTerm = target->term;
            }
            std::swap(s.shown, s.frame);
            s.shownDelay = s.frameDelay;
            s.frameAt = ctx.nowMs;
            s.seq++;
            s.playing = s.target;
            s.swapNow = false;
            s.hasPicture = true;
            s.state = Idle;
        }

        // ---- Ask for the next one ----
        if (s.state == Idle) {
            const giphy::ClipPtr playing = s.hasPicture ? s.playing.lock() : nullptr;
            if (showing.clip && showing.clip != playing) request(s, showing.clip, true, true, fit);
            else if (playing && fit != s.fit) request(s, playing, false, true, fit);
            else if (playing && !playing->player.single()) request(s, playing, true, false, fit);
        }

        if (s.hasPicture && s.shown) {
            if (ctx.pictureClean && s.drawnSeq[ctx.picture] == s.seq) return; // already there
            memcpy(spr.getBuffer(), s.shown->getBuffer(), PICTURE_BYTES);
            drawCredit(spr);
            s.drawnSeq[ctx.picture] = s.seq;
            return;
        }
        s.drawnSeq[ctx.picture] = 0;
        spr.fillScreen(TFT_BLACK);
        // Giphy asks apps to credit it.
        text::draw(spr, "GIPHY", 120, 62, 16, Align::MiddleCenter, 0x7BEF, TFT_BLACK);
        if (showing.message.length()) {
            text::draw(spr, showing.message, 120, 120, 13, Align::MiddleCenter, 0x7BEF, TFT_BLACK);
            return;
        }
        // Loading: a quarter arc going round a dim ring.
        constexpr int R = 26, W = 4;
        spr.fillArc(120, 125, R, R - W, 0, 360, 0x2104);
        const int a = ctx.nowMs * 360 / 1000 % 360;
        if (a + 90 <= 360) spr.fillArc(120, 125, R, R - W, a, a + 90, 0x7BEF);
        else {
            spr.fillArc(120, 125, R, R - W, a, 360, 0x7BEF);
            spr.fillArc(120, 125, R, R - W, 0, a + 90 - 360, 0x7BEF);
        }
        if (s.feed.query.length()) text::draw(spr, s.feed.query, 120, 178, 13, Align::MiddleCenter, 0x4208, TFT_BLACK);
    }

    void GiphyControl::report(int screen, JsonObject params) {
        const Screen &s = screens[screen];
        if (!s.hasPicture || s.gifId.isEmpty()) return;
        JsonObject gif = params["gif"].to<JsonObject>();
        gif["id"] = s.gifId;
        gif["title"] = s.gifTitle;
        if (s.gifTerm.length()) gif["term"] = s.gifTerm;
    }

}
