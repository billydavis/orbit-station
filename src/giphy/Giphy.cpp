#include "Giphy.h"
#include "core/Health.h"
#include "display/Display.h"
#include "net/NetLock.h"
#include "net/TlsClient.h"
#include <ArduinoJson.h>
#include <HTTPClient.h>
#include <WiFi.h>
#include <esp_heap_caps.h>
#include <vector>

namespace giphy {

    namespace {
        const char *BASE = "https://api.giphy.com/v1/";
        constexpr int SCREENS = display::NUM_SCREENS;
        constexpr int PAGE = 50; // GIFs a list call returns
        constexpr size_t MAX_LIST_BYTES = 768 * 1024; // a page of 50 is about 300 KB
        constexpr int MAX_TRENDING = 500; // Giphy's trending list is 500 long
        constexpr uint32_t TRENDING_FRESH_MS = 60 * 60 * 1000; // trending changes: start over after an hour
        constexpr int TERM_GIFS = 4; // trendingSearches: GIFs of each term before the next
        constexpr size_t MAX_TERMS_BYTES = 16 * 1024;
        // PSRAM left free for everything else while a GIF downloads (as
        // Makapix does): past PSRAM, allocations fall back to internal RAM,
        // which HTTPS needs.
        constexpr size_t PSRAM_RESERVE = 1024 * 1024;
        constexpr uint32_t IN_USE_MS = 10000; // a screen that stopped asking is let go
        constexpr uint32_t RETRY_MS = 60000;
        constexpr uint32_t RATE_LIMITED_MS = 10 * 60000; // beta keys: about 100 calls an hour
        constexpr uint32_t LOG_AGAIN_MS = 15 * 60000;
        // Downloads of one GIF that can come up short before it's skipped:
        // a network blip is worth a retry, but a GIF that never arrives
        // whole would otherwise hold the screen on the last one for good
        // (random has nothing else queued behind it).
        constexpr uint8_t MAX_TRIES = 3;
        const char *const NO_KEY = "Set a Giphy API key";

        // Fixed-size, so a page of 50 is one ~14 KB block, which goes to
        // PSRAM. As Strings, each GIF's id, title and URL (~170 characters)
        // were three small blocks of internal RAM held for as long as the
        // list was: about 30 KB for two feeds, splitting the memory HTTPS needs.
        struct Item {
            char id[24];
            char title[56];
            char url[192];
            char term[40];
            int width, height;
            size_t bytes;
        };

        // ArduinoJson keeps each string it parses as a block of its own: a
        // page of GIFs is hundreds of small ones. In PSRAM, they can't split
        // internal RAM.
        struct PsramAllocator : ArduinoJson::Allocator {
            void *allocate(size_t size) override { return heap_caps_malloc(size, MALLOC_CAP_SPIRAM); }
            void deallocate(void *p) override { heap_caps_free(p); }
            void *reallocate(void *p, size_t size) override { return heap_caps_realloc(p, size, MALLOC_CAP_SPIRAM); }
        };
        PsramAllocator psram;

        void copyText(char *dst, size_t size, const char *src) {
            strncpy(dst, src ? src : "", size - 1);
            dst[size - 1] = 0;
        }

        struct Term {
            char text[40];
        };

        struct FeedState {
            Feed feed;
            std::vector<Item> items;
            size_t next = 0;
            int offset = 0, total = 0;
            uint32_t listedAt = 0, failedAt = 0, retryMs = RETRY_MS;
            uint8_t tries = 0; // downloads of items[next] that came up short
            std::vector<Term> terms; // trendingSearches, in PSRAM (see Item)
            size_t nextTerm = 0;
            uint32_t termsAt = 0;
            String problem;
            String trouble; // as last logged
            uint32_t troubleAt = 0;
        };

        struct ScreenState {
            Feed feed;
            ClipPtr clip;
            uint32_t startedAt = 0; // 0 until the screen puts it up
            uint32_t wantedAt = 0;
            String problem;
        };

        SemaphoreHandle_t lock;
        struct Lock {
            Lock() { xSemaphoreTake(lock, portMAX_DELAY); }
            ~Lock() { xSemaphoreGive(lock); }
        };

        ScreenState screens[SCREENS];
        std::vector<FeedState> feeds; // only the Feeds task touches this
        bool keyMissing = false;

        // Signed: wantedAt is stored with its low bit set, so it can be 1 ms
        // ahead of now.
        bool inUse(const ScreenState &s, uint32_t now) {
            return s.wantedAt && (int32_t) (now - s.wantedAt) < (int32_t) IN_USE_MS;
        }

        const char *nameOf(const Feed &feed) {
            if (feed.kind == "search" || (feed.kind == "random" && feed.query.length())) return feed.query.c_str();
            return feed.kind.c_str();
        }

        void logTrouble(FeedState &fs, const String &what) {
            const uint32_t now = millis();
            if (fs.trouble == what && now - fs.troubleAt < LOG_AGAIN_MS) return;
            fs.trouble = what;
            fs.troubleAt = now;
            health::event("Giphy %s: %s", nameOf(fs.feed), what.c_str());
        }

        String encode(const String &s) {
            String out;
            for (char c : s) {
                if (isalnum((unsigned char) c) || strchr("-_.~", c)) {
                    out += c;
                } else {
                    char hex[4];
                    snprintf(hex, sizeof(hex), "%%%02X", (unsigned char) c);
                    out += hex;
                }
            }
            return out;
        }

        bool roomFor(size_t need) {
            return heap_caps_get_free_size(MALLOC_CAP_SPIRAM) >= need + PSRAM_RESERVE &&
                   heap_caps_get_largest_free_block(MALLOC_CAP_SPIRAM) >= need;
        }

        // What readBody returns when it has no body.
        constexpr int CUT_SHORT = -1; // the connection stalled or closed early
        constexpr int TOO_BIG = -2;   // more than max
        constexpr int NO_ROOM = -3;   // not enough PSRAM for it

        // Reads the rest of a reply into PSRAM. Returns its length, or one of
        // the codes above; *out is freed by the caller.
        int readBody(HTTPClient &http, uint8_t **out, size_t max) {
            *out = nullptr;
            const int declared = http.getSize(); // -1 when the server doesn't say
            if (declared > (int) max) return TOO_BIG;
            const size_t cap = declared > 0 ? declared : max;
            if (!roomFor(cap)) return NO_ROOM;
            uint8_t *buf = (uint8_t *) heap_caps_malloc(cap, MALLOC_CAP_SPIRAM);
            if (!buf) return NO_ROOM;
            WiFiClient *stream = http.getStreamPtr();
            size_t got = 0;
            uint32_t lastData = millis();
            while (got < cap && millis() - lastData < 10000) {
                const int n = stream->read(buf + got, cap - got);
                if (n > 0) {
                    got += n;
                    lastData = millis();
                } else if (!stream->connected() && !stream->available()) {
                    break; // closed: the end of a reply that didn't give its length
                } else {
                    delay(5);
                }
            }
            if (declared <= 0 && got == cap && (stream->available() || stream->connected())) {
                free(buf); // filled max with more still coming
                return TOO_BIG;
            }
            if ((declared > 0 && got != (size_t) declared) || got == 0) {
                free(buf);
                return CUT_SHORT;
            }
            *out = buf;
            return got;
        }

        // Which rendition of a GIF to show: 200 px on its short side, the
        // full one if it fits in MAX_BYTES, else the one with fewer frames.
        bool pick(JsonObjectConst images, Item &item) {
            // Giphy gives sizes as strings.
            const bool wide = String(images["fixed_height"]["width"] | "0").toInt() >= String(images["fixed_height"]["height"] | "0").toInt();
            const char *const choices[] = {wide ? "fixed_height" : "fixed_width", wide ? "fixed_height_downsampled" : "fixed_width_downsampled"};
            for (const char *name : choices) {
                JsonObjectConst r = images[name];
                const size_t bytes = String(r["size"] | "0").toInt();
                const int w = String(r["width"] | "0").toInt(), h = String(r["height"] | "0").toInt();
                const char *url = r["url"];
                if (!url || strlen(url) >= sizeof(item.url) || bytes == 0 || bytes > MAX_BYTES || w <= 0 || h <= 0 || w > 512 || h > 512) continue;
                copyText(item.url, sizeof(item.url), url);
                item.width = w;
                item.height = h;
                item.bytes = bytes;
                return true;
            }
            return false;
        }

        // GETs a Giphy API URL into PSRAM. Returns "" or what went wrong;
        // *body is freed by the caller.
        String call(const String &url, size_t max, int &status, uint8_t **body, int &length) {
            *body = nullptr;
            length = 0;
            String tlsProblem;
            {
                net::HttpsTurn turn;
                net::TlsClient tls; // before http, so it outlives it
                HTTPClient http;
                http.useHTTP10(true); // a plain body, not chunks
                http.setConnectTimeout(8000);
                http.setTimeout(10000);
                if (!net::begin(http, tls, url)) return "couldn't start the request";
                status = http.GET();
                if (status == 200) length = readBody(http, body, max);
                else if (status < 0) tlsProblem = tls.problem();
                http.end();
            }
            if (status == 401 || status == 403) return "Giphy rejected the API key";
            if (status == 429) return "Giphy's rate limit, waiting";
            if (status != 200) return "can't reach Giphy (" + (tlsProblem.length() ? tlsProblem : "HTTP " + String(status)) + ")";
            if (length <= 0) return "Giphy's answer didn't arrive whole";
            return "";
        }

        // Only what's needed of each GIF: a page holds a dozen renditions
        // of each.
        void gifFilter(JsonObject f) {
            f["id"] = true;
            f["title"] = true;
            for (const char *name : {"fixed_height", "fixed_width", "fixed_height_downsampled", "fixed_width_downsampled"}) {
                JsonObject r = f["images"][name].to<JsonObject>();
                for (const char *field : {"url", "width", "height", "size"}) r[field] = true;
            }
        }

        // Adds a GIF to the feed's list, unless no rendition is small enough.
        void add(FeedState &fs, JsonObjectConst g, const char *term) {
            Item item;
            if (!g["id"].is<const char *>() || !pick(g["images"], item)) return; // too big even with fewer frames
            copyText(item.id, sizeof(item.id), g["id"].as<const char *>());
            copyText(item.title, sizeof(item.title), g["title"].as<const char *>());
            copyText(item.term, sizeof(item.term), term);
            // "Cat GIF by Someone": the GIF's name is enough on a screen.
            char *by = strstr(item.title, " GIF");
            if (by && by > item.title) *by = 0;
            fs.items.push_back(item);
        }

        // trendingSearches: Giphy's hot search terms, listed again hourly.
        String listTerms(FeedState &fs, const String &key, int &status) {
            uint8_t *body;
            int length;
            const String problem = call(String(BASE) + "trending/searches?api_key=" + key, MAX_TERMS_BYTES, status, &body, length);
            if (problem.length()) return problem;
            JsonDocument doc(&psram);
            const DeserializationError err = deserializeJson(doc, body, length);
            free(body);
            if (err) return String("Giphy's answer wasn't readable (") + err.c_str() + ")";
            fs.terms.clear();
            fs.terms.reserve(32); // one block, in PSRAM
            for (JsonVariantConst t : doc["data"].as<JsonArrayConst>()) {
                const char *text = t | "";
                if (!*text || fs.terms.size() >= 32) continue;
                Term term;
                copyText(term.text, sizeof(term.text), text);
                fs.terms.push_back(term);
            }
            fs.nextTerm = 0;
            fs.termsAt = millis();
            return fs.terms.empty() ? "Giphy listed no trending searches" : "";
        }

        // Fetches the feed's next GIFs. Returns "" or what went wrong.
        String list(FeedState &fs, const String &key, int &status) {
            const String &kind = fs.feed.kind;
            const bool search = kind == "search", random = kind == "random", terms = kind == "trendingSearches";
            String url = String(BASE) + "gifs/";
            const char *term = "";
            if (random) {
                url += "random?api_key=" + key + "&rating=" + fs.feed.rating;
                if (fs.feed.query.length()) url += "&tag=" + encode(fs.feed.query);
            } else if (terms) {
                if (fs.terms.empty() || millis() - fs.termsAt >= TRENDING_FRESH_MS) {
                    const String problem = listTerms(fs, key, status);
                    if (problem.length()) return problem;
                }
                term = fs.terms[fs.nextTerm++ % fs.terms.size()].text;
                // Twice what's shown: some are too big.
                url += "search?api_key=" + key + "&limit=" + (TERM_GIFS * 2) + "&rating=" + fs.feed.rating + "&bundle=messaging_non_clips&lang=en&q=" + encode(term);
            } else {
                if (!search && (fs.offset >= MAX_TRENDING || (fs.listedAt && millis() - fs.listedAt >= TRENDING_FRESH_MS))) fs.offset = 0;
                if (search && fs.total && fs.offset >= fs.total) fs.offset = 0;
                url += String(search ? "search" : "trending") + "?api_key=" + key + "&limit=" + PAGE + "&offset=" + fs.offset + "&rating=" + fs.feed.rating +
                       "&bundle=messaging_non_clips";
                if (search) url += "&lang=en&q=" + encode(fs.feed.query);
            }

            uint8_t *body;
            int length;
            const String problem = call(url, MAX_LIST_BYTES, status, &body, length);
            if (problem.length()) return problem;

            JsonDocument filter(&psram);
            if (random) gifFilter(filter["data"].to<JsonObject>()); // one GIF, not a list
            else gifFilter(filter["data"][0].to<JsonObject>());
            filter["pagination"] = true;
            JsonDocument doc(&psram);
            const DeserializationError err = deserializeJson(doc, body, length, DeserializationOption::Filter(filter));
            free(body);
            if (err) return String("Giphy's answer wasn't readable (") + err.c_str() + ")";

            fs.items.clear();
            fs.items.reserve(random ? 1 : PAGE); // one block, in PSRAM (see Item)
            fs.next = 0;
            if (random) {
                // A tag with nothing to match answers with an empty list.
                if (doc["data"].is<JsonObjectConst>()) add(fs, doc["data"].as<JsonObjectConst>(), "");
                if (fs.items.empty()) return doc["data"]["id"].is<const char *>() ? "Nothing small enough, trying another" : "No GIFs found";
                return "";
            }
            for (JsonObjectConst g : doc["data"].as<JsonArrayConst>()) {
                if (terms && fs.items.size() >= (size_t) TERM_GIFS) break;
                add(fs, g, term);
            }
            const int count = doc["pagination"]["count"] | 0;
            if (terms) return fs.items.empty() ? String("Nothing small enough for ") + term : "";
            fs.total = doc["pagination"]["total_count"] | 0;
            if (fs.offset == 0) fs.listedAt = millis();
            fs.offset = count > 0 ? fs.offset + count : 0; // none: past the end, start again
            if (fs.items.empty()) return count == 0 && search ? "No GIFs found" : "Nothing small enough in this page";
            return "";
        }

        enum class Shortage : uint8_t { None,
                                        Network,
                                        Memory };

        ClipPtr fetch(const Item &item, String &error, Shortage &shortage) {
            shortage = Shortage::None;
            const size_t canvasBytes = (size_t) item.width * item.height * 2;
            if (!roomFor(item.bytes + canvasBytes)) {
                shortage = Shortage::Memory;
                error = "not enough memory";
                return nullptr;
            }
            uint8_t *data = nullptr;
            int length = 0;
            {
                net::HttpsTurn turn;
                net::TlsClient tls; // before http, so it outlives it
                HTTPClient http;
                http.useHTTP10(true);
                http.setConnectTimeout(8000);
                http.setTimeout(15000);
                if (!net::begin(http, tls, item.url)) {
                    error = "bad GIF URL";
                    return nullptr;
                }
                const int code = http.GET();
                if (code != 200) {
                    const String tlsProblem = code < 0 ? tls.problem() : String();
                    http.end();
                    if (code < 0) shortage = Shortage::Network;
                    error = "download failed (" + (tlsProblem.length() ? tlsProblem : "HTTP " + String(code)) + ")";
                    return nullptr;
                }
                length = readBody(http, &data, MAX_BYTES + 64 * 1024);
                http.end();
            }
            if (length == TOO_BIG) {
                error = "bigger than Giphy said"; // never going to fit: skip it
                return nullptr;
            }
            if (length == NO_ROOM) {
                shortage = Shortage::Memory;
                error = "not enough memory";
                return nullptr;
            }
            if (length <= 0) {
                shortage = Shortage::Network;
                error = "download cut short";
                return nullptr;
            }
            if (length < 6 || memcmp(data, "GIF8", 4) != 0) {
                // Something on the way answered instead of Giphy (a captive
                // portal, a proxy's error page): not this GIF's fault.
                shortage = Shortage::Network;
                error = data[0] == '<' ? "got a web page, not a GIF" : "got something other than a GIF";
                free(data);
                return nullptr;
            }
            auto clip = std::make_shared<Clip>();
            clip->id = item.id;
            clip->title = item.title;
            clip->term = item.term;
            clip->width = item.width;
            clip->height = item.height;
            clip->bytes = length;
            clip->canvas = (uint16_t *) heap_caps_calloc(canvasBytes, 1, MALLOC_CAP_SPIRAM);
            if (!clip->canvas) {
                free(data);
                shortage = Shortage::Memory;
                error = "out of memory";
                return nullptr;
            }
            if (!clip->player.open(data, length, item.width, item.height, error)) return nullptr; // the player frees data
            return clip;
        }
    }

    void begin() { lock = xSemaphoreCreateMutex(); }

    Showing show(int screen, const Feed &feed) {
        Lock l;
        ScreenState &s = screens[screen];
        if (!s.feed.sameFeed(feed)) {
            s.clip.reset(); // a different feed: start afresh
            s.startedAt = 0;
            s.problem = "";
            s.feed = feed; // only when it differs: called on every draw
        }
        s.feed.changeMs = feed.changeMs;
        s.wantedAt = millis() | 1;
        Showing out;
        out.clip = s.clip;
        if (keyMissing) out.message = NO_KEY;
        else if (!s.clip) out.message = s.problem;
        return out;
    }

    void started(int screen, const ClipPtr &clip) {
        Lock l;
        ScreenState &s = screens[screen];
        if (s.clip == clip && !s.startedAt) s.startedAt = millis() | 1;
    }

    bool serve(const String &apiKey) {
        int pickScreen = -1, fi = -1;
        Feed feed;
        {
            Lock l;
            keyMissing = apiKey.isEmpty();
            const uint32_t now = millis();
            bool any = false;
            for (ScreenState &s : screens) {
                if (!inUse(s, now)) s.clip.reset(); // let go of a GIF nobody's showing
                else
                    any = true;
            }
            if (!any || keyMissing) return false;
            if (feeds.size() > 10) feeds.clear(); // feeds nobody uses any more
            for (int i = 0; i < SCREENS && pickScreen < 0; i++) {
                ScreenState &s = screens[i];
                if (!inUse(s, now)) continue;
                // Random makes a call per GIF: kept inside the key's hourly calls.
                const uint32_t changeMs = s.feed.kind == "random" ? max(s.feed.changeMs, RANDOM_MIN_MS) : s.feed.changeMs;
                const bool due = !s.clip || (s.startedAt && now - s.startedAt >= changeMs);
                if (!due) continue;
                int f = -1;
                for (size_t k = 0; k < feeds.size(); k++) {
                    if (feeds[k].feed.sameFeed(s.feed)) f = k;
                }
                if (f < 0) {
                    FeedState fs;
                    fs.feed = s.feed;
                    feeds.push_back(fs);
                    f = feeds.size() - 1;
                }
                // A feed waiting to retry doesn't hold up screens on other feeds.
                if (feeds[f].failedAt && now - feeds[f].failedAt < feeds[f].retryMs) continue;
                pickScreen = i;
                fi = f;
                feed = s.feed;
            }
            if (pickScreen < 0) return false;
        }

        FeedState &fs = feeds[fi];
        if (fs.next >= fs.items.size()) {
            int status = 0;
            const String problem = list(fs, apiKey, status);
            if (problem.length()) {
                fs.failedAt = millis();
                // Asking again soon won't help these, and each ask counts
                // against the key's hourly calls.
                // A trending search or a random pick that was too big: try the
                // next one soon.
                const bool wait = status == 429 || status == 401 || status == 403 || problem == "No GIFs found";
                const bool soon = problem.startsWith("Nothing small enough") && feed.kind != "trending" && feed.kind != "search";
                fs.retryMs = wait ? RATE_LIMITED_MS : soon ? 5000 : RETRY_MS;
                fs.problem = problem;
                logTrouble(fs, problem);
                if (soon) return true; // what's up stays up
                Lock l;
                screens[pickScreen].problem = problem;
                return true;
            }
        }
        fs.failedAt = 0;
        const Item item = fs.items[fs.next++];
        String error;
        Shortage shortage;
        const uint32_t start = millis();
        ClipPtr clip = fetch(item, error, shortage);
        if (!clip && shortage == Shortage::Memory) {
            // Other screens fill PSRAM: keep showing what's up, and try a later
            // (perhaps smaller) GIF in a while.
            fs.failedAt = millis();
            fs.retryMs = RETRY_MS;
            fs.tries = 0;
            logTrouble(fs, "not enough PSRAM for the next GIF");
            return true;
        }
        if (!clip && shortage == Shortage::Network && ++fs.tries < MAX_TRIES) {
            fs.next--; // probably not this GIF's fault: keep it for later
            fs.failedAt = millis();
            fs.retryMs = RETRY_MS;
            logTrouble(fs, error);
            return true;
        }
        fs.tries = 0;
        if (!clip) {
            health::event("Giphy: skipped %s: %s", item.id, error.c_str());
            return true;
        }
        if (fs.trouble.length()) {
            health::event("Giphy %s: working again", nameOf(feed));
            fs.trouble = "";
        }
        Serial.printf("Giphy: screen %d gets %s \"%s\"%s%s (%dx%d, %u KB, %lu ms)\n", pickScreen, clip->id.c_str(), clip->title.c_str(),
                      clip->term.length() ? " for " : "", clip->term.c_str(), clip->width, clip->height, (unsigned) (clip->bytes / 1024),
                      (unsigned long) (millis() - start));
        Lock l;
        ScreenState &s = screens[pickScreen];
        if (s.feed.sameFeed(feed)) {
            s.clip = clip;
            s.startedAt = 0;
            s.problem = "";
        }
        return true;
    }

}
