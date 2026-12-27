/* A selectable "Patch test: Off/On" row under "Reset Display" in the Display panel. The value lives in RAM only. */
#include "../../compiler/patchkit/menu/osd_row.h"

const struct osd_row_config osd_row = {.list = 175, .first_row = 176, .last_row = 186, .last_label = 187, .pitch = 55};

static const uint16_t text_off[] = {'P', 'a', 't', 'c', 'h', ' ', 't', 'e', 's', 't', ':', ' ', 'O', 'f', 'f', 0};
static const uint16_t text_on[] = {'P', 'a', 't', 'c', 'h', ' ', 't', 'e', 's', 't', ':', ' ', 'O', 'n', 0};

const uint16_t *osd_row_text(void) { return (*osd_row_word() & 1u) ? text_on : text_off; }

void osd_row_select(void) { *osd_row_word() ^= 1u; }
