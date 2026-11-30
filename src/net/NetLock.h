#pragma once

// HTTPS connections take turns: each needs two pieces of internal RAM of about
// 17 KB for its TLS buffers, and two at once (weather and Makapix, say) can
// leave neither enough. Hold this for the whole request.

#include <Arduino.h>

namespace net {

    class HttpsTurn {
    public:
        HttpsTurn();
        ~HttpsTurn();
        // Whether someone has the turn now (so its buffers are in use).
        static bool taken();
    };

}
