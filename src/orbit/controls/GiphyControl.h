#pragma once

#include "giphy/Giphy.h"
#include "orbit/Control.h"
#include <atomic>

namespace orbit {

    // Animated GIFs from Giphy (giphy/Giphy.h), changing every so often.
    // Needs the board's giphyApiKey setting. Screens on the same feed each
    // show a different GIF. Giphy's API terms require its "Powered By
    // GIPHY" mark wherever its GIFs show: every frame gets Giphy's own mark
    // (giphy/GiphyMark.h), curved along the bottom on a black tab.
    //
    // params (all settings):
    //   feed           trending (default); search; random; or trendingSearches
    //                  (Giphy's hot search terms, a few GIFs of each)
    //   query          search: what to search for (required, up to 50
    //                  characters); random: an optional tag; else unused
    //   rating         g (default), pg, pg-13 or r: Giphy's content rating
    //   changeSeconds  how long each GIF stays (default 60, 10-86400; random
    //                  at least 40, as it makes an API call per GIF); the
    //                  next one comes up once it has downloaded
    //   fit            fill (default): the short side spans the screen and the
    //                  middle shows; fit: the whole GIF, black around it;
    //                  ambient: the whole GIF, on a dim blur of its own colours
    //   transition     how one GIF changes to the next: random (default),
    //                  none, or one of transition::CHOICES
    //
    // GET adds gif: {id, title} for the GIF showing, plus term for
    // trendingSearches (state, never saved).
    //
    // Played as the picture control plays a GIF: the file stays compressed,
    // and the loader (orbit/Loader.h, core 1) decodes each frame onto the
    // GIF's own canvas and scales it into a 240x240 sprite, which the render
    // task swaps in when it's due. If the loader falls behind, the GIF slows
    // down, not the other screens.
    class GiphyControl : public Control {
    public:
        const char *name() const override { return "giphy"; }
        int parse(JsonObjectConst params, JsonObject out, String &error) const override;
        void draw(LGFX_Sprite &spr, JsonObjectConst params, const DrawContext &ctx) override;
        uint32_t refreshMs(int screen, JsonObjectConst params) const override;
        void report(int screen, JsonObject params) override;
        uint32_t contentId(int screen) const override { return screens[screen].contentId; }

        enum Load { Idle, Loading, Ready, Failed };
        enum Fit : uint8_t { FitFill, FitWhole, FitAmbient };
        // The loader's while state is Loading: target, fit, frame,
        // frameDelay, glow. The render task's otherwise.
        struct Screen {
            LGFX_Sprite *shown = nullptr;       // 240x240, PSRAM: what's up
            LGFX_Sprite *frame = nullptr;       // the next frame, being decoded or ready
            std::weak_ptr<giphy::Clip> playing; // the GIF in shown
            std::weak_ptr<giphy::Clip> target;  // the GIF frame comes from
            uint8_t fit = FitFill;              // how frame is (being) scaled
            bool advance = true;                // the job moves the GIF on a frame (not just rescales)
            bool swapNow = false;               // frame goes up as soon as it's ready (a new GIF, a new fit)
            std::atomic<int> state{Idle};       // of frame
            uint32_t frameDelay = 0, shownDelay = 0;
            uint32_t frameAt = 0; // when shown went up
            uint32_t seq = 0;     // goes up with each picture shown
            bool hasPicture = false;
            uint32_t feedKey = 0; // of the params the GIF comes from
            giphy::Feed feed;     // built from them
            uint32_t contentId = 0;
            String gifId, gifTitle, gifTerm;
            uint32_t drawnSeq[2] = {}; // what each display picture holds
            // Ambient fit: the backdrop's colours, two grids (the one following
            // the GIF, then the one drawn), PSRAM, made on first use.
            int16_t *glow = nullptr;
        };

    private:
        Screen screens[5];
    };

}
