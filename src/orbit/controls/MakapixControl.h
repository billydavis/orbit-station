#pragma once

#include "makapix/Artwork.h"
#include "orbit/Control.h"
#include "ui/CurvedTab.h"
#include "ui/Glow.h"

namespace orbit {

    // Pixel art from Makapix Club (makapix.club), animated, changing every so
    // often. Screens on the same feed each show a different artwork. Art is
    // scaled by the largest whole number that fits (32x32 at 7x, 64x64 at 3x)
    // and centred on black; 256x256 art is shrunk to fit.
    //
    // params (all settings):
    //   channel        all (default), promoted, user (the board owner's art),
    //                  by_user, hashtag, reactions
    //   user           handle, for by_user and reactions
    //   hashtag        without the #, for hashtag
    //   sort           random (default), server_order, created_at
    //   changeSeconds  how long each artwork stays (default 120, 10-86400)
    //   fit            crisp (default): largest whole multiple, centred on black
    //                  fill: covers the whole screen; long edges are trimmed and
    //                  pixels may be slightly uneven
    //                  ambient: as crisp, on a dim blur of the art's own colours
    //   transition     how one artwork changes to the next: random (default),
    //                  none, or one of transition::CHOICES
    //   credit         false (default) or true: "art by <artist> ·
    //                  makapix.club" round the foot of the circle, on a small
    //                  black tab over the art. Makapix doesn't ask for it, and
    //                  it covers part of the art, so it's off unless chosen.
    //
    // GET adds art: {postId, owner, url, width, height} for the artwork
    // showing (state, never saved), so a client can show it too.
    //
    // The first makapix screen pairs the board with makapix.club: it shows a
    // code to register there (see makapix/Makapix.h).
    class MakapixControl : public Control {
    public:
        const char *name() const override { return "makapix"; }
        int parse(JsonObjectConst params, JsonObject out, String &error) const override;
        void draw(LGFX_Sprite &spr, JsonObjectConst params, const DrawContext &ctx) override;
        uint32_t refreshMs(int screen, JsonObjectConst params) const override;
        uint32_t contentId(int screen) const override { return postIds[screen]; }
        void report(int screen, JsonObject params) override;

    private:
        uint32_t frameMs[5] = {500, 500, 500, 500, 500}; // per screen, from the art showing
        uint32_t postIds[5] = {};                        // the artwork showing, 0 for none
        std::weak_ptr<const makapix::Artwork> showing[5]; // for report(), without keeping it alive
        ui::CurvedTab credits[5];                         // the credit for the artwork showing
        uint32_t creditPost[5] = {};                      // which artwork credits[] is for
        ui::Glow glows[5];                                // the ambient fit's backdrop
        uint32_t glowPost[5] = {};                        // which artwork glows[] follows, 0 for none
        const uint16_t *glowFrame[5] = {};                // and the frame it last moved on
    };

}
