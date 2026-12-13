#include "CrashDump.h"
#include "BuildStamp.h"
#include "Health.h"
#include <esp_core_dump.h>
#include <esp_flash.h>
#include <esp_heap_caps.h>
#include <esp_partition.h>
#include <esp_system.h>

namespace crashdump {

    namespace {
        struct Summary {
            bool present = false;
            bool fromLastRestart = false; // the restart just made was a crash
            size_t address = 0, bytes = 0;
            bool summarized = false; // the fields below were read
            char task[16] = "";
            uint32_t pc = 0;
            uint32_t backtrace[16] = {};
            uint8_t depth = 0;
            bool backtraceCorrupted = false;
            char elfSha[17] = "";
        } dump;

        bool crashReset(esp_reset_reason_t r) {
            return r == ESP_RST_PANIC || r == ESP_RST_INT_WDT || r == ESP_RST_TASK_WDT || r == ESP_RST_WDT;
        }

        String hex(uint32_t v) {
            char s[11];
            snprintf(s, sizeof(s), "0x%08lx", (unsigned long) v);
            return s;
        }
    }

    void begin() {
        size_t address, bytes;
        if (esp_core_dump_image_check() != ESP_OK || esp_core_dump_image_get(&address, &bytes) != ESP_OK)
            return;
        dump.present = true;
        dump.address = address;
        dump.bytes = bytes;
        dump.fromLastRestart = crashReset(esp_reset_reason());

        // About 250 bytes; PSRAM, as internal RAM is the tight one.
        auto *s = (esp_core_dump_summary_t *) heap_caps_malloc(sizeof(esp_core_dump_summary_t), MALLOC_CAP_SPIRAM);
        if (s && esp_core_dump_get_summary(s) == ESP_OK) {
            dump.summarized = true;
            strlcpy(dump.task, s->exc_task, sizeof(dump.task));
            dump.pc = s->exc_pc;
            dump.depth = s->exc_bt_info.depth > 16 ? 16 : s->exc_bt_info.depth;
            memcpy(dump.backtrace, s->exc_bt_info.bt, dump.depth * sizeof(uint32_t));
            dump.backtraceCorrupted = s->exc_bt_info.corrupted;
            strlcpy(dump.elfSha, (const char *) s->app_elf_sha256, sizeof(dump.elfSha));
        }
        heap_caps_free(s);

        // Short enough for a log line; the backtrace is in /api/v1/system.
        const char *when = dump.fromLastRestart ? "Crash dump saved" : "Crash dump from an earlier crash";
        if (dump.summarized) {
            health::event("%s: task %s at 0x%08lx%s", when, dump.task, (unsigned long) dump.pc,
                          strcmp(dump.elfSha, elfSha()) == 0 ? "" : ", other firmware");
        } else {
            health::event("%s (%u bytes)", when, (unsigned) dump.bytes);
        }
    }

    void toJson(JsonObject out) {
        if (!dump.present)
            return;
        JsonObject d = out["crashDump"].to<JsonObject>();
        d["bytes"] = dump.bytes;
        d["fromLastRestart"] = dump.fromLastRestart;
        if (!dump.summarized)
            return;
        d["task"] = dump.task;
        d["pc"] = hex(dump.pc);
        JsonArray bt = d["backtrace"].to<JsonArray>();
        for (int i = 0; i < dump.depth; i++)
            bt.add(hex(dump.backtrace[i]));
        if (dump.backtraceCorrupted)
            d["backtraceCorrupted"] = true;
        d["elfSha"] = dump.elfSha;
        d["matchesFirmware"] = strcmp(dump.elfSha, elfSha()) == 0;
    }

    void registerRoutes(WebServer &server) {
        // The raw dump, as esp-coredump's --core-format raw reads it.
        server.on("/api/v1/crashdump", HTTP_GET, [&server] {
            if (!dump.present) {
                server.send(404, "application/json", "{\"error\":\"no crash dump\"}");
                return;
            }
            constexpr size_t CHUNK = 4096;
            auto *buf = (uint8_t *) heap_caps_malloc(CHUNK, MALLOC_CAP_SPIRAM);
            if (!buf) {
                server.send(503, "application/json", "{\"error\":\"out of memory\"}");
                return;
            }
            server.sendHeader("Content-Disposition", "attachment; filename=\"coredump.bin\"");
            server.setContentLength(dump.bytes);
            server.send(200, "application/octet-stream", "");
            for (size_t done = 0; done < dump.bytes;) {
                const size_t n = dump.bytes - done < CHUNK ? dump.bytes - done : CHUNK;
                if (esp_flash_read(nullptr, buf, dump.address + done, n) != ESP_OK)
                    break;
                server.sendContent((const char *) buf, n);
                done += n;
            }
            heap_caps_free(buf);
        });

        server.on("/api/v1/crashdump", HTTP_DELETE, [&server] {
            const bool had = dump.present;
            if (had && esp_core_dump_image_erase() != ESP_OK) {
                server.send(500, "application/json", "{\"error\":\"could not erase it\"}");
                return;
            }
            dump = Summary();
            if (had)
                health::event("Crash dump erased");
            server.send(had ? 200 : 404, "application/json", had ? "{\"erased\":true}" : "{\"error\":\"no crash dump\"}");
        });
    }

}
