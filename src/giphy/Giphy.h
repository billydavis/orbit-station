#pragma once

// GIFs from Giphy (api.giphy.com), for the giphy control.
//
// Needs the board's giphyApiKey setting (settings::Values). Screens on the
// same feed take turns through one list, so each shows a different GIF.
//
// Feeds: trending; search (query); random (query is an optional tag: one
// API call per GIF, so a GIF stays at least RANDOM_MIN_MS); and
// trendingSearches (Giphy's hot search terms, listed hourly, a few GIFs of
// each in turn).
// The network side runs on the Feeds task (feeds::begin), one request per
// pass, so it costs no task of its own: serve() lists a feed (50 GIFs at a
// time) and downloads the next GIF for a screen whose time is up.
//
// A GIF is downloaded whole into PSRAM, at 200 px on its short side
// (Giphy's fixed_height or fixed_width rendition, or the _downsampled one
// with fewer frames when that's over MAX_BYTES), and opened with GifPlayer.
// It stays compressed; the giphy control decodes it a frame at a time.

#include "ui/GifPlayer.h"
#include <Arduino.h>
#include <memory>

namespace giphy {

    constexpr size_t MAX_BYTES = 1536 * 1024;
    // A beta key allows about 100 calls an hour; random makes one per GIF.
    constexpr uint32_t RANDOM_MIN_MS = 40000;

    struct Feed {
        String kind; // trending, search, random or trendingSearches
        String query; // search: required; random: an optional tag
        String rating; // g, pg, pg-13, r
        uint32_t changeMs = 0;
        bool sameFeed(const Feed &o) const { return kind == o.kind && query == o.query && rating == o.rating; }
    };

    // One GIF, ready to play. Only the loader plays it (one frame at a time
    // onto canvas), so it needs no lock; whoever plays it holds a
    // shared_ptr for the length of the job.
    struct Clip {
        String id, title;
        String term; // trendingSearches: the search term it came from
        int width = 0, height = 0;
        size_t bytes = 0;
        GifPlayer player;
        uint16_t *canvas = nullptr; // width x height, byte-swapped RGB565, PSRAM
        ~Clip() { free(canvas); }
    };
    using ClipPtr = std::shared_ptr<Clip>;

    struct Showing {
        ClipPtr clip; // null while there's nothing to show yet
        String message; // why there's nothing, if there's nothing
    };

    void begin();

    // Called by a giphy screen as it draws: what to show, and keeps the
    // screen's feed served. A screen that stops asking is let go (its GIF
    // freed) after 10 s.
    Showing show(int screen, const Feed &feed);

    // The screen put up the GIF show() gave it: its time starts now.
    void started(int screen, const ClipPtr &clip);

    // On the Feeds task: at most one request. Returns true if it made one.
    bool serve(const String &apiKey);

}
