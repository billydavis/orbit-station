#pragma once

// The loader: one task on core 1 that decodes pictures and animation frames
// for controls (picture, giphy), so the render task on core 0 only copies
// finished pictures and never waits on a decoder.
//
// Jobs run one at a time, in the order they were posted. A job carries a
// plain function, a pointer and a number, so posting one allocates nothing
// (an animation posts a job for every frame). Whatever arg points to must
// outlive the job.

#include <Arduino.h>

namespace orbit {
    namespace loader {

        using Fn = void (*)(void *arg, int n);

        // Queues fn(arg, n). false if the queue is full: ask again later.
        bool post(Fn fn, void *arg, int n);

    }
}
