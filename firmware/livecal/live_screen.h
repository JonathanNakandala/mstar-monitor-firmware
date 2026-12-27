/* The live build's screen in developer mode's place (devload/dev.h includes this). */
#define DEV_ENTRY_TEXT "Live calibration >"
#define DEV_TITLE_TAG " live"
#define DEV_ROWS 8u
enum { D_ARM, D_STATE, D_DATA, D_CHECK, D_PICTURE, D_LOADS, D_START, D_TESTS };
void dev_select(uint32_t row);
const char *other_copy(void); /* Status, "Other copy: ..." */
