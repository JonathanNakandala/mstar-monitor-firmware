/* mine.c with one mistake, to show that the comparison finds it: `>=` where the original has "more than". */

#define REGISTER(address) (*(volatile unsigned char __xdata *)(address))

#define STEP REGISTER(0x8010)
#define LEVEL REGISTER(0x8011)

/* Calls the original's `arrived` at 0x0180. SDCC passes the first byte in DPL; the original wants it in R7. */
static void arrived(unsigned char level) __naked {
    (void)level;
    __asm
        mov  r7,dpl
        ljmp 0x0180
    __endasm;
}

unsigned char step_towards(unsigned char target, unsigned char current) {
    unsigned char step = STEP;
    unsigned char distance = target > current ? target - current : current - target;

    if (distance >= step) {
        current = target > current ? current + step : current - step;
        LEVEL = current;
        return current;
    }
    LEVEL = target;
    arrived(target);
    return target;
}
