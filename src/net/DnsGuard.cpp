// Runs every DNS lookup on lwIP's own thread.
//
// arduino-esp32 2.0.17's WiFiGenericClass::hostByName (behind every
// HTTPClient and WiFiClientSecure connect) calls lwIP's dns_gethostbyname()
// straight from the calling task. lwIP isn't thread-safe there: its DNS timer
// runs on the tcpip thread ("tiT") every second and walks the same table, so
// a lookup filling in an entry while the timer reads it can send on a
// half-made entry. On 2026-12-13 that crashed the board in udp_sendto
// (pcb=0x1) under dns_tmr, with a makapix.club lookup under way on another
// task.
//
// The linker sends every call to dns_gethostbyname from outside lwIP here
// (-Wl,--wrap=dns_gethostbyname in platformio.ini), and this hands it to the
// tcpip thread with tcpip_api_call, which waits for it there. The answer
// callback already runs on that thread, so nothing else changes. lwIP's own
// calls inside dns.c aren't wrapped, and don't need to be.

#include <freertos/FreeRTOS.h>
#include <freertos/task.h>
#include <lwip/dns.h>
#include <lwip/priv/tcpip_priv.h>
#include <lwip/tcpip.h>
#include <string.h>

extern "C" {

err_t __real_dns_gethostbyname(const char *hostname, ip_addr_t *addr, dns_found_callback found, void *callbackArg);

namespace {

    struct Lookup {
        tcpip_api_call_data call; // first: tcpip_api_call hands this pointer back
        const char *hostname;
        ip_addr_t *addr;
        dns_found_callback found;
        void *callbackArg;
        err_t result;
    };

    bool onTcpipThreadAlready() {
        return sys_thread_tcpip(LWIP_CORE_LOCK_QUERY_HOLDER) || strcmp(pcTaskGetName(nullptr), TCPIP_THREAD_NAME) == 0;
    }

    err_t onTcpipThread(tcpip_api_call_data *call) {
        Lookup *lookup = reinterpret_cast<Lookup *>(call);
        lookup->result = __real_dns_gethostbyname(lookup->hostname, lookup->addr, lookup->found, lookup->callbackArg);
        // What tcpip_api_call returns is only whether the call ran; the
        // lookup's own answer (ERR_OK, ERR_INPROGRESS, ...) is in result.
        return ERR_OK;
    }

}

err_t __wrap_dns_gethostbyname(const char *hostname, ip_addr_t *addr, dns_found_callback found, void *callbackArg) {
    // Already on the tcpip thread: waiting for it would wait forever.
    if (onTcpipThreadAlready())
        return __real_dns_gethostbyname(hostname, addr, found, callbackArg);

    Lookup lookup{};
    lookup.hostname = hostname;
    lookup.addr = addr;
    lookup.found = found;
    lookup.callbackArg = callbackArg;
    lookup.result = ERR_VAL;
    const err_t sent = tcpip_api_call(onTcpipThread, &lookup.call);
    return sent == ERR_OK ? lookup.result : sent;
}
}
