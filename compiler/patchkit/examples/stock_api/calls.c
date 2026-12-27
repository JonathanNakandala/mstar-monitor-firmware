/* Calls the typed stock functions of stock_up2718q.h from C built by our clang; verify_api.py runs each test_* function in the
 * emulator from the main-loop state and checks what stock received, what it returned and what it wrote. Emulator only.
 * OUT[] is free application heap used as a result array (the patch cave itself cannot be written). */
#include "stock_up2718q.h"

#define OUT ((volatile uint32_t *)0x5f0000u)
#define LIST 175u   /* page 1: list container of the Display panel */
#define ROW 176u    /* its first row */

static const uint16_t text[] = {'F', 'W', ' ', '*', 0};

/* What the page 1 opener does to the page globals, without its drawing (too long for one test call). */
void open_page_1(void) {
    stock_ui_page = 1;
    stock_page_window_list = stock_osd_tables[1].windows;
    stock_page_window_count = stock_osd_tables[1].window_count;
    stock_page_positions = stock_page_position_tables[1];
    stock_page_styles = stock_page_style_tables[1];
    stock_page_alpha_list = stock_osd_tables[1].alpha_list;
    OUT[20] = stock_page_state_build();
}

void test_window(void) {
    struct stock_osd_rect rect;
    open_page_1();
    OUT[0] = stock_ui_page;
    OUT[1] = (uint32_t)stock_page_window_list;
    OUT[2] = stock_page_window_count;
    OUT[3] = (uint32_t)stock_page_positions;
    OUT[4] = stock_window_show(LIST, 1);
    OUT[5] = (stock_shown_window_bits[ROW >> 5] >> (ROW & 31)) & 1u;
    OUT[6] = stock_window_show(0xffff, 1);
    OUT[7] = stock_window_move(ROW, 1234, 567);
    stock_window_rect_get(ROW, &rect);
    OUT[8] = (uint16_t)rect.x | (uint32_t)(uint16_t)rect.y << 16;
    OUT[9] = (uint16_t)stock_window_rects[ROW].x | (uint32_t)(uint16_t)stock_window_rects[ROW].y << 16;
    OUT[10] = stock_window_move(0x7d0, 1, 1);
    OUT[11] = stock_window_focus_set(ROW);
    OUT[12] = stock_window_focus_get();
    OUT[13] = stock_focus_window;
    OUT[14] = stock_window_show(LIST, 0);
    OUT[15] = (stock_shown_window_bits[ROW >> 5] >> (ROW & 31)) & 1u;
    OUT[16] = stock_window_focus_set(ROW); /* hidden now: refused */
}

void test_draw(void) {
    struct stock_osd_text_record record = {0};
    struct stock_osd_rect rect = {321, 123, 45, 67};
    const uint8_t buffer = 0;
    struct stock_osd_draw_context context = {0};
    stock_text_record_load(54, &record);
    OUT[0] = record.font | (uint32_t)record.attr[3] << 8;
    OUT[1] = record.argb;
    OUT[2] = (uint32_t)record.attr[0] | (uint32_t)record.attr[1] << 8 | (uint32_t)record.attr[2] << 16;
    record.text = text;
    stock_ui_page = 0;
    OUT[3] = stock_text_colour_for_state(187, 2, 0x11223344u);
    stock_ui_page = 1;
    record.argb = 0xff123456u;
    context.clip = &rect;
    stock_osd_fill_surface_rect(&buffer, 0xff00ff00u, &rect);
    stock_osd_draw_primitive(6, &record, &context, &rect);
    OUT[4] = 1;
}

void test_heap_time(void) {
    uint32_t *a = stock_heap_alloc(64), *b = stock_heap_alloc(4096);
    OUT[0] = (uint32_t)a;
    OUT[1] = (uint32_t)b;
    a[15] = 0xa5a5a5a5u;
    b[1023] = 0x5a5a5a5au;
    OUT[2] = a[15] ^ b[1023];
    const uint32_t before = stock_time_ms();
    stock_task_delay_ms(25);
    OUT[3] = stock_time_ms() - before;
    OUT[4] = stock_tick_ms - before;
    stock_delay_busy_us(7);
    stock_dcache_flush(a, 64);
}

void test_memory(void) {
    static const char word[] = "indicator";
    char copy[16];
    stock_memset(copy, 0x2a, sizeof copy);
    stock_memcpy(copy, word, sizeof word);
    OUT[0] = stock_strlen(copy);
    OUT[1] = (uint8_t)copy[15];
    OUT[2] = stock_flash_read(0x32080, copy, 8);
    OUT[3] = *(const volatile uint32_t *)copy;
    stock_memset(copy, 0, sizeof copy);
    OUT[4] = stock_flash_read_wrapper(0x32080, 8, copy);
    OUT[5] = *(const volatile uint32_t *)copy;
}

/* many values live across stock calls: the compiler keeps them in the registers it believes stock preserves */
void test_live(uint32_t seed) {
    uint32_t v[14];
    for (unsigned i = 0; i < 14; i++)
        v[i] = *(const volatile uint32_t *)(0x5f1000u + 4 * i) + seed * (i + 1);
    register uint32_t a = v[0], b = v[1], c = v[2], d = v[3], e = v[4], f = v[5], g = v[6], h = v[7], i = v[8], j = v[9], k = v[10],
                      l = v[11], m = v[12], n = v[13];
    open_page_1();
    stock_window_show(LIST, 1);
    stock_window_move(ROW, 100, 200);
    stock_window_focus_set(ROW);
    OUT[0] = a; OUT[1] = b; OUT[2] = c; OUT[3] = d; OUT[4] = e; OUT[5] = f; OUT[6] = g;
    OUT[7] = h; OUT[8] = i; OUT[9] = j; OUT[10] = k; OUT[11] = l; OUT[12] = m; OUT[13] = n;
}
