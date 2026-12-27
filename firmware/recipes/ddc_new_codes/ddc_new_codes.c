/* Vendor VCP codes for two menu settings and a patch list (Dell UP2718Q). Tried in the emulator only.
 *
 * The one hook replaces the call of the DDC parser in the request-complete handler. The stock parser runs first for every
 * message, so framing, the reply, the settings save a Set arms and the closing of an open menu stay as for any unlisted code
 * (and a parser wrapped by another patch, ddc_checks, still runs). Only afterwards are our three codes acted on or answered.
 * Uniformity needs no code here: the stock firmware already has VCP E4 for it. */
#include <stdint.h>

#define PORT_BUFFER 0x4878e2u
#define PORT_BUFFER_BYTES 0x40u

#define VCP_RESPONSE_TIME 0xecu /* 0 Normal, 1 Fast */
#define VCP_SMART_HDR 0xedu     /* 0 off, 1 Normal, 2 Vivid */
#define VCP_PATCHES 0xeeu       /* read only: bit mask of the patches running */
#define PATCHES_LAYOUT 1u       /* "maximum" of VCP_PATCHES: the meaning of the bits */

#define WINDOW_SMART_HDR 0xb8u /* menu row, for the stock item-state function: 1 means selectable */

#define SETTINGS_POINTER (*(volatile uint8_t *volatile *)0x3bfd70u)
#define MENU_CHOICE (*(volatile uint8_t *)0x46e08bu) /* the value the menu passes to its appliers */
#define PORT_INDEX (*(volatile uint8_t *)0x4ed994u)
#define PIPE_MASK (*(volatile uint16_t *)0x4ed996u)
#define PORT_RECORDS 0x3bef14u

/* The menu's Response Time choice (not in the generated header): sets or clears the bit from MENU_CHOICE, applies it and
 * arms the settings save. */
#define RESPONSE_TIME_MENU_CHOICE ((void (*)(void))0x26ce81u)

/* Stock functions, run-time addresses through stock_up2718q.ld. */
extern uint32_t stock_ddc_ci_command_dispatch(uint32_t port);
extern uint32_t stock_osd_item_state_variant1(uint32_t window);
extern void stock_smart_hdr_set_onoff(void);
extern void stock_wait_engine1_flag_clear(void);
extern void stock_pipe_mask_bit_set_0x10_32(uint32_t mask, uint32_t on);

static uint32_t response_time_now(void) {
    return SETTINGS_POINTER[0xc3c] & 1u; /* bit 8 of the word at +0xc3b */
}

static uint32_t smart_hdr_now(void) {
    uint32_t high = SETTINGS_POINTER[0xc3c];
    if (!(high & 0x80u)) /* bit 15 */
        return 0;
    return (high & 0x10u) ? 2u : 1u; /* bit 12: Vivid */
}

/* What choosing the row in Display > Response Time does. */
static void response_time_set(uint32_t value) {
    if (value > 1u || value == response_time_now())
        return;
    uint8_t kept = MENU_CHOICE;
    MENU_CHOICE = (uint8_t)value;
    RESPONSE_TIME_MENU_CHOICE();
    MENU_CHOICE = kept;
}

/* What choosing Off, Normal or Vivid in Display > Smart HDR does; refused where the menu greys the row. */
static void smart_hdr_set(uint32_t value) {
    if (value > 2u || value == smart_hdr_now() || stock_osd_item_state_variant1(WINDOW_SMART_HDR) != 1u)
        return;
    if (value == 1u)
        SETTINGS_POINTER[0xc3c] &= (uint8_t)~0x10u;
    else if (value == 2u)
        SETTINGS_POINTER[0xc3c] |= 0x10u;
    uint8_t kept = MENU_CHOICE;
    MENU_CHOICE = value ? 1u : 0u;
    stock_wait_engine1_flag_clear();
    stock_pipe_mask_bit_set_0x10_32(PIPE_MASK, 1u);
    *(volatile uint8_t *)(uintptr_t)(PORT_RECORDS + 0x60u * PORT_INDEX + 0x18u) |= 1u;
    stock_smart_hdr_set_onoff();
    MENU_CHOICE = kept;
}

static uint32_t differs(uint32_t address, uint32_t stock) {
    const volatile uint8_t *p = (const volatile uint8_t *)(uintptr_t)address;
    uint32_t now = ((uint32_t)p[0] << 24) | ((uint32_t)p[1] << 16) | ((uint32_t)p[2] << 8) | p[3];
    return now != stock;
}

/* Read from the running bytes, so a bit says "this place is not stock". Add a line for each new patch. */
static uint32_t patch_mask(void) {
    uint32_t mask = 1u; /* this patch */
    if (differs(0x2781d2u, 0x1c21c80du))
        mask |= 1u << 1; /* ddc_checks: short frames (the DDC parser is wrapped) */
    if (differs(0x20c0beu, 0xfc21ff74u))
        mask |= 1u << 2; /* ddc_checks: F1 no longer writes (the F0/F1 handler is wrapped) */
    if (differs(0x3bdfa0u, 0xf6f61436u))
        mask |= 1u << 3; /* dimming filter rise or fall changed */
    if (differs(0x2b631du, 0xd0e01306u))
        mask |= 1u << 4; /* uniformity kept in HDR */
    if (differs(0x290f46u, 0x1c21ec0du))
        mask |= 1u << 5; /* Custom menu page module installed */
    return mask;
}

static void put_reply(volatile uint8_t *f, uint32_t max, uint32_t current) {
    f[2] = 0; /* result: supported */
    f[4] = 0; /* type: set parameter */
    f[5] = (uint8_t)(max >> 8);
    f[6] = (uint8_t)max;
    f[7] = (uint8_t)(current >> 8);
    f[8] = (uint8_t)current;
}

/* Called where the stock handler calls the parser; returns what the parser returned. */
uint32_t ddc_new_codes_dispatch(uint32_t port) {
    volatile uint8_t *f = (volatile uint8_t *)(uintptr_t)(PORT_BUFFER + port * PORT_BUFFER_BYTES);
    uint32_t length = f[0] & 0x7fu;
    uint32_t type = f[1];
    uint32_t code = f[2];
    uint32_t value = ((uint32_t)f[3] << 8) | f[4];
    uint32_t result = stock_ddc_ci_command_dispatch(port);

    if (type == 0x03 && length >= 4u) { /* Set VCP with both value bytes */
        if (code == VCP_RESPONSE_TIME)
            response_time_set(value);
        else if (code == VCP_SMART_HDR)
            smart_hdr_set(value);
    } else if (type == 0x01 && length >= 2u && f[1] == 0x02 && f[3] == code) { /* a Get VCP reply was built */
        if (code == VCP_RESPONSE_TIME)
            put_reply(f, 1, response_time_now());
        else if (code == VCP_SMART_HDR)
            put_reply(f, 2, smart_hdr_now());
        else if (code == VCP_PATCHES)
            put_reply(f, PATCHES_LAYOUT, patch_mask());
    }
    return result;
}
