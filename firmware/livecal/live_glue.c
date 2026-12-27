/* The live build on the monitor: the gates and the button of developer mode (devload/arm.c), and the repaint. */
#include "menu.h"
#include "dev.h"
#include "fixes.h"

#define TITLE_WINDOW 39u /* menu.c paints the title there */

struct dl dev;

#define DEV_AFTER_COMMAND() ((void)0)
#include "../devload/arm.c"

void live_menu_changed(void) {
    if (page_active() && page_shown(ROW(0)))
        page_redraw();
}

uint32_t live_others(void) {
    return (lag_on ? LV_O_LATENCY : 0) | (lag_engaged() ? LV_O_LATENCY_NOW : 0) | (overscan_off() ? LV_O_OVERSCAN : 0) |
           (pixcomp_on() ? LV_O_PIXCOMP : 0) | (uniformity_on() ? LV_O_UNIFORMITY : 0) |
           (HEAT_FALLBACK ? LV_O_HEAT : 0) | (page_mode != MODE_NONE ? LV_O_PATTERN : 0);
}

#define STOCK_SETTINGS (*(volatile const uint8_t *volatile *)0x003bfd70u)
#define SMART_HDR 0xc3cu    /* bit 7 on, bit 4 Vivid */
#define PRESET_TYPE 0x1cf4u /* 0 Standard, 5 Custom Color */

void live_identity_page(uint8_t *reply) {
    reply[2] = LV_PAGE_IDENTITY;
    reply[3] = (uint8_t)(CUSTOM_VERSION[0] - '0');
    reply[4] = MANAGER_WHICH;
    const uint32_t words[2] = {SLOT_SEQUENCE, hooks_written()};
    for (uint32_t i = 0; i < 8; i++)
        reply[5 + i] = (uint8_t)(words[i / 4u] >> (24u - 8u * (i % 4u)));
    reply[13] = STOCK_SETTINGS[SMART_HDR] & 0x90u;
    reply[14] = STOCK_SETTINGS[PRESET_TYPE];
    reply[15] = (uint8_t)start_flags;
}

void dev_tick(void) {
    static uint32_t shown_as, shown_armed;
    const uint32_t now = fw_get_tick();
    if (!gate() && dev.state != DL_DISARMED)
        dl_disarm(&dev);
    dl_idle_tick(&dev, now);
    live_load_tick();
    live_stages_tick();
    arm_step(now);
    const uint32_t armed = dev.state != DL_DISARMED;
    const uint32_t summary = (store_crc() ^ live_applied << 1) + dev.state + (dev.received << 2) + (live_loads << 16) +
                             (hdr_mode() << 24) + (hdr_active() << 28) + 1u;
    if (summary == shown_as || !page_active() || !page_shown(ROW(0)))
        return;
    shown_as = summary;
    page_redraw();
    if (armed != shown_armed)
        stock_zui_invalidate_window(TITLE_WINDOW);
    shown_armed = armed;
}
