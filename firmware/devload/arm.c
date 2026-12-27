/* The gates, the physical button and the DDC/CI entry: included by dev_glue.c (developer mode) and by
 * firmware/livecal/live_glue.c, after menu.h and dev.h. Armed only by holding SELECT for 3 s on row D_ARM of the screen in
 * developer mode's place; no message arms. The including file defines DEV_AFTER_COMMAND(). */
#define KEY_XDATA 0x5f80u
#define KEY_ALL 0x3fu
#define KEY_SELECT 0x10u
#define POWER_REQUEST (*(volatile const uint32_t *)0x0046bae0u) /* 1 standby, 2 off */
#define PORT_BUFFER 0x4878e2u
#define PORT_BUFFER_BYTES 0x40u
#define VCP_MANAGER 0xeau
#define MANAGER_SKIP 0xfe40u
#define VCP_POWER 0xd6u /* 1 is on; anything else puts the monitor to sleep or off */

extern uint32_t fw_pm_read(uint32_t address);
uint32_t block_ddc(uint32_t port);

static uint32_t gate(void) {
    return live() && master_on && !(start_flags & FLAG_SAFE) && !POWER_REQUEST;
}

/* The developer screen is up, with the focus in our list. */
static uint32_t screen_up(void) {
    const uint32_t focus = stock_focus_window;
    return screen == SCREEN_DEV && page_active() && page_shown(ROW(0)) && focus > LIST && focus < NEW_COUNT;
}

static void arm_step(uint32_t now) {
    const uint32_t on_row = gate() && screen_up() && stock_focus_window == ROW(D_ARM);
    const uint32_t down = on_row && (fw_pm_read(KEY_XDATA) & KEY_ALL) == KEY_SELECT;
    const uint32_t was = dev.state;
    dl_arm_tick(&dev, on_row, down, now);
    if (dev.holding)
        fw_osd_timer_reload();
    if (was == DL_DISARMED && dev.state != DL_DISARMED)
        hooks_install(G_DDC);
}

uint32_t dev_ddc(uint32_t port) {
    volatile uint8_t *f = (volatile uint8_t *)(uintptr_t)(PORT_BUFFER + port * PORT_BUFFER_BYTES);
    if (f[1] == DL_OPCODE && gate() && dev.state != DL_DISARMED) {
        uint8_t reply[16];
        const uint32_t n = dl_command(&dev, (const uint8_t *)f, PORT_BUFFER_BYTES, reply, fw_get_tick());
        if (n) {
            DEV_AFTER_COMMAND();
            for (uint32_t i = 0; i < n; i++)
                f[1 + i] = reply[i];
            /* The caller (0x210643) sends what the first byte declares and adds the checksum; 0 here would make it
             * send the null message instead. */
            f[0] = (uint8_t)(0x80u | n);
            return 1;
        }
    }
    const uint32_t value = ((uint32_t)f[3] << 8) | f[4];
    if (f[1] == 0x03 && ((f[2] == VCP_MANAGER && value == MANAGER_SKIP) || (f[2] == VCP_POWER && value != 1u)))
        dl_disarm(&dev);
    return block_ddc(port);
}
