/* New letters and a new small picture, without Dell's font and without its icons.
 * EMULATOR ONLY: see README.md. */
#include "draw.h"

const box demo_area = {800, 600, 640, 360};

/* Each picture is rows of characters, and a character stands for a colour of the palette. '.' is a hole: nothing is drawn there,
 * so what is behind stays. */
static uint32_t palette(char c)
{
    switch (c) {
    case 'r': return RGB(224, 48, 48);
    case 'y': return RGB(248, 208, 64);
    case 'g': return RGB(48, 160, 72);
    case 'd': return RGB(24, 24, 32);
    case 'v': return SEE_THROUGH; /* a window: here even the menu layer is open and the video shows */
    default: return RGB(240, 240, 240);
    }
}

static const char house[] =
    "................"
    ".......rr..dd..."
    "......rrrr.dd..."
    ".....rrrrrrdd..."
    "....rrrrrrrrd..."
    "...rrrrrrrrrr..."
    "..rrrrrrrrrrrr.."
    ".rrrrrrrrrrrrrr."
    "...wwwwwwwwww..."
    "...wvvwwwwyyw..."
    "...wvvwwwwyyw..."
    "...wwwwddwwww..."
    "...wwwwddwwww..."
    "...wwwwddwwww..."
    "gggggggggggggggg"
    "gggggggggggggggg";

/* Letters of 5 x 7 dots, one string each. */
static const char *letter(char c)
{
    switch (c) {
    case 'H': return "#...#" "#...#" "#...#" "#####" "#...#" "#...#" "#...#";
    case 'E': return "#####" "#...." "#...." "####." "#...." "#...." "#####";
    case 'L': return "#...." "#...." "#...." "#...." "#...." "#...." "#####";
    case 'O': return ".###." "#...#" "#...#" "#...#" "#...#" "#...#" ".###.";
    default: return ".....................................";
    }
}

/* Draws a picture, every dot `size` pixels wide. Dots of one colour beside each other become one rectangle, which is much less work. */
static void picture(const char *dots, int columns, int rows, int x, int y, int size, uint32_t one_colour)
{
    for (int row = 0; row < rows; row++, dots += columns)
        for (int from = 0, to; from < columns; from = to) {
            for (to = from + 1; to < columns && dots[to] == dots[from]; to++)
                ;
            if (dots[from] != '.')
                fill(x + from * size, y + row * size, (to - from) * size, size, one_colour ? one_colour : palette(dots[from]));
        }
}

static void write(const char *word, int x, int y, int size, uint32_t colour)
{
    for (; *word; word++, x += 6 * size)
        picture(letter(*word), 5, 7, x, y, size, colour);
}

void demo_draw(void)
{
    fill(0, 0, demo_area.w, demo_area.h, RGB(56, 88, 136));
    picture(house, 16, 16, 24, 20, 20, 0);
    write("HELLO", 376, 60, 8, RGB(248, 248, 248));
    write("HELLO", 376, 150, 4, RGB(248, 208, 64));
    write("HELLO", 376, 210, 2, RGB(160, 200, 240));
}
