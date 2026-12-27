/* Local dimming in SDR for the Dell UP2718Q. Tried in the emulator only.
 *
 * Stock SDR drives every zone at the brightness setting (dimming strength 0). Here each zone's duty, as stock computed
 * it (after its power limit), is multiplied by a factor of at most 1 taken from the block maximum statistic of the zone
 * and its neighbours. So no zone, no frame and no average is ever above what stock sends at the same brightness.
 * Zones near content get the whole stock duty (its luminance stays); zones far from anything but black go off.
 *
 * Nothing changes (the packet is stock's) when the mode word is unset, in HDR backlight mode (thermal fallback
 * included), while anything other than the picture is shown (the OSD must stay lit), and in the factory test modes. */
#include <stdint.h>

#define ZONES_X 24u
#define ZONES_Y 16u
#define ZONES (ZONES_X * ZONES_Y)

/* In the loader's reservation (patchkit recipes' range 0x533540..0x533600). Any other value means stock. */
#define MODE_WORD (*(volatile uint32_t *)0x00533560u)
#define APPLIED (*(volatile uint32_t *)0x00533568u)
#define MODE_ACCURATE 0x53444d41u /* full duty within 2 zones of content, half at 3 */
#define MODE_DEEP 0x53444d44u     /* full duty within 1 zone, half at 2 */

#define HDR_BACKLIGHT (*(volatile const uint8_t *)0x0046bb6cu) /* 1 in HDR backlight mode, fallback too */
#define UI_STATE (*(volatile const uint8_t *)0x0046e088u)
#define UI_PICTURE 0x10u /* idle over a picture: no menu, popup or no-signal box */

#define BLOCKS ((volatile const uint8_t *)0x004752f5u)        /* per zone: average, maximum */
#define CHANNEL_MAP ((volatile const uint16_t *)0x003be6eeu)  /* per zone: driver << 8 | channel */
#define PACKET ((volatile const uint8_t *)0x003be35au)        /* still holds the previous update here */

#define BLACK_MAX 2u /* block maximum at or below this: the block is black */
#define FULL_MAX 32u /* at or above this: the zone needs the full duty */

static uint32_t wanted(void) {
    const uint32_t mode = MODE_WORD;
    return (mode == MODE_ACCURATE || mode == MODE_DEEP) && !HDR_BACKLIGHT && UI_STATE == UI_PICTURE;
}

/* Keeps the stock scheduler updating the LEDs while dimming, and once more after it, to send the stock frame back.
 * `strength` is the stock dimming strength register, 0 in SDR. */
uint32_t sdr_need_update(uint32_t strength) { return strength | wanted() | (APPLIED == 1u); }

static uint8_t larger(uint8_t a, uint8_t b) { return a > b ? a : b; }

/* Row `y` of `zones`, each value the maximum of itself and its left and right neighbours. */
static void row_maximum(const uint8_t *zones, uint32_t y, uint8_t *out) {
    const uint8_t *const row = zones + y * ZONES_X;
    for (uint32_t x = 0; x < ZONES_X; x++) {
        uint8_t v = row[x];
        if (x > 0)
            v = larger(v, row[x - 1]);
        if (x + 1 < ZONES_X)
            v = larger(v, row[x + 1]);
        out[x] = v;
    }
}

/* Each zone raised to the maximum of its 3x3 neighbourhood shifted right by `shift`. In place, three rows of stack:
 * this runs in the LED update path, whose stack size is not known. */
static void grow(uint8_t *zones, uint32_t shift) {
    uint8_t rows[3][ZONES_X];
    uint32_t above = 0, here = 1, below = 2;
    row_maximum(zones, 0, rows[here]);
    for (uint32_t x = 0; x < ZONES_X; x++)
        rows[above][x] = 0;
    for (uint32_t y = 0; y < ZONES_Y; y++) {
        for (uint32_t x = 0; x < ZONES_X; x++)
            rows[below][x] = 0;
        if (y + 1 < ZONES_Y)
            row_maximum(zones, y + 1, rows[below]); /* still the old values */
        uint8_t *const row = zones + y * ZONES_X;
        for (uint32_t x = 0; x < ZONES_X; x++) {
            const uint8_t v = larger(rows[above][x], larger(rows[here][x], rows[below][x]));
            row[x] = larger(row[x], (uint8_t)(v >> shift));
        }
        const uint32_t free_row = above;
        above = here;
        here = below;
        below = free_row;
    }
}

/* `duty`: stock's duty per zone, about to be packed. `test_mode`: non-zero in the factory backlight test modes. */
void sdr_dim(uint16_t *duty, uint32_t count, uint32_t test_mode) {
    if (!wanted() || test_mode != 0 || count != ZONES) {
        APPLIED = 0;
        return;
    }
    uint8_t need[ZONES]; /* 0..255, 255 = the whole stock duty */
    for (uint32_t z = 0; z < ZONES; z++) {
        const uint32_t peak = BLOCKS[2 * z + 1];
        uint32_t n = 0;
        if (peak >= FULL_MAX)
            n = 255;
        else if (peak > BLACK_MAX)
            n = (peak - BLACK_MAX) * 255 / (FULL_MAX - BLACK_MAX);
        need[z] = (uint8_t)n;
    }
    grow(need, 0);
    if (MODE_WORD == MODE_ACCURATE)
        grow(need, 0);
    grow(need, 1); /* the half ring */
    for (uint32_t z = 0; z < ZONES; z++) {
        const uint32_t factor = need[z] + (need[z] >> 7), stock = duty[z]; /* 0..256 */
        uint32_t out = (stock * factor) >> 8;
        /* Rise at once; fall by one wire step per update, never above the stock duty. */
        const uint32_t map = CHANNEL_MAP[z];
        const uint32_t previous = PACKET[((map >> 8) * 16 + (map & 0xffu) - 17) * 2 + 3];
        uint32_t held = previous > 0 ? (previous - 1) * 16 : 0;
        if (held > stock)
            held = stock;
        if (held > out)
            out = held;
        duty[z] = (uint16_t)out;
    }
    APPLIED = 1;
}
