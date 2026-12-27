/* The messages of the live build. Opcode B5, the framing, chunk size and arming of developer mode (devload/frame.c).
 *
 *     B5 00                      status
 *     B5 01 base(1) crc(4)       begin: base 0 the defaults, 1 the data in force; the CRC the finished block will have
 *     B5 02 offset(2) 1..24 bytes
 *     B5 03 crc(4)               commit
 *     B5 04                      drop: the data stored in flash again, or none
 *     B5 05                      drop, and every feature off, as the menu's Back to stock
 *     B5 06 stages(1) strength(1) test switches by hand, LS_* of live.h; all off with 0. They replace the switches of the
 *                                 data (below) until stock loads its tables again; then the data's are back
 *
 *     B5 07 page(1)              the menu's settings (page 0), what runs here (page 1), the switches (page 2), or the
 *                                3D table of the data (page 4)
 *     B5 08 setting(1) value(1)  sets one, LV_* of live.h; answers with page 0
 *
 * The 3D table (cube.h, cube.c, menu/cal.c); each answers with page 3:
 *     B5 09 what(1) flags(1)     0 off, 1..4 the menu's tests, 5 the sent table; flag 1: also under a Reference mode
 *     B5 0a coding(1) crc(4)     begin a table: coding 0 the words, 1 offsets; the CRC-32 of the bytes of that coding
 *     B5 0b offset(2) 1..24 bytes
 *     B5 0c crc(4)               commit
 *     B5 0d entry(1)             keep the sent table for Reference (0) or zoned (1), for a block that names it
 * Drop (04), Back to stock (05) and the end of the session forget the sent table and what a message chose.
 *
 * Every number is big-endian. The reply is 16 bytes, but for 07 and 08 (below): B5, error, state | data version << 4,
 * mode | HDR on << 3 | mode on screen << 4 | its data applied << 5, source | start mode << 4, loads of stock's tables since
 * the data changed (255: that many or more), bytes received(2), CRC in force(4), commits(2), Look | strength << 2, the switches,
 * the state of saturation and hue, and of the backlight (LS_*).
 *
 * Data goes into the scratch copy (store.c). Chunks may come in any order and more than once; one that is lost or wrong
 * shows in the CRC at the commit. Until a commit has passed every check the data in force is not touched. A commit whose
 * reply was lost can be sent again: it answers "ok" while that data is in force.
 *
 * Page 0: B5, error, E0, the seven settings, why the backlight rows are greyed (2 bits each), what is in force (LV_F_*), LS_*,
 * strength, other features (LV_O_*), mode on screen | mode of stock's last load << 4. settings.c.
 * Page 1: B5, error, E1, build, copy, sequence(4), hook groups written(4), stock's Smart HDR (80 Normal, 90 Vivid), stock's
 * preset type, start flags. live_glue.c.
 * Page 2: B5, error, E2, the data's switches and strength for Reference, Reference zoned, Pleasing (6), LS_* in force,
 * strength in force, 1 if a message set them, mode on screen, three 0.
 * Page 3: B5, error, E3, choice | by message << 3 | under a mode << 4, why (cal.h R_*), what the last download took (cal_load.h
 * HOLDS_*), CUBE_F_*, bytes received(2), CRC of the sent table(4; 0: none), downloads of ours(1), 7A:02, 7A:04.
 * Page 4: B5, error, E4, state (live.h LC_T_*), why copy A and copy B gave no table (LC_W_*), what the last download took
 * (cal_load.h HOLDS_*), why (cal.h R_*), source, CRC of the table of the mode on screen(4; 0: none; Reference's outside
 * the two modes), downloads of ours(1), tables held (bits 0, 1) | named by the data (bits 4, 5), 0.
 * A block naming a table (`cubes`) is committed only if that table is held, was kept (0d) or is the sent one: else 5.
 * Reading any page changes nothing; only 08 and 09 to 0c do. */
#include "block.h"
#include "cube.h"
#include "devload.h"

static void forget(void) {
    live_stages_release();
    live_cal_release();
    cube_release();
    if (store_source() == LC_LIVE) { /* data that was only lent goes with the permission */
        store_flash_load();
        live_changed();
    }
}
#define DL_FORGET(d)                             \
    do {                                         \
        (d)->received = (d)->expected_crc = 0;   \
        forget();                                \
    } while (0)
#define DL_NEW_SESSION(d) ((d)->received = (d)->commits = 0)
#include "../devload/frame.c"

static uint32_t commit(struct dl *d, uint32_t crc) {
    if (d->state != DL_RECEIVING)
        return store_source() == LC_LIVE && store_crc() == crc ? DL_E_NONE : DL_E_STATE;
    d->state = DL_ARMED;
    const uint32_t done = crc == d->expected_crc ? store_commit(crc) : LC_COMMIT_BAD;
    if (done != LC_COMMIT_OK)
        return done == LC_COMMIT_NO_TABLE ? DL_E_ORDER : DL_E_CRC;
    d->commits++;
    live_changed();
    return DL_E_NONE;
}

/* `data` is the opcode byte onwards, `n` bytes of it. */
static uint32_t run_command(struct dl *d, const uint8_t *data, uint32_t n) {
    static const uint8_t wanted[] = {[LC_C_STATUS] = 0, [LC_C_BEGIN] = 5, [LC_C_COMMIT] = 4, [LC_C_DROP] = 0,
                                     [LC_C_STOCK] = 0, [LC_C_STAGES] = 2,
                                     [LC_C_GET] = 1, [LC_C_SET] = 2, [LC_C_CUBE_SELECT] = 2,
                                     [LC_C_CUBE_BEGIN] = 5, [LC_C_CUBE_COMMIT] = 4,
                                     [LC_C_CUBE_KEEP] = 1};
    const uint8_t *arg = data + 2;
    const uint32_t args = n - 2, command = data[1];
    if (command > LC_C_CUBE_KEEP)
        return DL_E_COMMAND;
    if (command == LC_C_CUBE_DATA) {
        if (args < 3 || args > 2 + DL_CHUNK_MAX)
            return DL_E_FRAME;
        return cube_data(get(arg, 2), arg + 2, args - 2);
    }
    if (command == LC_C_DATA) {
        if (d->state != DL_RECEIVING)
            return DL_E_STATE;
        if (args < 3 || args > 2 + DL_CHUNK_MAX)
            return DL_E_FRAME;
        const uint32_t offset = get(arg, 2), count = args - 2;
        if (offset >= LC_BYTES || count > LC_BYTES - offset)
            return DL_E_SIZE;
        store_write(offset, arg + 2, count);
        d->received += count;
        return DL_E_NONE;
    }
    if (args != wanted[command])
        return DL_E_FRAME;
    switch (command) {
    case LC_C_BEGIN:
        d->state = DL_ARMED;
        d->received = 0;
        if (store_loading())
            return DL_E_STATE;
        if (!store_begin(arg[0]))
            return DL_E_ABI;
        d->expected_crc = get(arg + 1, 4);
        d->state = DL_RECEIVING;
        return DL_E_NONE;
    case LC_C_COMMIT:
        return commit(d, get(arg, 4));
    case LC_C_DROP:
    case LC_C_STOCK:
        d->state = DL_ARMED;
        live_cal_release();
        cube_release();
        store_flash_load();
        live_changed();
        if (command == LC_C_STOCK)
            live_stock();
        return DL_E_NONE;
    case LC_C_STAGES:
        return live_stages_set(arg[0], arg[1]) ? DL_E_NONE : DL_E_STATE;
    case LC_C_GET:
        return arg[0] > 4u ? DL_E_SIZE : DL_E_NONE;
    case LC_C_SET:
        return live_setting_set(arg[0], arg[1]);
    case LC_C_CUBE_SELECT:
        return live_cal_select(arg[0], arg[1]);
    case LC_C_CUBE_BEGIN:
        return cube_begin(arg[0], get(arg + 1, 4));
    case LC_C_CUBE_COMMIT:
        return cube_commit(get(arg, 4));
    case LC_C_CUBE_KEEP:
        return store_table_stage(arg[0]);
    default:
        return DL_E_NONE;
    }
}

static void live_cube_page(uint8_t *reply) {
    struct cube_view v;
    live_cal_view(&v);
    reply[2] = LV_PAGE_CUBE;
    reply[3] = (uint8_t)(v.choice | v.by_message << 3 | v.with_mode << 4);
    reply[4] = v.reason;
    reply[5] = v.taken;
    cube_page(reply);
    reply[13] = v.downloads;
    reply[14] = reply[15] = 0;
    if (live_download_bits(reply + 14))
        reply[6] |= CUBE_F_REGISTERS;
}

static void live_stored_page(uint8_t *reply) {
    struct cube_view v;
    live_cal_view(&v);
    reply[2] = LV_PAGE_STORED;
    store_table_page(hdr_mode(), reply);
    reply[6] = v.taken;
    reply[7] = v.reason;
    reply[13] = v.downloads;
    reply[15] = 0;
}

void live_switches_page(uint8_t *reply) {
    reply[2] = LV_PAGE_SWITCHES;
    for (uint32_t i = 0; i < LC_ENTRIES; i++) {
        const struct lc_switches s = store_switches(HDR_REFERENCE + i);
        reply[3 + 2 * i] = s.on;
        reply[4 + 2 * i] = s.strength;
    }
    reply[9] = (uint8_t)live_stages;
    reply[10] = (uint8_t)live_strength;
    reply[11] = (uint8_t)live_stages_manual;
    reply[12] = (uint8_t)hdr_on_screen();
    reply[13] = reply[14] = reply[15] = 0;
}

uint32_t dl_command(struct dl *d, const uint8_t *frame, uint32_t frame_bytes, uint8_t *reply, uint32_t now) {
    const uint32_t n = frame_length(d->state, frame, frame_bytes);
    if (!n)
        return 0;
    uint32_t error = DL_E_FRAME;
    if (!frame_fault(frame, n)) {
        d->last_command = now;
        error = run_command(d, frame + 1, n);
    }
    const uint32_t cube = frame[2] >= LC_C_CUBE_SELECT && frame[2] <= LC_C_CUBE_KEEP;
    if (error != DL_E_FRAME && (frame[2] == LC_C_GET || frame[2] == LC_C_SET || cube)) {
        reply[0] = DL_OPCODE;
        reply[1] = (uint8_t)error;
        if (cube || (frame[2] == LC_C_GET && frame[3] == 3u))
            live_cube_page(reply);
        else if (frame[2] == LC_C_GET && frame[3] == 1u)
            live_identity_page(reply);
        else if (frame[2] == LC_C_GET && frame[3] == 2u)
            live_switches_page(reply);
        else if (frame[2] == LC_C_GET && frame[3] == 4u)
            live_stored_page(reply);
        else
            live_settings_page(reply);
        return 16;
    }
    struct live_view v;
    live_look(&v);
    const uint32_t crc = store_crc();
    reply[0] = DL_OPCODE;
    reply[1] = (uint8_t)error;
    reply[2] = (uint8_t)(d->state | LC_VERSION << 4);
    reply[3] = (uint8_t)(v.mode | (v.hdr ? 8u : 0) | (v.shown ? 16u : 0) | (v.shown && crc && v.applied == crc ? 32u : 0));
    reply[4] = (uint8_t)(store_source() | store_start_mode() << 4);
    reply[5] = (uint8_t)(v.loads > 255u ? 255u : v.loads);
    reply[6] = (uint8_t)(d->received >> 8);
    reply[7] = (uint8_t)d->received;
    put32(reply + 8, crc);
    reply[12] = (uint8_t)(d->commits >> 8);
    reply[13] = (uint8_t)d->commits;
    reply[14] = (uint8_t)(v.look | live_strength << 2);
    reply[15] = (uint8_t)(live_stages_status() | v.backlight);
    return 16;
}
