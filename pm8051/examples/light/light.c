/* A button and a light on a made-up board (board.h).
 *
 * One press switches between "on" (steady light) and "standby" (light slowly brighter and darker).
 * A real button bounces: for a few milliseconds it goes on and off by itself. So a change counts only
 * after the button has read the same for STEADY ticks. */
#include <mcs51/8051.h>
#include "board.h"

#define TICK (65536 - 1000) /* timer 0 counts up from here and interrupts when it passes 65535 */
#define STEADY 20
#define FULL 200
#define STEP 4

static volatile __bit ticked;

void timer0(void) __interrupt(1) {
    TH0 = TICK >> 8;
    TL0 = TICK & 0xFF;
    ticked = 1;
}

/* Called once per tick. Returns 1 in the tick in which a press is accepted. */
static unsigned char pressed(void) {
    static unsigned char accepted, same;
    unsigned char now = BUTTON & 1;

    if (now == accepted) {
        same = 0;
        return 0;
    }
    if (++same < STEADY)
        return 0;
    accepted = now;
    same = 0;
    return now;
}

/* The next level of the breathing light. */
static unsigned char breathe(unsigned char level) {
    static __bit falling;

    if (level >= FULL)
        falling = 1;
    else if (level < STEP)
        falling = 0;
    return falling ? level - STEP : level + STEP;
}

void main(void) {
    unsigned char standby = 0, level = FULL;

    LIGHT = level;
    TMOD = 0x01; /* timer 0: 16 bits */
    TH0 = TICK >> 8;
    TL0 = TICK & 0xFF;
    TR0 = 1;
    ET0 = 1;
    EA = 1;
    for (;;) {
        while (!ticked)
            ;
        ticked = 0;
        if (pressed()) {
            standby = !standby;
            level = FULL;
            LIGHT = level;
        } else if (standby) {
            level = breathe(level);
            LIGHT = level;
        }
    }
}
