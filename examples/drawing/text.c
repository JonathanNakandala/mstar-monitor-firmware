/* Text in the monitor's own font: left, centred, right, with a shadow, too long, and a number.
 * EMULATOR ONLY: see README.md. */
#include "draw.h"

const box demo_area = {800, 600, 640, 360};

#define PAPER RGB(32, 40, 56)
#define WHITE RGB(248, 248, 248)
#define YELLOW RGB(248, 208, 64)
#define CYAN RGB(96, 216, 232)
#define SHADOW RGB(0, 0, 0)

/* Letters are 2 bytes each and a zero ends the text. u"..." writes them so. */
static const uint16_t left[] = u"Left", centre[] = u"In the middle", right[] = u"Right";
static const uint16_t shadow[] = u"With a shadow";
static const uint16_t too_long[] = u"This line is much too long for its box, so the end is cut off";

/* Writes a number behind some words. There is no printf in here. */
static void number(uint16_t *out, const uint16_t *words, uint32_t value)
{
    uint16_t digits[10];
    int n = 0;

    while (*words)
        *out++ = *words++;
    do
        digits[n++] = (uint16_t)('0' + value % 10);
    while (value /= 10);
    while (n)
        *out++ = digits[--n];
    *out = 0;
}

void demo_draw(void)
{
    uint16_t line[32];

    /* The letters have soft edges, mixed with what is already there. So the paper comes first. */
    fill(0, 0, demo_area.w, demo_area.h, PAPER);

    text(20, 10, 600, 50, WHITE, LEFT, left);
    text(20, 10, 600, 50, YELLOW, CENTRE, centre);
    text(20, 10, 600, 50, CYAN, RIGHT, right);

    text(23, 83, 600, 50, SHADOW, CENTRE, shadow); /* the same words twice, the dark ones a little lower */
    text(20, 80, 600, 50, WHITE, CENTRE, shadow);

    fill(20, 150, 400, 50, RGB(64, 80, 112));
    text(30, 150, 380, 50, WHITE, LEFT, too_long);

    number(line, u"Width of this box: ", (uint32_t)demo_area.w);
    text(20, 220, 600, 50, WHITE, LEFT, line);

    text(20, 290, 600, 50, YELLOW, LEFT, u"\u00c4\u00d6\u00dc \u00e9\u00e8\u00e0 \u0416\u0428 \u03a9"); /* other letters the font has */
}
