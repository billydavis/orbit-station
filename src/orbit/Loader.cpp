#include "Loader.h"

namespace orbit {
    namespace loader {

        namespace {
            struct Job {
                Fn fn;
                void *arg;
                int n;
            };
            QueueHandle_t jobs = nullptr;

            void task(void *) {
                Job job;
                for (;;) {
                    if (xQueueReceive(jobs, &job, portMAX_DELAY) == pdTRUE) job.fn(job.arg, job.n);
                }
            }
        }

        bool post(Fn fn, void *arg, int n) {
            if (!jobs) {
                // Each screen has at most two jobs waiting (a picture and a
                // frame), so 16 is room for all five and then some. Only the
                // render task posts, so this first-time setup can't race.
                jobs = xQueueCreate(16, sizeof(Job));
                // Internal RAM. Decoding a 240x240 picture or GIF frame used at
                // most ~3.4 KB (lossless WebP the most); the picture control
                // logs what's left after each load.
                xTaskCreatePinnedToCore(task, "loader", 12288, nullptr, 1, nullptr, 1);
            }
            const Job job = {fn, arg, n};
            return xQueueSend(jobs, &job, 0) == pdTRUE;
        }

    }
}
