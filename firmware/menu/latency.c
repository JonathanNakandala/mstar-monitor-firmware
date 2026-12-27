/* "Low latency": frame sync mode 9 where stock would use mode 5, and nowhere else. The
 * frame buffer byte, scaling and picture settings stay stock. Off after every start, not saved, experimental: it may
 * save nothing.
 *
 * The gate: stock's own answer is 5 (its window byte: 59.7-60.4 Hz, 1080p/2160p/4320p, one window; no FreeSync), a
 * progressive picture, and an output frame no longer than stock's: input vtotal x 2160 / input height within
 * 2200..2224 lines. That keeps CTA timing (HDMI consoles, 2250 lines, 540 MHz) out.
 *
 * Two places: the selector's call of the mode routine (a source arriving gets 9 at once), and each main loop pass, which
 * applies a change of the setting and leaves mode 9 when the gate no longer holds. */
#include "menu.h"

#define PIPES 0x00487c90u /* stride 0x7c; +0xd the sync mode, +0x10 the window group, +0x1d the port */
#define MAIN_PIPE 1u      /* the mode routine touches the sync hardware for this one only */
#define GROUPS 0x004ed96cu /* stride 0xa0; +0x34: stock's 60 Hz standard picture test */
#define SOURCES 0x003bef14u /* port records, stride 0x60 */
#define MODE_NORMAL 5u
#define MODE_FREE 0u
#define MODE_LOW 9u
#define OUTPUT_ACTIVE 2160u
#define TOTAL_MIN 2200u
#define TOTAL_MAX 2224u
/* The refresh from the port record's counts (12 MHz line period, total lines), 0.1 Hz. Stock's own test of 59.7-60.4 Hz
 * is the one that counts; this one allows for the whole counts and catches a source that changed under mode 9. */
#define RATE_MIN 594u
#define RATE_MAX 607u

#define BYTE(at) (*(volatile const uint8_t *)(at))
#define HALF(at) (*(volatile const uint16_t *)(at))
#define WORD(at) (*(volatile const uint32_t *)(at))

extern uint32_t fw_sync_mode(uint32_t mode, uint32_t pipe);
extern uint32_t fw_freesync_active(uint32_t port_id);

uint32_t lag_on;
static uint32_t used; /* the setting was On since the start: before that the sync mode is none of our business */

/* The source of `pipe` is one stock would sync in mode 5. */
static uint32_t stock_standard(uint32_t pipe) {
    const uint32_t record = PIPES + 0x7cu * pipe, group = BYTE(record + 0x10), port = BYTE(record + 0x1d);
    if (port > 3 || group > 1)
        return 0;
    const uint32_t source = SOURCES + 0x60u * port;
    /* state 4: classified; bits 2, 3, 5 of the flags: fault or a mode the firmware refuses */
    return WORD(source + 8) == 4 && !(BYTE(source + 0x1c) & 0x2cu) && BYTE(GROUPS + 0xa0u * group + 0x34) &&
           !fw_freesync_active(WORD(source));
}

static uint32_t qualifies(uint32_t pipe) {
    if (pipe != MAIN_PIPE || !stock_standard(pipe))
        return 0;
    const uint32_t port = BYTE(PIPES + 0x7cu * pipe + 0x1d), source = SOURCES + 0x60u * port;
    const uint32_t period = HALF(source + 0x1e), total = HALF(source + 0x20);
    uint32_t width, height, interlaced;
    source_size(source, &width, &height, &interlaced);
    if (interlaced || !height || !period || !total)
        return 0;
    const uint32_t rate = 120000000u / (period * total);
    return rate >= RATE_MIN && rate <= RATE_MAX && total * OUTPUT_ACTIVE >= TOTAL_MIN * height &&
           total * OUTPUT_ACTIVE <= TOTAL_MAX * height;
}

/* In place of the selector's call of the mode routine. */
uint32_t block_sync_mode(uint32_t mode, uint32_t pipe) {
    if (live() && lag_on && mode == MODE_NORMAL && qualifies(pipe))
        mode = MODE_LOW;
    return fw_sync_mode(mode, pipe);
}

uint32_t lag_engaged(void) { return BYTE(PIPES + 0x7cu * MAIN_PIPE + 0xd) == MODE_LOW; }

void lag_tick(void) {
    if (!used)
        return;
    const uint32_t mode = BYTE(PIPES + 0x7cu * MAIN_PIPE + 0xd), wanted = lag_on && live() && qualifies(MAIN_PIPE);
    if (mode == MODE_LOW && !wanted) /* back to what stock would choose; free-running if it would not choose 5 */
        fw_sync_mode(stock_standard(MAIN_PIPE) ? MODE_NORMAL : MODE_FREE, MAIN_PIPE);
    else if (mode == MODE_NORMAL && wanted)
        fw_sync_mode(MODE_LOW, MAIN_PIPE);
}

void lag_set(uint32_t on) {
    if (on) {
        hooks_install(G_DDC | G_LAG);
        used = 1;
    }
    lag_on = on;
    lag_tick();
}
