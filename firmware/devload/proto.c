/* Arming, the DDC/CI protocol and the hook dispatcher. The stock receiver does not check checksums, so every
 * message is checked here, and the whole function again by CRC-32 before it can run. */
#include "devload.h"

#define DL_FORGET(d) ((d)->expected_len = (d)->received = (d)->hook = (d)->faults = (d)->value = 0)
#define DL_NEW_SESSION(d)                              \
    do {                                               \
        (d)->runs = (d)->last_run = (d)->log_count = 0; \
        for (uint32_t i = 0; i < DL_LOG; i++)          \
            (d)->log[i] = 0;                           \
    } while (0)
#include "frame.c"

/* `data` is the opcode byte onwards, `n` bytes of it. */
static uint32_t run_command(struct dl *d, const uint8_t *data, uint32_t n) {
    const uint8_t *arg = data + 2;
    const uint32_t args = n - 2;
    switch (data[1]) {
    case DL_C_STATUS:
        return DL_E_NONE;
    case DL_C_STOP:
        d->state = DL_ARMED;
        d->received = d->expected_len = d->hook = d->value = 0;
        return DL_E_NONE;
    case DL_C_BEGIN: { /* length(2) crc(4) abi(1) hook(1) */
        if (args != 8)
            return DL_E_FRAME;
        const uint32_t length = get(arg, 2);
        d->state = DL_ARMED; /* the old function is gone before the new length is believed */
        d->received = d->expected_len = d->hook = d->value = 0;
        if (arg[6] != DL_ABI || !arg[7] || arg[7] >= DL_HOOKS)
            return DL_E_ABI;
        if (!length || length > DL_CODE_MAX || (length & 3u))
            return DL_E_SIZE;
        d->expected_len = length;
        d->expected_crc = get(arg + 2, 4);
        d->hook = arg[7];
        d->state = DL_RECEIVING;
        return DL_E_NONE;
    }
    case DL_C_DATA: { /* offset(2) bytes */
        if (d->state != DL_RECEIVING)
            return DL_E_STATE;
        if (args < 3 || args > 2 + DL_CHUNK_MAX)
            return DL_E_FRAME;
        const uint32_t offset = get(arg, 2), count = args - 2;
        if (offset + count == d->received)
            return DL_E_NONE; /* a repeat of the last chunk, whose reply was lost */
        if (offset != d->received)
            return DL_E_ORDER;
        if (count > d->expected_len - offset)
            return DL_E_SIZE;
        for (uint32_t i = 0; i < count; i++)
            d->code[offset + i] = arg[2 + i];
        d->received += count;
        return DL_E_NONE;
    }
    case DL_C_COMMIT:
        if (d->state != DL_RECEIVING || d->received != d->expected_len)
            return DL_E_STATE;
        if (dl_crc32(d->code, d->expected_len) != d->expected_crc) {
            d->state = DL_ARMED;
            d->received = d->expected_len = d->hook = 0;
            return DL_E_CRC;
        }
        d->state = DL_READY;
        d->commits++;
        return DL_E_NONE;
    default:
        return DL_E_COMMAND;
    }
}

uint32_t dl_command(struct dl *d, const uint8_t *frame, uint32_t frame_bytes, uint8_t *reply, uint32_t now) {
    const uint32_t n = frame_length(d->state, frame, frame_bytes);
    if (!n)
        return 0;
    const uint8_t sum = frame_fault(frame, n);
    uint32_t error = DL_E_FRAME;
    if (!sum) {
        d->last_command = now;
        error = run_command(d, frame + 1, n);
    }
    reply[0] = DL_OPCODE;
    reply[1] = (uint8_t)error;
    reply[2] = (uint8_t)d->state;
    reply[3] = (uint8_t)d->hook;
    reply[4] = (uint8_t)d->last_run;
    reply[5] = (uint8_t)d->faults;
    reply[6] = (uint8_t)(d->received >> 8);
    reply[7] = (uint8_t)d->received;
    if (!sum && frame[2] == DL_C_LOG && n == 3 && frame[3] < DL_LOG) {
        reply[1] = DL_E_NONE;
        put32(reply + 8, d->log[frame[3]]);
        return 12;
    }
    put32(reply + 8, d->value);
    put32(reply + 12, d->runs);
    return 16;
}

uint32_t dl_hook_run(struct dl *d, uint32_t hook, uint32_t a0, uint32_t a1, uint32_t otherwise) {
    if (d->state != DL_READY || d->hook != hook || d->running)
        return otherwise;
    uint32_t result = otherwise;
    d->running = 1;
    d->last_run = dl_vm_run(d, a0, a1,
                            hook == DL_HOOK_ROW_VALUE ? DL_FUEL_VALUE
                            : hook == DL_HOOK_CURVE   ? DL_FUEL_CURVE
                                                      : DL_FUEL_TICK,
                            &result);
    d->running = 0;
    d->runs++;
    if (d->last_run == DL_OK)
        return result;
    d->state = DL_ARMED; /* one fault removes the function */
    d->hook = 0;
    if (++d->faults >= DL_MAX_FAULTS)
        dl_disarm(d);
    return otherwise;
}
