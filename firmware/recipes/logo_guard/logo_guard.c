// A damaged or half-written boot logo partition (0880) must not hang the boot. Tried in the emulator only.
//
// Stock decompresses 0880 and then reads a bitmap count from the result buffer with no bound, even when the
// decompression failed (the count is then whatever DRAM holds), and it never looks at the partition CRC-16. This wraps
// partition_load (0x29e239). For 0880 only: the count is zeroed first, and the partition is read and its CRC-16 checked
// before the stock decoder sees it. On a mismatch the load is reported as failed: stock skips the copy, the
// registration finds no bitmaps and the boot goes on without a logo. Every other partition goes straight to stock.

#include <stdint.h>

#include "stock_up2718q.h"

struct partition_info {
    uint16_t id;
    uint16_t reserved;
    uint32_t flash_offset;
    uint32_t length;
};

#define LOGO_PARTITION 0x880u
// Bitmap count of the loaded 0880 container: resource buffer 0x09881000 (uncached alias) + 0x40.
#define LOGO_COUNT (*(volatile uint16_t *)0x89881040u)

uint32_t orig_fn_29e239(const struct partition_info *info, void *destination, const uint8_t *stream, void *work);

// CRC-16, polynomial 0x8005, seed 0, not reflected; table of the sixteen 4-bit steps.
static const uint16_t crc_step[16] = {0x0000, 0x8005, 0x800f, 0x000a, 0x801b, 0x001e, 0x0014, 0x8011,
                                      0x8033, 0x0036, 0x003c, 0x8039, 0x0028, 0x802d, 0x8027, 0x0022};

static uint32_t crc16_byte(uint32_t crc, uint32_t byte)
{
    crc = ((crc << 4) ^ crc_step[((crc >> 12) ^ (byte >> 4)) & 15u]) & 0xffffu;
    return ((crc << 4) ^ crc_step[((crc >> 12) ^ byte) & 15u]) & 0xffffu;
}

// The last two bytes of a partition are the big-endian CRC-16 of all bytes before them.
static int stream_intact(const uint8_t *stream, uint32_t length)
{
    const uint32_t *words = (const uint32_t *)stream; // the buffer is uncached: read it a word at a time
    uint32_t body = length - 2u;
    uint32_t crc = 0;
    uint32_t at = 0;
    for (; at + 4u <= body; at += 4u) {
        uint32_t word = words[at / 4u]; // little endian: the first byte is the low one
        crc = crc16_byte(crc, word & 0xffu);
        crc = crc16_byte(crc, (word >> 8) & 0xffu);
        crc = crc16_byte(crc, (word >> 16) & 0xffu);
        crc = crc16_byte(crc, word >> 24);
    }
    for (; at < body; at++) {
        crc = crc16_byte(crc, stream[at]);
    }
    return crc == (((uint32_t)stream[body] << 8) | stream[body + 1u]);
}

uint32_t logo_load_guard(const struct partition_info *info, void *destination, uint8_t *stream, void *work)
{
    if (info->id == LOGO_PARTITION) {
        LOGO_COUNT = 0;
        stock_flash_read(info->flash_offset, stream, info->length);
        if (!stream_intact(stream, info->length)) {
            return 0;
        }
    }
    return orig_fn_29e239(info, destination, stream, work);
}
