/* Arming, the time limits and the message checks: included by proto.c (developer mode) and by
 * firmware/livecal/live_proto.c, whose `struct dl` both have the fields used here. The including file defines what a disarm forgets (DL_FORGET) and
 * what a new session starts with (DL_NEW_SESSION). */
uint32_t dl_crc32(const uint8_t *data, uint32_t length) {
    uint32_t crc = 0xffffffffu;
    for (uint32_t i = 0; i < length; i++) {
        crc ^= data[i];
        for (uint32_t bit = 0; bit < 8; bit++)
            crc = (crc >> 1) ^ (0xedb88320u & (0u - (crc & 1u)));
    }
    return ~crc;
}

void dl_disarm(struct dl *d) {
    d->state = DL_DISARMED;
    d->holding = d->released = 0;
    DL_FORGET(d);
}

void dl_arm_tick(struct dl *d, uint32_t on_arm_row, uint32_t button_down, uint32_t now) {
    if (!on_arm_row || !button_down) {
        d->holding = 0;
        d->released = on_arm_row; /* off the row, the next press must start on it */
        return;
    }
    if (!d->holding) {
        if (!d->released)
            return;
        d->released = 0;
        d->holding = 1;
        d->held_since = now;
    } else if (d->holding == 1 && now - d->held_since >= DL_HOLD_TICKS) {
        if (d->state == DL_DISARMED) {
            d->state = DL_ARMED;
            d->armed_at = d->last_command = now;
            DL_NEW_SESSION(d);
        } else {
            dl_disarm(d);
        }
        d->holding = 2; /* one change per press: release before it can change again */
    }
}

void dl_idle_tick(struct dl *d, uint32_t now) {
    if (d->state != DL_DISARMED && (now - d->last_command >= DL_IDLE_TICKS || now - d->armed_at >= DL_ARMED_TICKS))
        dl_disarm(d);
}

static void put32(uint8_t *to, uint32_t v) {
    for (uint32_t i = 0; i < 4; i++)
        to[i] = (uint8_t)(v >> (24u - 8u * i));
}

static uint32_t get(const uint8_t *from, uint32_t bytes) {
    uint32_t v = 0;
    for (uint32_t i = 0; i < bytes; i++)
        v = v << 8 | from[i];
    return v;
}

/* A message of ours in the port buffer: its data length, or 0. */
static uint32_t frame_length(uint32_t state, const uint8_t *frame, uint32_t frame_bytes) {
    if (state == DL_DISARMED || frame_bytes < 4)
        return 0;
    const uint32_t n = frame[0] & 0x7fu;
    return (frame[0] & 0x80u) && n >= 2 && n + 2 <= frame_bytes && frame[1] == DL_OPCODE ? n : 0;
}

/* The DDC/CI checksum of the message, which stock does not look at: 0 when it is right. */
static uint8_t frame_fault(const uint8_t *frame, uint32_t n) {
    uint8_t sum = 0x6e ^ 0x51;
    for (uint32_t i = 0; i < n + 2; i++)
        sum ^= frame[i];
    return sum;
}
