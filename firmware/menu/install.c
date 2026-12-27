/* The block's entry, called by the manager on every main loop pass, and the hook writer. The first call checks that
 * every place any group hooks holds the stock bytes and takes the menu tables from the application's allocator; only
 * then does it write the menu hooks. On any difference nothing is written and it never answers healthy.
 * Code is write-protected by the application (0x208000..0x382000): the enable bit is cleared for the writes and put
 * back. Interrupts are off meanwhile: two hooked places run inside one, and the writes are not aligned words. */
#include "menu.h"
#include "fixes.h"

#define PROTECT_REG 0x12d2u /* MIU protect enables; bit 0: the block the application sets over its code */
#define HEALTHY 0x4f4b4159u /* "OKAY" */
#ifdef CALSTORE
#include "cal.h"
#endif
#if defined(LIVECAL) /* the calstore build's, and Vivid's two writes */
#define HOOKS 33u
#elif defined(CALSTORE)
#define HOOKS 31u
#elif defined(BACKLIGHT_RECIPES)
#define HOOKS 33u
#else
#define HOOKS 29u
#endif
#ifdef DEVLOAD
#include "dev.h"
#endif

extern uint32_t fw_reg_read(uint32_t reg);
extern uint32_t fw_reg_bits(uint32_t reg, uint32_t mask, uint32_t set);
extern void fw_icache_invalidate(void);
extern void fw_irq_off(void);
extern void fw_irq_on(void);

struct hook {
    uint32_t address, group;
    uint8_t length, was[7], now[7];
};

/* Filled in by build_custom.py after linking. */
__attribute__((used)) volatile struct hook block_hooks[HOOKS] = {{1, 0, 0, {0}, {0}}};

static uint32_t installed, written; /* reloaded from flash at every boot: 0 */

uint32_t hooks_foreign(uint32_t groups) {
    uint32_t foreign = 0;
    for (uint32_t h = 0; h < HOOKS; h++) {
        const volatile uint8_t *at = (const volatile uint8_t *)block_hooks[h].address;
        if (block_hooks[h].group & groups)
            for (uint32_t i = 0; i < block_hooks[h].length; i++)
                if (at[i] != block_hooks[h].was[i])
                    foreign |= block_hooks[h].group;
    }
    return foreign;
}

void hooks_install(uint32_t groups) {
    groups &= ~written;
    if (!installed || !groups)
        return;
    const uint32_t enabled = fw_reg_read(PROTECT_REG) & 1u;
    fw_irq_off();
    fw_reg_bits(PROTECT_REG, 1, 0);
    for (uint32_t h = 0; h < HOOKS; h++) {
        if (!(block_hooks[h].group & groups))
            continue;
        volatile uint8_t *at = (volatile uint8_t *)block_hooks[h].address;
        for (uint32_t i = 0; i < block_hooks[h].length; i++)
            at[i] = block_hooks[h].now[i];
        stock_dcache_flush((void *)block_hooks[h].address, block_hooks[h].length);
    }
    if (enabled)
        fw_reg_bits(PROTECT_REG, 1, 1);
    fw_icache_invalidate();
    fw_irq_on();
    written |= groups;
}

#ifdef LIVECAL
uint32_t hooks_written(void) { return written; }
#endif

__attribute__((used)) uint32_t module_entry(uint32_t calls, uint32_t flags, uint32_t interface) {
    (void)calls;
    (void)interface;
    if (!installed) {
        if (hooks_foreign(~G_FIXES)) /* a fix that is in flash already is left to flash */
            return 0;
        const uint32_t block = (uint32_t)stock_heap_alloc(menu_bytes());
        if (!block)
            return 0;
        menu_setup(block);
        start_flags = flags;
        installed = 1;
        hooks_install(G_MENU);
        fixes_start();
#ifdef LIVECAL
        live_start();
#endif
#ifdef CALSTORE
        cal_start();
#endif
    }
    page_tick();
    signal_tick();
    lag_tick();
    sub_tick();
#ifdef DEVLOAD
    dev_tick();
#endif
#ifdef CALSTORE
    cal_tick();
    if (cal_pending())
        return 0; /* a saved calibration counts against the try until it is loaded */
#endif
    return HEALTHY;
}
