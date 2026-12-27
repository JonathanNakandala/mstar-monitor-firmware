/* Developer mode (README.md): in the developer build of the custom menu only. Tried on a computer and in the emulator,
 * never on a monitor.
 * A function is compiled for RV32IM, received over DDC/CI and interpreted: it can reach its own code, its own scratch
 * RAM and the numbered host calls below, and nothing else. No native code is ever received. */
#ifndef DEVLOAD_H
#define DEVLOAD_H

#include <stdint.h>

#define DL_CODE_MAX 2048u
#define DL_RAM_BYTES 512u
#define DL_RAM_BASE 0x10000u
#define DL_DONE 0xfffffff0u /* return address of the loaded function */
/* Guest instructions per run. The tick and curve hooks run often or many times in a row, so they get less. */
#define DL_FUEL_TICK 2000u
#define DL_FUEL_VALUE 20000u
#define DL_FUEL_CURVE 2000u
#define DL_ABI 1u
#define DL_OPCODE 0xb5u
#define DL_CHUNK_MAX 24u
#define DL_HOLD_TICKS 3000u     /* button held on the arming row (1 tick = 1 ms) */
#define DL_IDLE_TICKS 1800000u  /* disarm after 30 minutes without a command */
#define DL_ARMED_TICKS 28800000u /* ... and after 8 hours whatever happens */
#define DL_MAX_FAULTS 3u
#define DL_LOG 8u

enum dl_run_status { DL_OK, DL_BAD_INSN, DL_BAD_ADDR, DL_MISALIGNED, DL_OUT_OF_FUEL, DL_BAD_CALL };
enum dl_hook { DL_HOOK_TICK = 1, DL_HOOK_ROW_VALUE = 2, DL_HOOK_CURVE = 3, DL_HOOKS };
enum dl_state { DL_DISARMED, DL_ARMED, DL_RECEIVING, DL_READY };
enum dl_error { DL_E_NONE, DL_E_STATE, DL_E_FRAME, DL_E_SIZE, DL_E_ABI, DL_E_ORDER, DL_E_CRC, DL_E_COMMAND };
enum dl_command { DL_C_STATUS, DL_C_BEGIN, DL_C_DATA, DL_C_COMMIT, DL_C_STOP, DL_C_LOG };
enum dl_host_call { DL_H_TICK = 1, DL_H_LOG = 2, DL_H_PEEK = 3 };

#ifdef LIVECAL /* the live build keeps this header's arming and message limits, and has no interpreter */
#include "../livecal/live_dl.h"
#else
struct dl_vm {
    uint32_t x[32];
    const uint8_t *code;
    uint32_t code_len;
    uint8_t ram[DL_RAM_BYTES];
};

struct dl {
    uint32_t state, hook, expected_len, expected_crc, received;
    uint32_t held_since, holding, last_command, runs, faults, last_run, log_count;
    uint32_t armed_at, released, value, commits, running;
    uint32_t log[DL_LOG];
    uint8_t code[DL_CODE_MAX];
    struct dl_vm vm;
};

/* Provided by the resident module: the clock and a fixed table of values the function may read. It passes an index,
 * never an address. */
extern uint32_t dl_host_tick(void);
extern uint32_t dl_host_peek(uint32_t index, uint32_t *value); /* 0: no such index */

uint32_t dl_vm_run(struct dl *d, uint32_t a0, uint32_t a1, uint32_t fuel, uint32_t *result);
#endif

uint32_t dl_crc32(const uint8_t *data, uint32_t length);

/* The only way to arm, called by the menu on every main loop pass with the physical button byte. There is no command
 * that arms. A hold counts only after the button was seen up on the arming row. */
void dl_arm_tick(struct dl *d, uint32_t on_arm_row, uint32_t button_down, uint32_t now);
void dl_disarm(struct dl *d);
void dl_idle_tick(struct dl *d, uint32_t now);
/* One DDC/CI message as the Dell's port buffer holds it: length|0x80, data..., checksum. Returns the reply length, or
 * 0 when the message is not ours (disarmed, or another opcode): the stock parser then handles it. */
uint32_t dl_command(struct dl *d, const uint8_t *frame, uint32_t frame_bytes, uint8_t *reply, uint32_t now);
#ifndef LIVECAL
/* Called at a hook point. Returns `otherwise` unless a function for this hook is loaded and ran to its end. */
uint32_t dl_hook_run(struct dl *d, uint32_t hook, uint32_t a0, uint32_t a1, uint32_t otherwise);
#endif

#endif
