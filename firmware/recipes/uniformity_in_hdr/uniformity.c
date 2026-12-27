/* The "Uniformity Compensation in HDR" option: VCP E6 (0 off, 1 on) and the apply of Standard during HDR entry. The test
 * of the HDR entry branch is in patch.toml. A Set only writes the word; it takes effect at the next HDR entry. */
#include <stdint.h>

/* The stock DDC parser; a build with another parser hook passes -DPARSER=<that dispatcher>. */
#ifndef PARSER
#define PARSER ((uint32_t (*)(uint32_t))0x2781d2u)
#endif

#define OPTION (*(volatile uint32_t *)0x00533550u)
#define OPTION_ON 0x554e4831u /* "UNH1" */
#define VCP_UNIFORMITY_HDR 0xe6u
#define PORT_BUFFER 0x4878e2u
#define PORT_BUFFER_BYTES 0x40u

#define SETTINGS (*(volatile uint8_t *volatile *)0x3bfd70u)
#define ACTIVE_AT 0xc3fu /* bit 6: compensation active */
#define STANDARD_AT 0xc3du /* bit 1: wanted in the Standard preset */
#define FW_PRESET_APPLY ((void (*)(uint32_t))0x26e805u)

/* In place of the handler's preset apply (the preset byte reads Standard here). Stock takes bit 6 from Standard's stored
 * choice; with the option on it gets the current state, and the stored choice is put back afterwards. */
void uniformity_standard_apply(uint32_t window) {
    if (OPTION != OPTION_ON) {
        FW_PRESET_APPLY(window);
        return;
    }
    volatile uint8_t *s = SETTINGS;
    const uint8_t kept = s[STANDARD_AT] & 0x02u;
    s[STANDARD_AT] = (uint8_t)((s[STANDARD_AT] & ~0x02u) | ((s[ACTIVE_AT] & 0x40u) ? 0x02u : 0u));
    FW_PRESET_APPLY(window);
    s[STANDARD_AT] = (uint8_t)((s[STANDARD_AT] & ~0x02u) | kept);
}

/* Called where the stock handler calls the parser; returns what the parser returned. */
uint32_t uniformity_ddc_dispatch(uint32_t port) {
    volatile uint8_t *f = (volatile uint8_t *)(uintptr_t)(PORT_BUFFER + port * PORT_BUFFER_BYTES);
    uint32_t length = f[0] & 0x7fu, type = f[1], code = f[2];
    uint32_t value = ((uint32_t)f[3] << 8) | f[4];
    uint32_t result = PARSER(port);
    if (code != VCP_UNIFORMITY_HDR)
        return result;
    if (type == 0x03 && length >= 4u) {
        if (value <= 1u)
            OPTION = value ? OPTION_ON : 0u;
    } else if (type == 0x01 && length >= 2u && f[1] == 0x02 && f[3] == VCP_UNIFORMITY_HDR) { /* a reply was built */
        f[2] = 0; /* supported */
        f[4] = 0;
        f[5] = 0;
        f[6] = 1;
        f[7] = 0;
        f[8] = OPTION == OPTION_ON;
    }
    return result;
}
