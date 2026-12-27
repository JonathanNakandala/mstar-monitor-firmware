/* Hook "value": the number on the "Value:" row (and in the status reply) is the input refresh rate in 0.1 Hz, worked
 * out from the port record. The log keeps the mastering peak and MaxCLL of the HDR record. Edit, send, look. */
#include "guest.h"

PATCH(uint32_t tick, uint32_t previous) {
    uint32_t ok = 0;
    const uint32_t period = host_peek(PEEK_LINE_PERIOD, &ok), total = host_peek(PEEK_TOTAL_LINES, &ok);
    (void)tick;
    if (previous == 0) { /* once, when the program starts */
        host_log(host_peek(PEEK_MASTERING, &ok));
        host_log(host_peek(PEEK_MAXCLL, &ok));
    }
    return period && total ? 120000000u / (period * total) : 1u;
}
