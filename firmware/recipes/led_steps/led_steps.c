/* Finer backlight steps for the Dell UP2718Q by mixing neighbouring zones. Tried in the emulator only.
 *
 * Stock sends duty >> 4 (0..100) to each LED channel. The wire slot is two bytes per channel and stock always sends 0
 * in the second; what the driver chip would do with anything else there is unknown (it could read it as a high byte and
 * exceed the duty cap), so the second byte is left alone. Instead a 2x2 zone pattern sends duty >> 4 or one more, so
 * that the light the diffuser mixes is a quarter step finer. The pattern is fixed: a still picture gives a still
 * backlight, no temporal flicker.
 *
 * Limits kept, per update: each byte <= (duty + 15) >> 4 <= 100; the sum of bytes x 16 <= the sum of stock's duties,
 * which stock has already held to its power budget. Zones below duty 16 stay off, as stock. */
#include <stdint.h>

#define ZONES_X 24u

#define MODE_WORD (*(volatile uint32_t *)0x00533564u)
#define APPLIED (*(volatile uint32_t *)0x0053356cu)
#define MODE_ON 0x46494e31u

#define FALLBACK (*(volatile const uint8_t *)0x0046bb8eu) /* 1 in the thermal fallback: stock bytes there */

/* Keeps the stock scheduler sending after the choice changed, also when nothing else would update the LEDs. */
uint32_t steps_need_update(uint32_t changed) { return changed | ((MODE_WORD == MODE_ON) != (APPLIED == MODE_ON)); }

/* `duty`: the duty per zone, about to be packed. `test_mode`: non-zero in the factory backlight test modes. */
void led_steps(uint16_t *duty, uint32_t count, uint32_t test_mode) {
    const uint32_t mode = MODE_WORD;
    APPLIED = mode == MODE_ON ? MODE_ON : 0;
    if (mode != MODE_ON || test_mode != 0 || FALLBACK == 1)
        return;
    uint32_t balance = 0, x = 0, odd_row = 0;
    for (uint32_t z = 0; z < count; z++) {
        const uint32_t d = duty[z];
        balance += d;
        if (d >= 16) {
            /* thresholds of the 2x2 cell: 0 8 / 12 4 */
            const uint32_t threshold = odd_row ? ((x & 1) ? 4 : 12) : ((x & 1) ? 8 : 0);
            uint32_t byte = (d + threshold) >> 4;
            if (byte * 16 > balance)
                byte = d >> 4;
            balance -= byte * 16;
            duty[z] = (uint16_t)(byte << 4);
        }
        if (++x == ZONES_X) {
            x = 0;
            odd_row ^= 1;
        }
    }
}
