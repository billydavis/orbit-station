#ifdef ORBIT_SOAK

#include "Soak.h"
#include "core/BuildStamp.h"
#include "core/Health.h"
#include "makapix/Makapix.h"
#include "net/NetLock.h"
#include <ArduinoJson.h>
#include <algorithm>
#include <esp_debug_helpers.h>
#include <esp_heap_caps.h>
#include <esp_spi_flash.h>
#include <esp_system.h>
#include <soc/soc_memory_layout.h>
#include <vector>

namespace soak {

    namespace {
        constexpr uint32_t INTERNAL = MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT;
        constexpr int DEPTH = 8; // call stack kept per allocation
        constexpr int SKIP = 2;  // the tracer's own frames

        // ---- The tracer ----
        struct Entry {
            void *ptr;
            uint32_t size, at; // at: millis()
            uint32_t pc[DEPTH];
            char task[8];
            uint16_t next; // in its bucket, or in the free list
        };
        constexpr uint16_t ENTRIES = 6144, BUCKETS = 2048, NONE = 0xFFFF;
        Entry *table = nullptr; // both in PSRAM
        uint16_t *buckets = nullptr;
        uint16_t freeList = NONE;
        volatile bool tracing = false;
        volatile uint32_t live = 0, missed = 0;
        portMUX_TYPE mux = portMUX_INITIALIZER_UNLOCKED;

        inline __attribute__((always_inline)) uint32_t bucketOf(const void *p) { return (((uint32_t) p >> 2) * 2654435761u) >> 21; } // 11 bits

        // PSRAM can't be touched while a flash write has the cache off.
        inline __attribute__((always_inline)) bool usable(const void *p) {
            return tracing && p && esp_ptr_internal(p) && spi_flash_cache_enabled() && !xPortInIsrContext();
        }

        void IRAM_ATTR added(void *p, uint32_t size) {
            if (!usable(p)) return;
            uint32_t pc[DEPTH] = {};
            esp_backtrace_frame_t f = {};
            esp_backtrace_get_start(&f.pc, &f.sp, &f.next_pc);
            for (int i = 0; i < SKIP + DEPTH; i++) {
                // A return address: its top bits are the window size, and it
                // points past the call.
                if (i >= SKIP) pc[i - SKIP] = ((f.pc & 0x3FFFFFFF) | 0x40000000) - 3;
                if (!f.next_pc || !esp_backtrace_get_next_frame(&f)) break;
            }
            const char *name = xTaskGetSchedulerState() == taskSCHEDULER_NOT_STARTED ? "boot" : pcTaskGetName(nullptr);
            const uint32_t now = millis();
            portENTER_CRITICAL(&mux);
            if (freeList == NONE) {
                missed++;
            } else {
                const uint16_t i = freeList;
                Entry &e = table[i];
                freeList = e.next;
                e.ptr = p;
                e.size = size;
                e.at = now;
                for (int k = 0; k < DEPTH; k++) e.pc[k] = pc[k];
                for (int k = 0; k < 8; k++) {
                    e.task[k] = k < 7 ? *name : 0;
                    if (*name) name++;
                }
                const uint32_t b = bucketOf(p);
                e.next = buckets[b];
                buckets[b] = i;
                live++;
            }
            portEXIT_CRITICAL(&mux);
        }

        void IRAM_ATTR removed(void *p) {
            if (!usable(p)) return;
            portENTER_CRITICAL(&mux);
            uint16_t *link = &buckets[bucketOf(p)];
            while (*link != NONE) {
                const uint16_t i = *link;
                if (table[i].ptr == p) {
                    *link = table[i].next;
                    table[i].ptr = nullptr;
                    table[i].next = freeList;
                    freeList = i;
                    live--;
                    break;
                }
                link = &table[i].next;
            }
            portEXIT_CRITICAL(&mux);
        }

        // The live allocations, copied a piece at a time so interrupts are
        // never off for long. Vectors this big are in PSRAM.
        std::vector<Entry> copyLive() {
            std::vector<Entry> out;
            out.reserve(ENTRIES); // never allocates while the lock is held
            for (int at = 0; at < ENTRIES; at += 64) {
                portENTER_CRITICAL(&mux);
                for (int i = at; i < std::min<int>(at + 64, ENTRIES); i++) {
                    if (table[i].ptr) out.push_back(table[i]);
                }
                portEXIT_CRITICAL(&mux);
            }
            return out;
        }

        // ---- Samples ----
        struct Sample {
            uint32_t uptime, free, largest, minFree, lowLargest, psram, live, art;
        };
        constexpr int SAMPLES = 48 * 60;
        constexpr uint32_t SAMPLE_MS = 60000;
        Sample *samples = nullptr; // PSRAM
        int sampleNext = 0, sampleCount = 0;
        uint32_t sampleTotal = 0, lastSample = 0, lowLargest = UINT32_MAX;

        // ---- Steps: the largest block got smaller and stayed so ----
        constexpr int STEP_ITEMS = 12, STEPS = 24;
        struct Step {
            uint32_t uptime, from, to, start;
            int items;
            Entry item[STEP_ITEMS];
        };
        Step *steps = nullptr; // PSRAM; the first ones are kept
        int stepCount = 0;
        constexpr uint32_t STEP_BYTES = 1500;
        uint32_t refStart = 0, refSize = 0; // the block last known to be free
        int lowerFor = 0;                   // samples in a row it's been smaller

        // ---- What survives a restart ----
        constexpr uint32_t MAGIC = 0x534F414B; // "SOAK"
        constexpr int KEPT = 96, KEPT_STEPS = 4, KEPT_ITEMS = 4, KEPT_SITES = 6, KEPT_PCS = 6;
        struct KeptItem {
            uint32_t count, size;
            char task[8];
            uint32_t pc[KEPT_PCS];
        };
        struct Kept {
            uint32_t magic;
            char sha[17];
            uint32_t nextAt, count, stepsSeen;
            struct {
                uint32_t uptime, free, largest;
            } sample[KEPT];
            struct {
                uint32_t uptime, from, to;
                KeptItem item[KEPT_ITEMS];
            } step[KEPT_STEPS];
            KeptItem site[KEPT_SITES];
        };
        RTC_NOINIT_ATTR Kept kept;
        Kept *previous = nullptr; // from before the restart

        // Where the largest free block starts, by taking it for a moment.
        uint32_t startOfLargest(uint32_t largest) {
            for (int i = 0; i < 8; i++) {
                const uint32_t less = i * 512;
                if (largest <= less + 4096) break;
                void *p = heap_caps_malloc(largest - less, INTERNAL);
                if (!p) continue;
                heap_caps_free(p);
                return (uint32_t) p;
            }
            return 0;
        }

        void keepItem(KeptItem &k, const Entry &e, uint32_t count, uint32_t size) {
            k.count = count;
            k.size = size;
            memcpy(k.task, e.task, sizeof(k.task));
            memcpy(k.pc, e.pc, sizeof(k.pc));
        }

        void recordStep(uint32_t uptime, uint32_t to) {
            std::vector<Entry> in;
            in.reserve(256);
            for (const Entry &e : copyLive()) {
                const uint32_t p = (uint32_t) e.ptr;
                if (p < refStart + refSize && p + e.size > refStart) in.push_back(e);
            }
            // The oldest are what pins it: what's passing through is young.
            std::sort(in.begin(), in.end(), [](const Entry &a, const Entry &b) { return (int32_t) (a.at - b.at) < 0; });
            if (stepCount < STEPS) {
                Step &s = steps[stepCount++];
                s.uptime = uptime;
                s.from = refSize;
                s.to = to;
                s.start = refStart;
                s.items = std::min<int>(in.size(), STEP_ITEMS);
                for (int i = 0; i < s.items; i++) s.item[i] = in[i];
            }
            auto &k = kept.step[kept.stepsSeen++ % KEPT_STEPS];
            memset(&k, 0, sizeof(k));
            k.uptime = uptime;
            k.from = refSize;
            k.to = to;
            for (int i = 0; i < KEPT_ITEMS && i < (int) in.size(); i++) keepItem(k.item[i], in[i], 1, in[i].size);
            health::event("Soak: largest block %u -> %u, %u allocations in the old one", (unsigned) refSize, (unsigned) to,
                          (unsigned) in.size());
        }

        void sample() {
            const uint32_t largest = heap_caps_get_largest_free_block(INTERNAL);
            Sample &s = samples[sampleNext];
            s.uptime = millis() / 1000;
            s.free = heap_caps_get_free_size(INTERNAL);
            s.largest = largest;
            s.minFree = heap_caps_get_minimum_free_size(INTERNAL);
            s.lowLargest = lowLargest;
            s.psram = heap_caps_get_free_size(MALLOC_CAP_SPIRAM);
            s.live = live;
            s.art = makapix::artShown();
            sampleNext = (sampleNext + 1) % SAMPLES;
            if (sampleCount < SAMPLES) sampleCount++;
            if (sampleTotal++ % 15 == 0) {
                auto &k = kept.sample[kept.nextAt++ % KEPT];
                k.uptime = s.uptime;
                k.free = s.free;
                k.largest = s.largest;
                if (kept.count < KEPT) kept.count++;
            }
            lowLargest = UINT32_MAX; // the lowest since this sample

            if (s.uptime < 120) return; // still starting up
            if (!refStart || largest > refSize) {
                refSize = largest;
                refStart = startOfLargest(largest);
                lowerFor = 0;
            } else if (largest + STEP_BYTES < refSize) {
                if (++lowerFor >= 2) { // not just something passing through
                    recordStep(s.uptime, largest);
                    refSize = largest;
                    refStart = startOfLargest(largest);
                    lowerFor = 0;
                }
            } else {
                lowerFor = 0;
            }
        }

        // ---- The API ----
        WebServer *server;

        // Lines of text, sent a few KB at a time (they can run to 300 KB).
        struct Lines {
            String buf;
            Lines() {
                health::pause(true); // a slow reader mustn't trip the watchdog
                server->setContentLength(CONTENT_LENGTH_UNKNOWN);
                server->send(200, "text/plain", "");
                buf.reserve(4400);
            }
            ~Lines() {
                if (buf.length()) server->sendContent(buf);
                server->sendContent("");
                health::pause(false);
            }
            void add(const char *fmt, ...) __attribute__((format(printf, 2, 3))) {
                char line[200];
                va_list args;
                va_start(args, fmt);
                vsnprintf(line, sizeof(line), fmt, args);
                va_end(args);
                buf += line;
                if (buf.length() > 4096) {
                    server->sendContent(buf);
                    buf = "";
                }
            }
            void stack(const uint32_t *pc, int n) {
                for (int i = 0; i < n && pc[i]; i++) add(" 0x%08x", (unsigned) pc[i]);
                add("\n");
            }
        };

        void itemJson(JsonObject o, const char *task, uint32_t count, uint32_t size, const uint32_t *pc, int n) {
            o["task"] = String(task);
            o["count"] = count;
            o["size"] = size;
            JsonArray a = o["stack"].to<JsonArray>();
            for (int i = 0; i < n && pc[i]; i++) a.add(pc[i]);
        }

        void handleStatus() {
            JsonDocument doc;
            doc["elfSha"] = elfSha();
            doc["uptimeSeconds"] = millis() / 1000;
            doc["samples"] = sampleCount;
            doc["traced"] = (uint32_t) live;
            doc["missed"] = (uint32_t) missed;
            JsonArray out = doc["steps"].to<JsonArray>();
            for (int i = 0; i < stepCount; i++) {
                const Step &s = steps[i];
                JsonObject o = out.add<JsonObject>();
                o["uptime"] = s.uptime;
                o["from"] = s.from;
                o["to"] = s.to;
                o["blockStart"] = s.start;
                JsonArray items = o["items"].to<JsonArray>();
                for (int k = 0; k < s.items; k++) {
                    const Entry &e = s.item[k];
                    JsonObject it = items.add<JsonObject>();
                    itemJson(it, e.task, 1, e.size, e.pc, DEPTH);
                    it["address"] = (uint32_t) e.ptr;
                    it["allocatedAt"] = e.at / 1000;
                }
            }
            if (previous) {
                JsonObject p = doc["beforeRestart"].to<JsonObject>();
                JsonArray ss = p["samples"].to<JsonArray>();
                for (uint32_t i = 0; i < previous->count; i++) {
                    const auto &s = previous->sample[(previous->nextAt - previous->count + i) % KEPT];
                    JsonArray a = ss.add<JsonArray>();
                    a.add(s.uptime);
                    a.add(s.free);
                    a.add(s.largest);
                }
                JsonArray st = p["steps"].to<JsonArray>();
                const uint32_t n = std::min<uint32_t>(previous->stepsSeen, KEPT_STEPS);
                for (uint32_t i = 0; i < n; i++) {
                    const auto &s = previous->step[(previous->stepsSeen - n + i) % KEPT_STEPS];
                    JsonObject o = st.add<JsonObject>();
                    o["uptime"] = s.uptime;
                    o["from"] = s.from;
                    o["to"] = s.to;
                    JsonArray items = o["items"].to<JsonArray>();
                    for (const KeptItem &k : s.item) {
                        if (k.size) itemJson(items.add<JsonObject>(), k.task, k.count, k.size, k.pc, KEPT_PCS);
                    }
                }
                JsonArray sites = p["sites"].to<JsonArray>();
                for (const KeptItem &k : previous->site) {
                    if (k.size) itemJson(sites.add<JsonObject>(), k.task, k.count, k.size, k.pc, KEPT_PCS);
                }
            }
            String body;
            serializeJson(doc, body);
            server->send(200, "application/json", body);
        }

        void handleSamples() {
            Lines out;
            out.add("uptime free largest minFree lowLargest psram allocations art\n");
            for (int i = 0; i < sampleCount; i++) {
                const Sample &s = samples[(sampleNext - sampleCount + i + SAMPLES) % SAMPLES];
                out.add("%u %u %u %u %d %u %u %u\n", (unsigned) s.uptime, (unsigned) s.free, (unsigned) s.largest, (unsigned) s.minFree,
                        (int) s.lowLargest, (unsigned) s.psram, (unsigned) s.live, (unsigned) s.art);
            }
        }

        struct Site {
            Entry first;
            uint32_t count, bytes, oldest, newest; // millis()
        };

        // Live allocations grouped by call stack, most bytes first.
        std::vector<Site> sites() {
            std::vector<Entry> all = copyLive();
            auto order = [](const Entry &a, const Entry &b) { return memcmp(a.pc, b.pc, sizeof(a.pc)); };
            std::sort(all.begin(), all.end(), [&](const Entry &a, const Entry &b) { return order(a, b) < 0; });
            std::vector<Site> out;
            out.reserve(256);
            for (const Entry &e : all) {
                if (out.empty() || order(out.back().first, e) != 0) out.push_back({e, 0, 0, e.at, e.at});
                Site &s = out.back();
                s.count++;
                s.bytes += e.size;
                if ((int32_t) (e.at - s.oldest) < 0) s.oldest = e.at;
                if ((int32_t) (e.at - s.newest) > 0) s.newest = e.at;
            }
            std::sort(out.begin(), out.end(), [](const Site &a, const Site &b) { return a.bytes > b.bytes; });
            return out;
        }

        void handleSites() {
            const std::vector<Site> all = sites();
            Lines out;
            out.add("count bytes oldest newest task stack\n"); // oldest and newest: uptime in seconds
            for (const Site &s : all) {
                out.add("%u %u %u %u %s", (unsigned) s.count, (unsigned) s.bytes, (unsigned) (s.oldest / 1000),
                        (unsigned) (s.newest / 1000), s.first.task);
                out.stack(s.first.pc, DEPTH);
            }
        }

        void handleBlocks() {
            std::vector<Entry> all = copyLive();
            std::sort(all.begin(), all.end(), [](const Entry &a, const Entry &b) { return a.ptr < b.ptr; });
            Lines out;
            out.add("address size allocatedAt task stack\n");
            for (const Entry &e : all) {
                out.add("0x%08x %u %u %s", (unsigned) (uint32_t) e.ptr, (unsigned) e.size, (unsigned) (e.at / 1000), e.task);
                out.stack(e.pc, DEPTH);
            }
        }
    }

    void begin() {
        samples = (Sample *) heap_caps_calloc(SAMPLES, sizeof(Sample), MALLOC_CAP_SPIRAM);
        steps = (Step *) heap_caps_calloc(STEPS, sizeof(Step), MALLOC_CAP_SPIRAM);
        table = (Entry *) heap_caps_calloc(ENTRIES, sizeof(Entry), MALLOC_CAP_SPIRAM);
        buckets = (uint16_t *) heap_caps_malloc(BUCKETS * sizeof(uint16_t), MALLOC_CAP_SPIRAM);
        if (!samples || !steps || !table || !buckets) {
            table = nullptr;
            health::event("Soak: no memory, not recording");
            return;
        }
        for (int i = 0; i < BUCKETS; i++) buckets[i] = NONE;
        for (int i = 0; i < ENTRIES; i++) table[i].next = i + 1 < ENTRIES ? i + 1 : NONE;
        freeList = 0;

        // From before the restart, if it was this same firmware.
        if (kept.magic == MAGIC && esp_reset_reason() != ESP_RST_POWERON && strncmp(kept.sha, elfSha(), sizeof(kept.sha)) == 0 &&
            kept.count <= KEPT) {
            previous = (Kept *) heap_caps_malloc(sizeof(Kept), MALLOC_CAP_SPIRAM);
            if (previous) memcpy(previous, &kept, sizeof(Kept));
        }
        memset(&kept, 0, sizeof(kept));
        kept.magic = MAGIC;
        strlcpy(kept.sha, elfSha(), sizeof(kept.sha));
        tracing = true;
        health::event("Soak: recording%s", previous ? ", with the record from before the restart" : "");
    }

    void loop() {
        if (!table) return;
        lowLargest = std::min<uint32_t>(lowLargest, heap_caps_get_largest_free_block(INTERNAL));
        if (millis() - lastSample < SAMPLE_MS || net::HttpsTurn::taken()) return;
        lastSample = millis();
        sample();
    }

    void beforeRestart() {
        if (!table) return;
        const std::vector<Site> all = sites();
        for (int i = 0; i < KEPT_SITES && i < (int) all.size(); i++) keepItem(kept.site[i], all[i].first, all[i].count, all[i].bytes);
    }

    void registerRoutes(WebServer &s) {
        server = &s;
        if (!table) return;
        s.on("/api/v1/soak", HTTP_GET, handleStatus);
        s.on("/api/v1/soak/samples", HTTP_GET, handleSamples);
        s.on("/api/v1/soak/sites", HTTP_GET, handleSites);
        s.on("/api/v1/soak/blocks", HTTP_GET, handleBlocks);
    }

}

// The linker sends the heap's own calls here (-Wl,--wrap in env:s3-soak).
extern "C" {
void *__real_multi_heap_malloc(void *heap, size_t size);
void __real_multi_heap_free(void *heap, void *p);
void *__real_multi_heap_realloc(void *heap, void *p, size_t size);

void *IRAM_ATTR __wrap_multi_heap_malloc(void *heap, size_t size) {
    void *p = __real_multi_heap_malloc(heap, size);
    soak::added(p, size);
    return p;
}

void IRAM_ATTR __wrap_multi_heap_free(void *heap, void *p) {
    soak::removed(p);
    __real_multi_heap_free(heap, p);
}

void *IRAM_ATTR __wrap_multi_heap_realloc(void *heap, void *p, size_t size) {
    // Off the books first: once it's moved, another task may get the old place.
    if (p) soak::removed(p);
    void *q = __real_multi_heap_realloc(heap, p, size);
    if (q) soak::added(q, size);
    else if (p && size) soak::added(p, heap_caps_get_allocated_size(p)); // it stayed as it was
    return q;
}
}

#endif
