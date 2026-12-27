/* What a program sent to developer mode may use (README.md). It is one `patch(a0, a1)` returning one number,
 * placed at offset 0; no globals that need initialising, at most 2048 bytes, 512 bytes of stack. */
#ifndef DEVLOAD_GUEST_H
#define DEVLOAD_GUEST_H

#include <stdint.h>

static inline uint32_t dl_call(uint32_t number, uint32_t argument, uint32_t *second) {
    register uint32_t a0 __asm__("a0") = argument;
    register uint32_t a1 __asm__("a1");
    register uint32_t a7 __asm__("a7") = number;
    __asm__ volatile("ecall" : "+r"(a0), "=r"(a1) : "r"(a7) : "memory");
    if (second)
        *second = a1;
    return a0;
}

#define host_tick() dl_call(1, 0, 0)         /* milliseconds */
#define host_log(v) ((void)dl_call(2, (v), 0)) /* one of the last 8 words, read with `devload_ctl.py log` */
/* One value of a fixed list built into the monitor, by index; `ok` is 0 for an index that is not there. */
static inline uint32_t host_peek(uint32_t index, uint32_t *ok) { return dl_call(3, index, ok); }

enum {
    PEEK_TICK,        /* milliseconds */
    PEEK_HDR_ACTIVE,  /* 1: stock's HDR processing is on */
    PEEK_EOTF,        /* stock's transfer function byte; 2 is PQ */
    PEEK_MASTERING,   /* mastering peak of the applied HDR record, nit */
    PEEK_MAXCLL,      /* MaxCLL of the applied HDR record, nit */
    PEEK_HDR_MODE,    /* the Custom HDR row: 0 Stock, 1 Calibrated, 2 Reference, 3 zoned, 4 Pleasing */
    PEEK_HEAT,        /* 1: stock's heat fallback */
    PEEK_PORT,        /* input port of the main window */
    PEEK_COLOUR,      /* window colour format */
    PEEK_RANGE,       /* 1 full, 0 limited */
    PEEK_LINE_PERIOD, /* 12 MHz counts per line */
    PEEK_TOTAL_LINES, /* input total lines */
    PEEK_SYNC_MODE,   /* the main pipe's frame sync mode */
    PEEK_COUNT
};

#define PATCH __attribute__((section(".text.patch"))) uint32_t patch

#endif
