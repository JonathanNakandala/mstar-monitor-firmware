/* The receiver's state in the live build: what devload/frame.c needs, and the transfer. Included by devload.h. */
#include "live.h"

struct dl {
    uint32_t state, received; /* received: data bytes accepted since BEGIN, for the screen and the status */
    uint32_t held_since, holding, last_command, armed_at, released;
    uint32_t expected_crc, commits;
};
