/* Pixel compensation for local dimming, as an option. Dell UP2718Q; tried in the emulator only.
 *
 * VCP EB (vendor range): Set 1 turns it on, Set 0 off; Get reports 1 only while the two hardware enable bits are set.
 * There is no variable of our own: the state is the registers, which every LD setup rewrites from the config block
 * (compensation 0, Edge2D 0), so it is off after every start.
 *
 * Turning it on does, at run time, what stock's LD setup (0x2de78d) does when config +0x0a and +0x14 are 1, with the
 * stock loaders and Dell's own tables in the image. Not copied: stock would also move the Edge2D buffer and SPI buffer
 * base registers (2E:F2.., 2E:FC..) to give the LDB map twice the room. Nothing is moved here: the LDB writer already
 * uses 64 bytes a row (1024 bytes), which is the gap stock leaves before the Edge2D buffer with Edge2D off.
 * Nothing here touches the LED map, levels, strength or the power limit. */
#include <stdint.h>

/* The stock DDC parser; a build with another dispatcher passes -DPARSER=name, which calls it in turn. */
#ifdef PARSER
extern uint32_t PARSER(uint32_t port);
#else
#define PARSER ((uint32_t (*)(uint32_t))0x2781d2u)
#endif

#define VCP_PIXCOMP 0xebu
#define PORT_BUFFER 0x4878e2u
#define PORT_BUFFER_BYTES 0x40u

#define LD_CONTEXT (*(volatile uint32_t *)0x46a3c4u) /* +4: the config block; 0 before LD setup */

#define XC_REG(byte) (0x2e902f00u | (byte))
#define reg_read ((uint32_t (*)(uint32_t))0x242402u)

#define load_compensation_lut ((void (*)(const uint8_t *))0x2de73fu)     /* 2E:7A, 7E, 7F */
#define load_compensation_low_lut ((void (*)(const uint8_t *))0x2de6f1u) /* 4E:7A, 7E, 7F */
#define load_edge2d_table ((void (*)(const uint8_t *))0x2de546u)         /* DRAM at 2E:F2; 4E:22, 23 */
#define set_edge2d_enable ((void (*)(uint32_t))0x23bf74u)                /* 2E:6E bit 1 */
#define set_compensation_enable ((void (*)(uint32_t))0x23be5du)          /* 2E:8C bit 6 */

#define EDGE2D_BIT 0x02u
#define COMPENSATION_BIT 0x40u

/* What the config block and the registers must hold, so that the tables fit what the hardware was set up for. */
#define COMP_TABLE 0x2e9ac4u
#define COMP_LOW_TABLE 0x2e9cc4u
#define EDGE2D_TABLE 0x3843ecu

static inline uint32_t word(uint32_t address) { return *(volatile const uint32_t *)(uintptr_t)address; }
static inline uint32_t byte(uint32_t address) { return *(volatile const uint8_t *)(uintptr_t)address; }

static uint32_t comp_is_on(void) {
    return (reg_read(XC_REG(0x8c)) & COMPENSATION_BIT) && (reg_read(XC_REG(0x6e)) & EDGE2D_BIT);
}

static uint32_t setup_is_as_expected(uint32_t config) {
    return word(config + 0x0c) == COMP_TABLE && word(config + 0x10) == COMP_LOW_TABLE &&
           word(config + 0x1c) == EDGE2D_TABLE && byte(config + 0x2a) == 5u && byte(config + 0x2b) == 5u &&
           (reg_read(XC_REG(0x6f)) & 1u) &&        /* local type: 25 weights per point */
           reg_read(XC_REG(0x98)) == 127u &&       /* 128 points across */
           reg_read(XC_REG(0x99)) == 71u &&        /* 72 down */
           (reg_read(0x4e902f40u) & 5u) == 5u;     /* coefficient encoding and low-gain table, as stock sets them */
}

static void comp_set(uint32_t value) {
    uint32_t context = LD_CONTEXT;
    if (value > 1u || !context || value == comp_is_on())
        return;
    if (!value) {
        set_compensation_enable(0);
        set_edge2d_enable(0);
        return;
    }
    uint32_t config = word(context + 4);
    if (!setup_is_as_expected(config))
        return;
    load_compensation_lut((const uint8_t *)(uintptr_t)COMP_TABLE);
    load_compensation_low_lut((const uint8_t *)(uintptr_t)COMP_LOW_TABLE);
    load_edge2d_table((const uint8_t *)(uintptr_t)EDGE2D_TABLE);
    set_edge2d_enable(1);
    set_compensation_enable(1); /* last: nothing is consumed before the tables are in */
}

/* Called where the stock handler calls the parser; returns what the parser returned. */
uint32_t pixcomp_ddc_dispatch(uint32_t port) {
    volatile uint8_t *f = (volatile uint8_t *)(uintptr_t)(PORT_BUFFER + port * PORT_BUFFER_BYTES);
    uint32_t length = f[0] & 0x7fu, type = f[1], code = f[2];
    uint32_t value = ((uint32_t)f[3] << 8) | f[4];
    uint32_t result = PARSER(port);
    if (code != VCP_PIXCOMP)
        return result;
    if (type == 0x03 && length >= 4u) {
        comp_set(value);
    } else if (type == 0x01 && length >= 2u && f[1] == 0x02 && f[3] == VCP_PIXCOMP) { /* a Get VCP reply was built */
        f[2] = 0; /* supported */
        f[4] = 0;
        f[5] = 0;
        f[6] = 1;
        f[7] = 0;
        f[8] = (uint8_t)(comp_is_on() ? 1 : 0);
    }
    return result;
}
