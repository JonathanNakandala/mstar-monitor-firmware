/* A small diary: called on every pass of the main loop, it counts the passes and notes each change of one byte.
 *
 * It only reads one byte of the monitor's program and writes its own variables, so the program goes on as before.
 * WATCH is the byte in which the Dell's two processors agree on standby (docs/standby/). Choose your own for another program. */

#ifndef WATCH
#define WATCH 0x5F8B
#endif
#define ENTRIES 16

/* No starting values here: nothing would set them. The Dell's program clears this memory when it starts. */
__xdata unsigned int passes;
__xdata unsigned char used;
__xdata unsigned char last;
__xdata unsigned char diary[ENTRIES];

void on_pass(void) {
    unsigned char now = *(volatile unsigned char __xdata *)WATCH;

    passes++;
    if (now == last)
        return;
    last = now;
    if (used < ENTRIES)
        diary[used++] = now;
}
