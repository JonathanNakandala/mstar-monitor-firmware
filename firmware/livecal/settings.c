/* The rows of the Custom menu that decide the picture, over DDC/CI: while armed only (live_proto.c), through the setters
 * the rows call, in the main loop as they are. All of it is RAM.
 *
 * Refused is an HDR mode that needs another Smart HDR setting than stock's present one (Reference: Normal, Pleasing:
 * Vivid): the row makes stock change it, and stock saves that to EEPROM. The first choice is made at the monitor, in the menu.
 * A value whose row is greyed is taken and kept, as the row keeps it, and has no more effect than there. */
#include "block.h"
#include "dim_word.h"
#include "devload.h"

static uint32_t setting(uint32_t which) {
    switch (which) {
    case LV_MODE:
        return hdr_mode();
    case LV_TONE:
        return hdr_choice() & 3u;
    case LV_HLG:
        return (hdr_choice() >> 4) & 1u;
    case LV_LOOK:
        return hdr_look();
    case LV_DIMMING:
        return backlight[BL_DIMMING];
    case LV_RESPONSE:
        return backlight[BL_RESPONSE];
    default:
        return backlight[BL_HIGHLIGHTS];
    }
}

uint32_t live_setting_set(uint32_t which, uint32_t value) {
    static const uint8_t last[LV_COUNT] = {HDR_PLEASING, 2u, 1u, LOOK_VIVID, BL_DIM_UNIFORM, BL_FAST, BL_BOOST};
    if (which >= LV_COUNT || value > last[which])
        return DL_E_SIZE;
    if (value == setting(which))
        return DL_E_NONE;
    switch (which) {
    case LV_MODE:
        if (!hdr_mode_free(value))
            return DL_E_ORDER;
        hdr_mode_set(value);
        break;
    case LV_TONE:
        hdr_choice_set((hdr_choice() & ~3u) | value);
        break;
    case LV_HLG:
        hdr_choice_set((hdr_choice() & ~0x10u) | value << 4);
        break;
    case LV_LOOK:
        hdr_look_set(value);
        break;
    case LV_DIMMING:
        backlight_set(BL_DIMMING, value);
        break;
    case LV_RESPONSE:
        backlight_set(BL_RESPONSE, value);
        break;
    default:
        backlight_set(BL_HIGHLIGHTS, value);
    }
    live_menu_changed();
    return DL_E_NONE;
}

/* Page 0, bytes 2..15: what is chosen and what is in force. */
void live_settings_page(uint8_t *reply) {
    struct live_view v;
    live_look(&v);
    const uint32_t crc = store_crc();
    reply[2] = LV_PAGE_SETTINGS;
    for (uint32_t i = 0; i < LV_COUNT; i++)
        reply[3 + i] = (uint8_t)setting(i);
    reply[10] = (uint8_t)(backlight_greyed(BL_DIMMING) | backlight_greyed(BL_RESPONSE) << 2 |
                          backlight_greyed(BL_HIGHLIGHTS) << 4);
    reply[11] = (uint8_t)((v.hdr ? LV_F_HDR : 0) | (v.shown && crc && v.applied == crc ? LV_F_DATA : 0) |
                          (zones_full ? LV_F_ZONES_FULL : 0) | (backlight_fast() ? LV_F_FAST : 0) |
                          (backlight_boost() ? LV_F_BOOST : 0));
    reply[12] = (uint8_t)(live_stages_status() | v.backlight);
    reply[13] = (uint8_t)live_strength;
    reply[14] = (uint8_t)live_others();
    reply[15] = (uint8_t)(hdr_on_screen() | live_loaded_mode << 4);
}
