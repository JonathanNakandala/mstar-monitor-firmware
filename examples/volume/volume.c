/* A sound level for the line-out of the Dell UP2718Q that stays where it is put.
 *
 * EMULATOR ONLY. Never tried on a monitor. Nobody knows yet whether the line-out follows this control at all.
 *
 * The firmware asks for 0 dB, which is full level, every time the sound starts. It always asks through one small routine.
 * check.py makes that routine jump to sound_level() below, which asks for less.
 */

/* ---- Choose the level here: 0 (full, as Dell ships it) to 60 dB down. ---- */
#ifndef DOWN_DB
#define DOWN_DB 20
#endif

#define LOWEST_DB 60
#define MARK 0x564C

_Static_assert(DOWN_DB >= 0 && DOWN_DB <= LOWEST_DB, "DOWN_DB must be 0 to 60");

typedef unsigned char u8;
typedef unsigned short u16;

/* The choice, stored so that damage shows: a mark, the value, and the value with all its bits turned over.
 * "volatile" makes the compiler really read it each time. The section keeps it right behind the code. */
struct choice { u16 mark; u8 down_db; u8 check; };

__attribute__((section(".text.choice")))
const volatile struct choice volume_choice = { MARK, DOWN_DB, (u8)~DOWN_DB };

/* The firmware's own function, at 0x20e084. It sets the level: 0 dB is full, -20 dB is 20 dB down. */
void stock_sound_level(int output, int side, int db, int eighths);

/* How far down, in dB. Anything missing or damaged means 0, the same as without this change. */
static int chosen_db(void)
{
    u16 mark = volume_choice.mark;
    u8 down = volume_choice.down_db;
    u8 check = volume_choice.check;

    if (mark != MARK)
        return 0;
    if (check != (u8)~down)
        return 0;
    if (down > LOWEST_DB)
        return 0;
    return down;
}

/* Called in place of the firmware's small routine, with the same four values. */
void sound_level(int output, int side, int db, int eighths)
{
    int wanted = (short)db; /* the routine we replace also used only the low 16 bits */

    if (wanted > 0)
        wanted = 0; /* never louder than full */
    stock_sound_level(output, side, wanted - chosen_db(), eighths);
}
