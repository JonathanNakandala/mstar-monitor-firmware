/* How the dimming code (recipes/dimming/dimming.c) takes its two choices in this block: from the Backlight settings,
 * resolved for the picture on screen (backlight.c). Both answer 0 once the manager stops calling. */
#include "block.h"
uint32_t backlight_fast(void);
uint32_t backlight_boost(void);
void modes_calibrated_zones(const uint8_t *blocks, uint16_t *zones);
#define DIM_FASTER() backlight_fast()
#define DIM_BOOSTING() backlight_boost()
static volatile uint32_t dim_unused_word; /* the recipe's menu routine, not called here */
#define MODE_WORD dim_unused_word
