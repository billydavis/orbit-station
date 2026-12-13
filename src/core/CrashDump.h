#pragma once

// The crash dump the chip writes to the coredump partition when it crashes.
// It stays there until erased, so this says at boot when one is waiting:
// which task crashed, where, and whether it's from the restart just made.
//
// GET /api/v1/crashdump sends the raw dump (decode it with esp-coredump and
// the build's ELF from builds/, matched by elfSha), so reading it needs no
// USB cable. DELETE /api/v1/crashdump erases it once read.

#include <ArduinoJson.h>
#include <WebServer.h>

namespace crashdump {

    // Reads the dump's summary and logs it. Call after health::begin().
    void begin();

    // Adds "crashDump" to /api/v1/system when one is waiting.
    void toJson(JsonObject out);

    void registerRoutes(WebServer &server);

}
