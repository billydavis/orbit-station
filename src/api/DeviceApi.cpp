#include "DeviceApi.h"
#include "core/BuildStamp.h"
#include "core/CrashDump.h"
#include "core/Health.h"
#include "core/Settings.h"
#include "display/Display.h"
#include "makapix/Makapix.h"
#include "net/Network.h"
#include "orbit/Orbit.h"
#include "orbit/Pictures.h"
#include <ArduinoJson.h>
#include <LittleFS.h>
#include <WiFi.h>
#include <esp_ota_ops.h>
#include <esp_partition.h>
#include <dirent.h>
#include <nvs.h>
#include <sys/stat.h>

namespace api {

    namespace {
        WebServer *server;
        const char *const BUILT = BUILD_STAMP;

        void sendJson(int code, const JsonDocument &doc) {
            String body;
            serializeJson(doc, body);
            server->send(code, "application/json", body);
        }

        void sendError(int code, const String &message) {
            JsonDocument doc;
            doc["error"] = message;
            sendJson(code, doc);
        }

        void handleSystem() {
            const net::Status n = net::status();
            JsonDocument doc;
            doc["hostname"] = String(n.hostname) + ".local";
            doc["ip"] = WiFi.localIP().toString();
            doc["mac"] = WiFi.macAddress();
            doc["ssid"] = WiFi.SSID();
            doc["rssi"] = WiFi.RSSI();
            doc["uptimeSeconds"] = millis() / 1000;
            doc["freeHeap"] = ESP.getFreeHeap();
            doc["minFreeHeap"] = ESP.getMinFreeHeap();
            doc["largestFreeBlock"] = ESP.getMaxAllocHeap(); // HTTPS needs about 17 KB in one piece
            doc["freePsram"] = ESP.getFreePsram();
            doc["minFreePsram"] = ESP.getMinFreePsram();
            doc["largestFreePsramBlock"] = ESP.getMaxAllocPsram();
            doc["firmware"] = "Orbit Station " ORBIT_STATION_VERSION;
            doc["firmwareBuilt"] = BUILT;
            doc["firmwareCommit"] = BUILD_COMMIT;
            doc["firmwareElfSha"] = elfSha();
            // Longest wait for and hold of the screen layout lock since boot.
            const orbit::LockStats l = orbit::lockStatsSinceBoot();
            JsonObject lock = doc["layoutLockMs"].to<JsonObject>();
            lock["renderWaited"] = l.renderWaitUs / 1000.0f;
            lock["renderHeld"] = l.renderHoldUs / 1000.0f;
            lock["apiWaited"] = l.apiWaitUs / 1000.0f;
            lock["apiHeld"] = l.apiHoldUs / 1000.0f;
            doc["widget"] = "OrbIt"; // the only one; kept for info-orbs clients
            health::toJson(doc.as<JsonObject>());
            crashdump::toJson(doc.as<JsonObject>());
            sendJson(200, doc);
        }

        // ---- What's stored ----
        // Names and sizes only, never values: NVS holds the API keys, the
        // Makapix token and the WiFi password, and this page has no login.

        const char *nvsTypeName(nvs_type_t t) {
            switch (t) {
            case NVS_TYPE_U8: return "u8";
            case NVS_TYPE_I8: return "i8";
            case NVS_TYPE_U16: return "u16";
            case NVS_TYPE_I16: return "i16";
            case NVS_TYPE_U32: return "u32";
            case NVS_TYPE_I32: return "i32";
            case NVS_TYPE_U64: return "u64";
            case NVS_TYPE_I64: return "i64";
            case NVS_TYPE_STR: return "string";
            case NVS_TYPE_BLOB: return "blob";
            default: return "?";
            }
        }

        size_t nvsBytes(const nvs_entry_info_t &e) {
            switch (e.type) {
            case NVS_TYPE_U8:
            case NVS_TYPE_I8: return 1;
            case NVS_TYPE_U16:
            case NVS_TYPE_I16: return 2;
            case NVS_TYPE_U32:
            case NVS_TYPE_I32: return 4;
            case NVS_TYPE_U64:
            case NVS_TYPE_I64: return 8;
            default: break;
            }
            nvs_handle_t h;
            if (nvs_open(e.namespace_name, NVS_READONLY, &h) != ESP_OK) return 0;
            size_t len = 0;
            if (e.type == NVS_TYPE_STR) nvs_get_str(h, e.key, nullptr, &len);
            if (e.type == NVS_TYPE_BLOB) nvs_get_blob(h, e.key, nullptr, &len);
            nvs_close(h);
            return len;
        }

        void nvsJson(JsonObject out) {
            nvs_stats_t st;
            if (nvs_get_stats(nullptr, &st) == ESP_OK) {
                out["usedEntries"] = st.used_entries;
                out["freeEntries"] = st.free_entries;
                out["totalEntries"] = st.total_entries;
            }
            JsonObject spaces = out["namespaces"].to<JsonObject>();
            for (nvs_iterator_t it = nvs_entry_find("nvs", nullptr, NVS_TYPE_ANY); it; it = nvs_entry_next(it)) {
                nvs_entry_info_t e;
                nvs_entry_info(it, &e);
                JsonObject key = spaces[String(e.namespace_name)][String(e.key)].to<JsonObject>();
                key["type"] = nvsTypeName(e.type);
                key["bytes"] = nvsBytes(e);
            }
        }

        // Plain readdir and stat: File::openNextFile() opens every file to
        // give its size, which is what makes GET /pictures slow.
        void addFiles(const String &dir, JsonArray out, int depth = 0) {
            DIR *d = opendir(("/littlefs" + dir).c_str());
            if (!d) return;
            while (struct dirent *e = readdir(d)) {
                const String path = (dir == "/" ? "" : dir) + "/" + e->d_name;
                struct stat st;
                if (stat(("/littlefs" + path).c_str(), &st) != 0) continue;
                if (S_ISDIR(st.st_mode)) {
                    if (depth < 3) addFiles(path, out, depth + 1);
                    continue;
                }
                JsonObject o = out.add<JsonObject>();
                o["path"] = path;
                o["bytes"] = st.st_size;
            }
            closedir(d);
        }

        void filesJson(JsonObject out) {
            if (!orbit::mountFiles()) {
                out["error"] = "LittleFS isn't mounted";
                return;
            }
            out["totalBytes"] = LittleFS.totalBytes(); // from the partition, quick
            out["freeBytes"] = pictures::knownFreeBytes();
            const uint32_t start = millis();
            addFiles("/", out["files"].to<JsonArray>());
            out["listMs"] = millis() - start;
        }

        void partitionsJson(JsonArray out) {
            const esp_partition_t *running = esp_ota_get_running_partition();
            const esp_partition_t *boot = esp_ota_get_boot_partition();
            esp_partition_iterator_t it = esp_partition_find(ESP_PARTITION_TYPE_ANY, ESP_PARTITION_SUBTYPE_ANY, nullptr);
            for (; it; it = esp_partition_next(it)) {
                const esp_partition_t *p = esp_partition_get(it);
                JsonObject o = out.add<JsonObject>();
                o["label"] = String(p->label);
                o["type"] = p->type == ESP_PARTITION_TYPE_APP ? "app" : "data";
                o["subtype"] = p->subtype;
                o["offset"] = p->address;
                o["bytes"] = p->size;
                if (p == running) o["running"] = true;
                if (p == boot && p != running) o["nextBoot"] = true; // an update waiting for a restart
            }
            esp_partition_iterator_release(it);
        }

        void handleStorage() {
            JsonDocument doc;
            // Walking the files can take a while on a full file system, as
            // GET /pictures found; the loop watchdog is 5 s.
            health::pause(true);
            nvsJson(doc["nvs"].to<JsonObject>());
            filesJson(doc["files"].to<JsonObject>());
            partitionsJson(doc["partitions"].to<JsonArray>());
            health::pause(false);
            sendJson(200, doc);
        }

        void handleCapabilities() {
            JsonDocument doc;
            doc["firmwareBuilt"] = BUILT;
            doc["screens"] = display::NUM_SCREENS;
            JsonObject orbit = doc["widgets"].to<JsonArray>().add<JsonObject>();
            orbit["name"] = "OrbIt";
            orbit["showing"] = true;
            orbit["api"] = String(orbit::API_BASE) + "/screens";
            orbit::listControls(orbit["controls"].to<JsonArray>());
            sendJson(200, doc);
        }

        void handleGetSettings() {
            JsonDocument doc;
            settings::toJson(doc.to<JsonObject>());
            sendJson(200, doc);
        }

        void handlePostSettings() {
            JsonDocument body;
            if (!server->hasArg("plain") || deserializeJson(body, server->arg("plain")) || !body.is<JsonObject>()) {
                sendError(400, "body must be a JSON object");
                return;
            }
            String error;
            bool saved;
            if (int status = settings::update(body.as<JsonObjectConst>(), error, saved)) {
                sendError(status, error);
                return;
            }
            JsonDocument doc;
            settings::toJson(doc.to<JsonObject>());
            if (!saved) doc["warning"] = "applied, but it could not be saved - it will not survive a reboot";
            sendJson(200, doc);
        }
    }

    void registerRoutes(WebServer &s) {
        server = &s;
        s.on("/api/v1/system", HTTP_GET, handleSystem);
        s.on("/api/v1/capabilities", HTTP_GET, handleCapabilities);
        s.on("/api/v1/settings", HTTP_GET, handleGetSettings);
        s.on("/api/v1/settings", HTTP_POST, handlePostSettings);
        // What's stored: NVS keys, LittleFS files, flash partitions (names and sizes, never values).
        s.on("/api/v1/storage", HTTP_GET, handleStorage);
        // Makapix pairing: state and code; forget erases it (pairs again on next use).
        // Recent events, oldest first: restarts and why, failures, warnings.
        s.on("/api/v1/log", HTTP_GET, [] {
            JsonDocument doc;
            health::logJson(doc["events"].to<JsonArray>());
            sendJson(200, doc);
        });
        s.on("/api/v1/makapix", HTTP_GET, [] {
            JsonDocument doc;
            makapix::statusJson(doc.to<JsonObject>());
            sendJson(200, doc);
        });
        s.on("/api/v1/makapix/forget", HTTP_POST, [] {
            makapix::forget();
            JsonDocument doc;
            doc["forgotten"] = true;
            sendJson(200, doc);
        });
        // The chip's crash dump, raw, and erasing it once read.
        crashdump::registerRoutes(s);
        s.onNotFound([] { sendError(404, "not found: " + server->uri()); });
    }

}
