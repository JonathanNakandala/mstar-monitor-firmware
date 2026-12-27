/* Limited-range RGB in HDR, Dell UP2718Q. What stock does and what this changes: patch.toml. */
#include <stdint.h>

#define WINDOW_WORD(window, at) (*(volatile uint32_t *)(uintptr_t)(0x4ed96cu + 0xa0u * (window) + (at)))
#define YUV_PATH 0x4cu /* HDR sets it: the picture goes on as YCbCr */
#define FORMAT 0x50u   /* 0 RGB (the source's, or the Input Color Format choice) */
#define RANGE 0x54u    /* 0 limited, 1 full or unstated */

#define FW_PORT_OF ((uint32_t (*)(uint32_t))0x2b4d2au)
#define FW_PACKET ((void (*)(uint32_t *, uint32_t))0x21201au)       /* info[0]: the format the source signals */
#define FW_INPUT_MATRIX ((void (*)(uint32_t, uint32_t, uint32_t))0x20aa43u) /* window, 0, on */

void range_after(uint32_t window, uint32_t enable) {
    if (!(enable & 0xffu) || WINDOW_WORD(window, FORMAT) != 0 || WINDOW_WORD(window, RANGE) != 0)
        return;
    uint32_t info[4];
    FW_PACKET(info, FW_PORT_OF(window));
    if (info[0] != 0) /* a YCbCr source forced to RGB in the menu: stock's HDR block handles it as YCbCr */
        return;
    /* With the YCbCr-path word at 0 the stock routine picks the limited-to-full set, not an RGB-to-YCbCr one. */
    const uint32_t yuv = WINDOW_WORD(window, YUV_PATH);
    WINDOW_WORD(window, YUV_PATH) = 0;
    FW_INPUT_MATRIX(window, 0, 1);
    WINDOW_WORD(window, YUV_PATH) = yuv;
}
