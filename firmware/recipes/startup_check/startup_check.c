// Stored byte +1 of a picture record picks one of 11 entries of the 1D table list at 0x3e6500 and no stock code bounds it
// on the way there: preset ComfortView, Color Temp. or Color Space then loads through a wild pointer. The stock sanitiser
// clamps it for input 0 only, so clamp all sixteen records before it runs. 2 is the first-boot default (the linear table).

#include <stdint.h>

#define SETTINGS_POINTER 0x3bfd70u
#define PICTURE_RECORDS 0x1cebu
#define INPUT_STRIDE 0x8cu
#define WINDOW_STRIDE 0x23u
#define TABLE_SELECT 1u
#define LAST_TABLE 2u
// Per-input brightness (normal, Color Space 2, ComfortView) and the 16 contrast bytes. Stock takes a stored value above
// 100 as it is.
#define FULL_SCALE 100u
#define CONTRAST 0x1f1bu
#define CONTRAST_BYTES 16u

static void limit(uint8_t *byte, uint8_t last)
{
    if (*byte > last) {
        *byte = last;
    }
}

void clamp_record_select(void)
{
    uint8_t *settings = *(uint8_t **)SETTINGS_POINTER;
    for (uint32_t input = 0; input < 4; input++) {
        for (uint32_t window = 0; window < 4; window++) {
            limit(settings + PICTURE_RECORDS + input * INPUT_STRIDE + window * WINDOW_STRIDE + TABLE_SELECT, LAST_TABLE);
        }
        limit(settings + 0x0c89u + input, FULL_SCALE);
        limit(settings + 0x0c99u + input, FULL_SCALE);
        limit(settings + 0x0ce4u + input, FULL_SCALE);
    }
    for (uint32_t at = 0; at < CONTRAST_BYTES; at++) {
        limit(settings + CONTRAST + at, FULL_SCALE);
    }
}
