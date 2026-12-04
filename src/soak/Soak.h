#pragma once

// The soak test build (env:s3-soak, ORBIT_SOAK): records internal RAM over
// days and who holds it. None of it is in the normal firmware.
//
// - A sample a minute for 48 hours, in PSRAM, each taken with no HTTPS
//   connection open so they compare fairly.
// - Every internal allocation still held: size, when, which task, and the
//   call stack that made it (the linker wraps the heap's own functions, so
//   WiFi, TLS and the libraries are seen too).
// - When the largest free block gets smaller and stays so, what now sits
//   where it was.
// - A summary in RTC memory that survives a restart (not a power cut).
//
// GET /api/v1/soak, /soak/samples, /soak/sites, /soak/blocks;
// scripts/soak_report.py fetches and decodes them.

#ifdef ORBIT_SOAK

#include <WebServer.h>

namespace soak {

    void begin(); // early in setup: tracing starts here
    void loop();  // from the Arduino loop
    void registerRoutes(WebServer &server);
    void beforeRestart(); // the board is about to restart itself: keep who held what

}

#endif
