/* A 3D table received over DDC/CI: the transfer, its checks and the copy in force (cube.c). RAM only. The table goes to
 * the scaler through cal.c's choice and stock's own HDR table download, never through a register of ours. */
#ifndef LIVECAL_CUBE_H
#define LIVECAL_CUBE_H

#include <stdint.h>

#define CUBE_WORDS (4944u * 3u)          /* the points of stock's download, three words each */
#define CUBE_BYTES (CUBE_WORDS * 2u)     /* coding 0: the words, little-endian */
#define CUBE_OFFSETS CUBE_WORDS          /* coding 1: one signed byte a word, CUBE_STEP apiece, from stock's identity */
#define CUBE_STEP 128                    /* half an 8-bit step of the 16-bit words: the error is at most a quarter */
#define CUBE_LIMIT 0x3200                /* a word may be this far from identity anywhere (about 20 %), as CAL_LIMIT */
#define CUBE_BRIGHT 28032                /* half the signal (PQ 0.5, about 92 cd/m2) in steps of the first word */
enum cube_coding { CUBE_FULL, CUBE_PACKED };
#ifndef CUBE_IDENTITY /* stock's identity table, three words of 32 bits a point; the host tests have their own */
#define CUBE_IDENTITY ((const uint32_t *)0x004007d8u)
#endif

/* What a message may choose (0..CUBE_CHOOSE_SENT): off, the four built-in tests in the menu's order, the sent table. */
#define CUBE_CHOOSE_SENT 5u
#define CUBE_WITH_MODE 1u /* flag: also under our Reference modes, which the menu's rows do not allow */

/* The rule for one point, sent or stored: `value` its three words (Y, Cb, Cr), `same` stock's. Padding is exactly zero.
 * Past CUBE_LIMIT a point may only get darker or less saturated, and only if its strongest channel is bright before and
 * after. That is what bringing highlights down to the panel's range needs. The menu is added after the table (seen on
 * a monitor), so no table can hide it. */
uint32_t cube_point_good(const int32_t *value, const uint32_t *same);

uint32_t cube_begin(uint32_t coding, uint32_t crc); /* DL_E_* */
uint32_t cube_data(uint32_t offset, const uint8_t *from, uint32_t count);
uint32_t cube_commit(uint32_t crc);
void cube_release(void);          /* the transfer is abandoned and the sent table forgotten */
uint32_t cube_generation(void);   /* of the sent table in force; 0: none */
void cube_expand(uint32_t *words); /* ... as stock's download takes it */
uint32_t cube_pack(uint8_t *to);                 /* 1: the sent table, packed as keep.c holds it, is in `to` */

/* The page (cube.c fills bytes 6..12 and the flags of the transfer). */
#define CUBE_F_RECEIVING 1u
#define CUBE_F_PACKED 2u
#define CUBE_F_SENT 4u
#define CUBE_F_REGISTERS 8u /* bytes 14 and 15 were read */
#define CUBE_F_NO_MEMORY 16u
void cube_page(uint8_t *reply);

/* cal.c */
struct cube_view {
    uint8_t choice, by_message, with_mode, reason, taken, downloads;
};
uint32_t live_cal_select(uint32_t what, uint32_t flags); /* DL_E_* */
void live_cal_release(void);                              /* what a message chose goes back to Stock */
void live_cal_view(struct cube_view *v);
/* stages.c: 7A:02 and 7A:04 of pipe 1, read only and only while stock's HDR processing is on; 0: not read. */
uint32_t live_download_bits(uint8_t *out);

#endif
