/* Refuses control messages (DDC/CI) that are too short or out of range, and caps the factory backlight level
 * (CC D0 01 xx). Dell UP2718Q. README.md has the table of what changes.
 *
 * The port buffer holds what the receiver stored: the length byte (0x80 | n), then n bytes of payload (byte 1 is the message
 * type), then the checksum. The 0x80 flag and the checksum are not judged. The receiver
 * itself only hands over a frame whose byte count fits the length byte (one short is also let through), and never looks at
 * the checksum. */
#include <stdint.h>
#include "stock_up2718q.h"

#define PORT_BUFFER 0x4878e2u
#define PORT_BUFFER_BYTES 0x40u

extern uint32_t orig_ddc_ci_command_dispatch(uint32_t port);
extern uint32_t orig_dell_cal_subcode_dispatch(uint32_t type, uint32_t port);

/* The largest CC D0 01 level whose duty (level * 16) does not exceed the stock zone cap 1600. */
#define D0_LEVEL_MAX 0x64u

static volatile uint8_t *frame_of(uint32_t port) {
    return (volatile uint8_t *)(uintptr_t)(PORT_BUFFER + port * PORT_BUFFER_BYTES);
}

/* The maximum that stock reports to Get VCP for each continuous control where a Set above it ends up as some other value
 * (low byte only, 0, or the minimum), and 2 for 0x0C, whose larger values stock does not handle (stock reports 255).
 * 0xffff means "not judged". */
static uint32_t set_max(uint32_t code) {
    if (code == 0x10 || code == 0x12 || code == 0x16 || code == 0x18 || code == 0x1a)
        return 100u; /* brightness, contrast, red, green, blue gain */
    if (code == 0x6c || code == 0x6e || code == 0x70)
        return 255u; /* red, green, blue black level */
    if (code == 0x0c)
        return 2u; /* colour temperature request: above 2 stock programs gains and offsets from unwritten stack locals */
    return 0xffffu;
}

/* The declared length each request needs so that its handler reads only bytes of this message (byte 0 of the buffer is the
 * length byte, so "n" means the handler reads up to byte n). Only operands read from the handlers' code are listed; a
 * sub-code that is not listed only has to be there. CC A3 takes no operand (it saves), so a bare one is left alone. */
static uint32_t need_vendor_f(uint32_t type, uint32_t sub, const volatile uint8_t *f) {
    if (sub == 0x30 || sub == 0x32)
        return type == 0xf0 ? 6u + f[4] : 6u; /* channel, count, offset; a write also carries `count` bytes */
    if (sub == 0x40)
        return type == 0xf0 ? 8u : 3u; /* record number; a write also day, month, year, hour, minute */
    if (sub == 0x74 || sub == 0xb3 || sub == 0xb5)
        return 5u;
    if (sub == 0xb2 || sub == 0xb4)
        return 3u;
    return 2u;
}

static uint32_t need_vendor_cc(uint32_t sub, const volatile uint8_t *f) {
    if (sub == 0x84)
        return 23u; /* three header bytes and nine 16-bit coefficients */
    if (sub == 0xa4)
        return 11u; /* eight bytes and their XOR */
    if (sub == 0x35)
        return 8u;
    if (sub == 0xa7)
        return 7u;
    if (sub == 0x39 || sub == 0xa2 || sub == 0xa8)
        return 6u; /* a 4-byte address or register handle */
    if (sub == 0x31 || sub == 0x33)
        return 5u;
    if (sub == 0xa6)
        return 4u;
    if (sub == 0x37)
        return f[3] == 0 ? 3u : 4u; /* 0 reads, anything else writes the next byte */
    if (sub == 0xd0)
        return f[3] == 1 ? 4u : 3u;
    if (sub == 0x30 || sub == 0x34 || sub == 0x90 || sub == 0xa5)
        return 3u;
    return 2u;
}

static uint32_t need_of(const volatile uint8_t *f) {
    uint32_t type = f[1];
    if (type == 0x01 || type == 0xc0)
        return 2u;
    if (type == 0x03)
        return 4u;
    if (type == 0xf3 || type == 0xc6)
        return 3u;
    if (type == 0xc8)
        return 5u; /* page, code, value */
    if (type == 0xcc)
        return need_vendor_cc(f[2], f);
    if (type == 0xf0 || type == 0xf1)
        return need_vendor_f(type, f[2], f);
    return 0u;
}

/* A request shorter than its operands gets the existing "no reply data" result
 * (0) instead of being answered or applied from the bytes of an earlier message. */
uint32_t ddc_checked_parse(uint32_t port) {
    volatile uint8_t *f = frame_of(port);
    if ((f[0] & 0x7fu) < need_of(f))
        return 0;
    /* A Set VCP above the control's maximum is ignored, not clamped: nothing moves to a value the host did not ask for. */
    if (f[1] == 0x03 && ((uint32_t)f[3] << 8 | f[4]) > set_max(f[2]))
        return 0;
    /* CC D0 01 xx stores xx * 16 as the fixed LED duty, which goes to the drivers after the duty cap and the power budget.
     * The level is lowered in the received frame, before the stock handler reads it. */
    if (f[1] == 0xcc && f[2] == 0xd0 && f[3] == 1 && f[4] > D0_LEVEL_MAX)
        f[4] = D0_LEVEL_MAX;
    return orig_ddc_ci_command_dispatch(port);
}

/* Sub-codes 02, 04, 08 write whatever the type byte is. Only F0 is the write form. 0 is what the stock handler
 * returns after running them, so the reply does not change. */
uint32_t ddc_checked_vendor(uint32_t type, uint32_t port) {
    uint8_t sub = frame_of(port)[2];
    if (type != 0xf0 && (sub == 0x02 || sub == 0x04 || sub == 0x08))
        return 0;
    return orig_dell_cal_subcode_dispatch(type, port);
}
