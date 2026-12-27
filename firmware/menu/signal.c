/* The Signal screen: what the firmware holds about the main window's source. Read only: nothing here changes a setting,
 * a register or stock RAM. A field with no reading that was checked in the emulator is not shown. The rows are read
 * again twice a second while the screen is up. */
#include "menu.h"

#define WINDOW0 0x004ed96cu /* stride 0xa0 */
#define SOURCES 0x003bef14u /* the port records: 0 DP, 1 mDP, 2 HDMI 1, 3 HDMI 2; stride 0x60 */
#define DP_RECORDS 0x00487af0u /* per DP receiver (ports 0 and 1), stride 0x70 */
#define UI_STATE (*(volatile const uint8_t *)0x0046e088u)
#define UI_OTHERS 0x22u /* the menu is up with the focus in Others, where our list is */
#define SETTINGS (*(const uint32_t *)0x003bfd70u)
#define HDR_ACTIVE (*(volatile const uint8_t *)0x00473650u)
#define HDR_EOTF (*(volatile const uint8_t *)0x004736cbu) /* the applied metadata record: 2 PQ, 3 HLG */
#define REFRESH_FROM_MODE_A (*(volatile const uint8_t *)0x0046bb8au)
#define REFRESH_FROM_MODE_B (*(volatile const uint8_t *)0x0046baf0u)
#define DP_RX(rx, offset) (0x160440u + (rx)*0x900u + (offset)) /* link rate code, lane count */
#define HDMI_GCP(rx) (0x17302bu + (rx)*0x200u)                  /* bits 3..0: colour depth */
#define REFRESH_MS 500u
#define TEXT 28u

#define BYTE(at) (*(volatile const uint8_t *)(at))
#define HALF(at) (*(volatile const uint16_t *)(at))
#define WORD(at) (*(volatile const uint32_t *)(at))

extern uint32_t fw_riu_read(uint32_t reg);
extern uint32_t fw_capture_width(uint32_t engine);
extern uint32_t fw_capture_height(uint32_t engine);
extern uint32_t fw_mode_refresh(uint32_t port); /* the matched mode's refresh, 0.1 Hz */
extern uint32_t fw_freesync_active(uint32_t port_id);

struct lines {
    uint32_t count;
    char text[ROWS][TEXT];
};
static struct lines shown, was; /* not on the main loop's stack */
static uint32_t read_at;

static char *line(struct lines *l, const char *text) { return put(l->text[l->count++], text); }

/* Modes (and two stock flags) for which stock's Display Info shows 1920 x 1080 and the mode table's refresh. */
static uint32_t fixed_1080(uint32_t record) {
    const uint32_t mode = BYTE(record + 0x24);
    return mode == 0x46 || mode == 0x47 || REFRESH_FROM_MODE_A || REFRESH_FROM_MODE_B;
}

/* Size and refresh as stock's Display Info routine (0x25c6e4) takes them. 0: not known. */
static uint32_t refresh_hz(uint32_t port, uint32_t record) {
    const uint32_t mode = BYTE(record + 0x24);
    if (mode == 0x15)
        return 75;
    if (mode == 8 || fixed_1080(record))
        return (fw_mode_refresh(port) + 5u) / 10u;
    const uint32_t period = HALF(record + 0x1e), total = HALF(record + 0x20);
    if (!period || !total)
        return 0;
    const uint32_t rate = (120000u + period / 2u) / period; /* line rate, 100 Hz */
    return ((rate * 1000u + total / 2u) / total + 5u) / 10u;
}

/* The input's size as stock's Display Info takes it; `interlaced` doubles the height. */
void source_size(uint32_t record, uint32_t *w, uint32_t *h, uint32_t *interlaced) {
    const uint32_t mode = BYTE(record + 0x24);
    uint32_t width, height;
    *interlaced = 0;
    if (fixed_1080(record)) {
        width = 1920, height = 1080;
    } else if (mode == 0x15) {
        width = 1152, height = 864;
    } else if (mode == 0x2e) {
        width = 1360, height = 768;
    } else {
        if (WORD(record + 4) == 1 || BYTE(record + 0x1c) & 0x10u) {
            const uint32_t window = WINDOW0 + 0xa0u * BYTE(SETTINGS + 0xc57);
            width = HALF(window + 0xc), height = HALF(window + 0xe);
        } else {
            width = fw_capture_width(BYTE(record + 0xc));
            height = fw_capture_height(BYTE(record + 0xc));
        }
        if (BYTE(record + 0x44))
            height *= 2u, *interlaced = 1;
    }
    *w = width;
    *h = height;
}

static void size_lines(struct lines *l, uint32_t port, uint32_t record) {
    uint32_t width, height, interlaced;
    source_size(record, &width, &height, &interlaced);
    if (width && height) {
        char *at = put_number(line(l, "Size: "), width);
        put_number(put(at, " x "), height);
    }
    const uint32_t hz = refresh_hz(port, record);
    if (hz)
        put(put_number(line(l, "Refresh: "), hz), " Hz");
}

/* Bits per colour, 0: the firmware holds nothing that says. */
static uint32_t depth(uint32_t port, uint32_t format) {
    static const uint8_t bits[] = {6, 8, 10, 12, 16, 0, 0, 0};
    if (port < 2)
        return bits[BYTE(DP_RECORDS + 0x70u * port + 0x38) & 7u];
    if (format == 1)
        return 0; /* HDMI 4:2:2 travels in a fixed 12-bit container */
    const uint32_t code = fw_riu_read(HDMI_GCP(port - 2u)) & 15u;
    return code >= 4 && code <= 7 ? bits[code - 3u] : 0;
}

static void link_line(struct lines *l, uint32_t rx) {
    static const char *const rates[] = {"1.62", "2.7", "5.4", "8.1"};
    const uint32_t code = fw_riu_read(DP_RX(rx, 0)), lanes = fw_riu_read(DP_RX(rx, 1)) & 7u;
    const uint32_t rate = code == 6 ? 0 : code == 10 ? 1 : code == 20 ? 2 : code == 30 ? 3 : 4;
    if (rate > 3 || (lanes != 1 && lanes != 2 && lanes != 4))
        return;
    char *at = put_number(line(l, "Link: "), lanes);
    put(put(put(at, " x "), rates[rate]), " Gbit/s");
}

static void read_lines(struct lines *l) {
    static const char *const inputs[] = {"DP", "mDP", "HDMI 1", "HDMI 2"};
    static const char *const formats[] = {"RGB", "YCbCr 4:2:2", "YCbCr 4:4:4", "YCbCr 4:2:0"};
    const uint32_t port = BYTE(WINDOW0 + 0x28);
    uint32_t *words = (uint32_t *)l;
    for (uint32_t i = 0; i < sizeof *l / 4u; i++)
        words[i] = 0;
    if (port > 3) {
        line(l, "No signal");
        return;
    }
    put(line(l, "Input: "), inputs[port]);
    const uint32_t record = SOURCES + 0x60u * port;
    /* state 4: classified; bits 2, 3, 5 of the flags: fault or a mode the firmware refuses */
    if (WORD(record + 8) != 4 || BYTE(record + 0x1c) & 0x2cu) {
        line(l, "No signal");
        return;
    }
    size_lines(l, port, record);
    const uint32_t format = WORD(WINDOW0 + 0x50), range = WORD(WINDOW0 + 0x54);
    if (format < 4)
        put(line(l, "Colour: "), formats[format]);
    if (range < 2)
        put(line(l, "Range: "), range ? "Full" : "Limited");
    const uint32_t bits = depth(port, format);
    if (bits)
        put(put_number(line(l, "Depth: "), bits), " bit");
    const uint32_t eotf = HDR_EOTF;
    if (!HDR_ACTIVE)
        line(l, "Monitor HDR: Off");
    else
        put(line(l, "Monitor HDR: "), eotf == 2 ? "PQ" : eotf == 3 ? "HLG" : "On");
    if (port < 2)
        link_line(l, port);
    put(line(l, "FreeSync: "), fw_freesync_active(WORD(record)) ? "On" : "Off");
}

void signal_read(void) {
    read_lines(&shown);
    read_at = fw_get_tick();
}

uint32_t signal_rows(void) { return shown.count; }

void signal_text(uint32_t row, char *out) { put(out, shown.text[row]); }

/* On every main loop pass: while the screen is up, follow the source. */
void signal_tick(void) {
    /* Stock closes the menu without telling us and leaves our tables and shown bits: the state and focus say. */
    const uint32_t at = stock_focus_window;
    if (screen != SCREEN_SIGNAL || !live() || !page_active() || UI_STATE != UI_OTHERS || at <= LIST || at >= NEW_COUNT)
        return;
    if (fw_get_tick() - read_at < REFRESH_MS)
        return;
    const uint32_t *from = (const uint32_t *)&shown;
    uint32_t *to = (uint32_t *)&was, changed = 0;
    for (uint32_t i = 0; i < sizeof was / 4u; i++)
        to[i] = from[i];
    signal_read();
    for (uint32_t i = 0; i < sizeof was / 4u; i++)
        changed |= to[i] ^ from[i];
    if (!changed)
        return;
    if (was.count == shown.count) {
        page_redraw();
        return;
    }
    const uint32_t focus = stock_focus_window, row = focus > LIST && focus < NEW_COUNT ? (focus - LIST - 1u) / 2u : 0u;
    screen_show(SCREEN_SIGNAL, row < shown.count ? row : shown.count - 1u);
}
