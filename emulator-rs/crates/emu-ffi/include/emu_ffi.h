/* emu_ffi.h: the C ABI of libemu_ffi (hand-written; the contract). ABI_VERSION below must equal emu_abi_version().
 *
 * Rules
 *  - Every function returns 0 (EMU_OK), 1 (EMU_ERR; text from emu_last_error) or 2 (EMU_PANIC; the handle is poisoned,
 *    destroy it). Nothing unwinds across the boundary.
 *  - A handle is SINGLE-THREAD: create, use and destroy it on one thread. A null, destroyed or foreign-thread handle is
 *    refused with EMU_ERR (a per-thread registry), not dereferenced. emu_destroy returns EMU_ERR for a second destroy.
 *  - emu_last_error(h) is valid until the next call on h; with a null or stale h it is the thread's last error.
 *  - Buffers: null is accepted only with length 0. Reads never write past the stated length.
 *  - The only calls out of the library are the EmuMmioFn callbacks of emu_register_callback and the EmuHookFn hooks of
 *    emu_add_hook. While any library call runs on a thread, every other library call on that thread (also emu_destroy,
 *    emu_last_error, emu_call, emu_add_hook, emu_remove_hook) is refused with EMU_ERR, so a callback or hook cannot
 *    re-enter. A callback or hook must not unwind (the type is extern "C"; an unwind aborts); a callback returns 0 or an
 *    error status that stops the run, a hook returns an EMU_HOOK_* action.
 * ABI bump rule: ABI_VERSION changes with any change to a signature, a status meaning or a struct layout; functions only
 * appended do not need a bump (probe with hasattr / dlsym). EmuStateFields carries size and version and is checked.
 */
#ifndef EMU_FFI_H
#define EMU_FFI_H
#include <stddef.h>
#include <stdint.h>

#define EMU_ABI_VERSION 4u
#define EMU_OK 0
#define EMU_ERR 1
#define EMU_PANIC 2

#define EMU_STATE_FIELDS_VERSION 1u
#define EMU_FIELDS_DRAM 1u /* flags: compute dram_sha256 (hashes 256 MiB) */
#define EMU_FIELDS_SRAM 2u /* flags: compute sram_sha256 */
#define EMU_REGS_LEN 33u   /* emu_read_regs: r0..r31, pc */
#define EMU_MAX_READ ((size_t)1 << 28)
#define EMU_SIGNAL_NONE 0u
#define EMU_SIGNAL_DP_4K60 1u

/* ABI 4 */
#define EMU_MAX_WRITE ((size_t)1 << 28)
#define EMU_CALL_MAX_ARGS 6u
#define EMU_CALL_RETURNED 0u     /* emu_call reason: the function returned (r11 is the result) */
#define EMU_CALL_STOP_ADDRESS 1u /* the pc reached one of the caller's stop addresses */
#define EMU_CALL_HOOK_STOP 2u    /* a hook returned EMU_HOOK_STOP */
#define EMU_CALL_LIMIT 3u        /* limit instructions passed; status is still EMU_OK, the machine stays where it stopped */
#define EMU_HOOK_RUN 0u          /* hook action: execute the hooked instruction as usual */
#define EMU_HOOK_REDIRECT 1u     /* continue at the pc the hook wrote through *pc */
#define EMU_HOOK_STOP 2u         /* stop the run at the hooked address */

typedef struct EmuHandle EmuHandle;

/* A device on the register space: serve one access of size 1, 2 or 4 at the absolute address addr. Read (is_write 0):
 * store the value through value. Write: *value is the value. Return 0, or nonzero to stop the run with an error. */
typedef int32_t (*EmuMmioFn)(void *ctx, uint32_t addr, uint32_t size, int32_t is_write, uint32_t *value);

/* A hook at an address: regs is r0..r31 (read/write), *pc the hooked address (in) and the redirect target (out, for
 * EMU_HOOK_REDIRECT). Returns an EMU_HOOK_* action; any other value stops the run with an error. */
typedef uint32_t (*EmuHookFn)(void *ctx, uint32_t *regs, uint32_t *pc);

/* Little-endian, no padding, 264 bytes. In: size, version, flags. Out: everything else. */
typedef struct EmuStateFields {
    uint32_t size;           /* in: sizeof(EmuStateFields) */
    uint32_t version;        /* in: EMU_STATE_FIELDS_VERSION */
    uint32_t flags;          /* in: EMU_FIELDS_* */
    uint32_t computed;       /* out: digests computed (skipped = zero) */
    uint32_t pc;
    uint32_t phase;          /* 0 stage1, 1 stage2, 2 prefix, 3 application */
    uint32_t xip;            /* 1 while 0..16 MiB is flash */
    uint8_t f[4];            /* three flag bytes + 0 */
    uint64_t icount;
    uint64_t interrupts;
    uint64_t skipped_delays;
    uint64_t executed_len;
    uint32_t sprs_len;       /* entries emu_read_sprs returns */
    uint32_t latch_len;      /* entries emu_read_latch returns */
    uint32_t r[32];
    uint8_t dram_sha256[32];
    uint8_t sram_sha256[32];
} EmuStateFields;

typedef struct EmuSprEntry { uint32_t number; uint32_t value; } EmuSprEntry;                      /* 8 bytes */
typedef struct EmuLatchEntry { uint64_t address; uint8_t value; uint8_t pad[7]; } EmuLatchEntry; /* 16 bytes */

uint32_t emu_abi_version(void);
EmuHandle *emu_create(void);
int32_t emu_destroy(EmuHandle *h);
const char *emu_last_error(const EmuHandle *h);
int32_t emu_load_flash(EmuHandle *h, const uint8_t *data, size_t len); /* len must be 16 MiB */

int32_t emu_set_flash(EmuHandle *h, const uint8_t *data, size_t len); /* swap the chip, keep state; len must be 16 MiB */

int32_t emu_step(EmuHandle *h, uint64_t n);                 /* at least n instructions, in blocks, ticks delivered */
int32_t emu_run_to_phase(EmuHandle *h, uint32_t phase);     /* 1 stage2, 2 prefix, 3 application (entry, hook not run) */
int32_t emu_run_ticks(EmuHandle *h, uint32_t ticks, uint64_t limit, uint64_t *passes);
int32_t emu_run_until(EmuHandle *h, const uint32_t *stops, size_t n, uint64_t limit);
int32_t emu_phase(EmuHandle *h, uint32_t *out);
int32_t emu_now(EmuHandle *h, uint32_t *out);
int32_t emu_advance(EmuHandle *h, uint32_t ticks);

int32_t emu_read_mem(EmuHandle *h, uint32_t addr, uint8_t *buf, size_t len);   /* side-effect free; len <= EMU_MAX_READ */
int32_t emu_read_regs(EmuHandle *h, uint32_t *out, size_t len);                /* len >= EMU_REGS_LEN */
int32_t emu_state_fields(EmuHandle *h, EmuStateFields *out);
int32_t emu_read_sprs(EmuHandle *h, EmuSprEntry *out, size_t cap, size_t *count);     /* cap 0 + null out: ask the size */
int32_t emu_read_latch(EmuHandle *h, EmuLatchEntry *out, size_t cap, size_t *count);

int32_t emu_snapshot(EmuHandle *h, uint8_t **buf, size_t *len); /* library-allocated; free with emu_free */
int32_t emu_restore(EmuHandle *h, const uint8_t *data, size_t len);
int32_t emu_free(uint8_t *buf, size_t len);                     /* exactly what emu_snapshot returned, once */

int32_t emu_attach_signal(EmuHandle *h, uint32_t scenario);     /* EMU_SIGNAL_*; 0 detaches */
int32_t emu_attach_eeprom(EmuHandle *h, const uint8_t *image, size_t len); /* 0x20000 bytes, or null + 0 for erased */
int32_t emu_read_eeprom(EmuHandle *h, uint8_t *buf, size_t len);           /* len == 0x20000 */
int32_t emu_register_callback(EmuHandle *h, uint32_t base, uint32_t size, EmuMmioFn fn, void *ctx); /* base..base+size inside 0xa0000000+16 MiB; lives until destroy or reload */

/* ---- ABI 4: write, set registers, call, hooks ---- */
/* Through the bus, byte by byte: strict register rules and read-only flash apply as for a firmware store; on an error the
 * bytes before the failing one stay written. len <= EMU_MAX_WRITE. */
int32_t emu_write_mem(EmuHandle *h, uint32_t addr, const uint8_t *buf, size_t len);
int32_t emu_write_regs(EmuHandle *h, const uint32_t *regs, size_t len); /* len 32 (r0..r31) or 33 (+ pc, as emu_read_regs) */
int32_t emu_set_pc(EmuHandle *h, uint32_t pc);
int32_t emu_write_spr(EmuHandle *h, uint32_t number, uint32_t value);   /* mtspr; an SPR outside the assumption table is EMU_ERR */
/* r3.. = args (nargs <= EMU_CALL_MAX_ARGS), r9 = sentinel, pc = addr; runs until return, a stop address, a hook stop or
 * limit instructions. Stop addresses are tested where a block starts (block = up to 64 instructions, split at jumps and
 * hooks), as Cpu.run does, so a stop in the middle of straight-line code is not seen. *out_ret = r11, *out_reason = EMU_CALL_*. A fault is EMU_ERR and the outputs stay unwritten. */
int32_t emu_call(EmuHandle *h, uint32_t addr, const uint32_t *args, size_t nargs, const uint32_t *stops, size_t nstops,
                 uint64_t limit, uint32_t *out_ret, uint32_t *out_reason);
/* A caller hook; cannot replace a machine hook (EMU_ERR); replaces the caller's own. Lives until emu_remove_hook,
 * destroy or reload (snapshots do not hold hooks). ctx must stay valid until then. */
int32_t emu_add_hook(EmuHandle *h, uint32_t addr, EmuHookFn fn, void *ctx);
int32_t emu_remove_hook(EmuHandle *h, uint32_t addr);                   /* only the caller's own hooks */

/* ---- Observers (appended to ABI 4, no version bump: probe with hasattr / dlsym) ----
 * Look at the loads and stores of the core while it runs. With none installed the run takes the plain path. The pc and
 * icount of a record are those of the START of the block (up to 64 instructions) that holds the access, as the Python
 * cpu.pc / cpu.icount while a block runs; accesses of the tick handler carry the handler entry. A store is recorded before
 * it is attempted, a load after (a refused load has no value). A stop watch ends the run at the end of the block.
 * Table reads: *count receives the total, cap below it is EMU_ERR, cap 0 with a null buffer asks the size. */
#define EMU_WATCH_READ 1u
#define EMU_WATCH_WRITE 2u
#define EMU_WATCH_LOG 0u   /* action: record and go on */
#define EMU_WATCH_STOP 1u  /* action: record and end the run at the end of the block */
#define EMU_HIT_STOPPED 1u /* EmuWatchHit.flags: this hit ended the run */
#define EMU_HIT_VALUE 2u   /* EmuWatchHit.flags: value is valid */
#define EMU_TRACE_VALUE 1u /* EmuTraceRec.flags: value is valid */

/* 40 bytes. kind: 0 load, 1 store. */
typedef struct EmuWatchHit {
    uint64_t seq; uint64_t icount; uint32_t pc; uint32_t addr; uint32_t value; uint32_t id;
    uint8_t size; uint8_t kind; uint8_t flags; uint8_t pad; uint32_t reserved;
} EmuWatchHit;
/* 32 bytes: one register address (not byte) of the access log. */
typedef struct EmuRegUse { uint32_t address; uint32_t first_pc; uint64_t reads; uint64_t writes; uint64_t first_icount; } EmuRegUse;
/* 32 bytes: one register access. phase 0 stage1, 1 stage2, 2 prefix, 3 application; error 0 none, 1 BadAccess,
 * 2 Misaligned, 3 UnknownRegister, 4 UnknownInstruction, 5 Stuck, 6 CrcLoop, 7 BusHang, 8 other. */
typedef struct EmuTraceRec {
    uint64_t seq; uint64_t icount; uint32_t address; uint32_t value;
    uint8_t size; uint8_t kind; uint8_t phase; uint8_t error; uint32_t flags;
} EmuTraceRec;

/* A watch on start..start+len (any address; a partial overlap matches); kinds EMU_WATCH_READ|WRITE; *out_id is never 0.
 * At most 100000 hits are kept (older stay); the total is still counted. */
int32_t emu_watch_add(EmuHandle *h, uint32_t start, uint32_t len, uint32_t kinds, uint32_t action, uint32_t *out_id);
int32_t emu_watch_remove(EmuHandle *h, uint32_t id);
int32_t emu_watch_hits(EmuHandle *h, EmuWatchHit *out, size_t cap, size_t *count, uint64_t *total /* may be null */);
int32_t emu_watch_clear_hits(EmuHandle *h);
int32_t emu_watch_stop(EmuHandle *h, EmuWatchHit *out, uint32_t *present); /* the hit that ended the last run, if any */
int32_t emu_reglog_enable(EmuHandle *h, uint32_t on);                      /* register space only, 0xA0000000 + 16 MiB */
int32_t emu_reglog_read(EmuHandle *h, EmuRegUse *out, size_t cap, size_t *count);  /* sorted by address */
int32_t emu_reglog_clear(EmuHandle *h);
int32_t emu_trace_start(EmuHandle *h, size_t cap);  /* restarts the bus trace with room for cap records; 0 stops it */
int32_t emu_trace_read(EmuHandle *h, EmuTraceRec *out, size_t cap, size_t *count, uint64_t *total /* may be null */);
int32_t emu_executed_track(EmuHandle *h, uint32_t on); /* on by default; off is a speed switch (the set keeps what it has) */
int32_t emu_executed_read(EmuHandle *h, uint32_t *out, size_t cap, size_t *count); /* distinct addresses, ascending */

/* ---- Board profiles (appended to ABI 4, no version bump: probe with hasattr) ----
 * emu_load_flash is unchanged and always the Dell UP2718Q model. board is an embedded id (dell-up2718q, lg-27gl850), the
 * path of an existing emu.board/1 profile file ending in ".json" (a variant of an embedded profile),
 * "auto", "" or NULL (detect from the image; an image no profile matches is EMU_ERR with the reason, there is no
 * fallback); learn != 0 starts in register learn mode on an empty table. An image from the profile's flash.present
 * bytes up (the 27GL850 dump: 2 MiB) to 16 MiB exclusive is padded to 16 MiB with 0xff; otherwise len must be 16 MiB.
 * emu_board_id / emu_detect_board write a NUL-terminated id; *needed is the size with the NUL (cap 0 + NULL buf asks). */
int32_t emu_load_flash_board(EmuHandle *h, const uint8_t *data, size_t len, const char *board, int32_t learn);
int32_t emu_board_id(EmuHandle *h, char *buf, size_t cap, size_t *needed);
int32_t emu_detect_board(const uint8_t *data, size_t len, char *buf, size_t cap, size_t *needed);

/* ---- Getters, the register table and scoped hooks (appended to ABI 4, no version bump: probe with hasattr) ----
 * Table reads follow the observer convention (*count is the total, cap below it is EMU_ERR, cap 0 with a null buffer
 * asks the size). */
#define EMU_TABLE_READ 1u         /* EmuTableRow.flags: loads allowed */
#define EMU_TABLE_WRITE 2u        /* stores allowed */
#define EMU_TABLE_ASSUMED_ZERO 4u /* read before written */

typedef struct EmuFlashRead { uint32_t r3; uint32_t r4; uint32_t r5; } EmuFlashRead;       /* 12 bytes */
typedef struct EmuMilestone { uint64_t icount; uint8_t name[8]; } EmuMilestone;           /* 16 bytes, name NUL padded */
typedef struct EmuExecKey { uint32_t address; uint32_t raw; uint8_t len; uint8_t pad[3]; } EmuExecKey; /* 12 bytes; raw: first byte highest, code = big-endian bytes [..len] */
typedef struct EmuTableRow { uint32_t address; uint32_t flags; uint8_t phase[8]; } EmuTableRow;  /* 16 bytes */

int32_t emu_flash_reads(EmuHandle *h, EmuFlashRead *out, size_t cap, size_t *count);  /* calls of the flash-read routine, in order (machine.flash_reads) */
int32_t emu_milestones(EmuHandle *h, EmuMilestone *out, size_t cap, size_t *count);   /* phases entered, stage1 first (machine.milestones) */
int32_t emu_executed_keys(EmuHandle *h, EmuExecKey *out, size_t cap, size_t *count);  /* executed (address, raw bytes), sorted; no decoded form */
typedef struct EmuDmaEntry { uint32_t kind; uint32_t source; uint32_t destination; uint32_t length; } EmuDmaEntry; /* 16 bytes; kind 0 withheld, 1 copy, 2 crc (destination = result) */
int32_t emu_dma_log(EmuHandle *h, EmuDmaEntry *out, size_t cap, size_t *count);       /* the DMA engine's log, in order (bus.bdma_log) */
typedef struct EmuWild { uint32_t address; uint32_t count; } EmuWild;                   /* 8 bytes */
int32_t emu_wild_allowed(EmuHandle *h, EmuWild *out, size_t cap, size_t *count);       /* addresses a load may read with no region (memory.wild_allowed keys); count 0 */
int32_t emu_wild_reads(EmuHandle *h, EmuWild *out, size_t cap, size_t *count);         /* how often each was read (memory.wild_reads) */
int32_t emu_table_read(EmuHandle *h, EmuTableRow *out, size_t cap, size_t *count);    /* strict register table (bus.table), ascending; documented ranges are not rows */
int32_t emu_table_add(EmuHandle *h, uint32_t address, uint32_t access /* EMU_TABLE_READ|WRITE */, const char *phase, uint32_t *added); /* add if absent */
int32_t emu_table_remove(EmuHandle *h, uint32_t address, uint32_t *had);

/* A hook that may touch memory and the register table while it runs. scope is valid until the hook returns; the emu_hook_*
 * functions take it instead of a handle, refuse any other pointer, and report errors through emu_last_error(NULL) (the
 * thread's last error). Everything else stays refused inside a hook (no run, no other hook add/remove, no snapshot). */
typedef struct EmuHookScope EmuHookScope;
typedef uint32_t (*EmuHookScopedFn)(void *ctx, uint32_t *regs, uint32_t *pc, EmuHookScope *scope);
int32_t emu_add_hook_scoped(EmuHandle *h, uint32_t addr, EmuHookScopedFn fn, void *ctx); /* same rules as emu_add_hook; emu_remove_hook removes it */
int32_t emu_hook_read(EmuHookScope *scope, uint32_t addr, uint8_t *buf, size_t len);        /* side-effect free; not register space */
int32_t emu_hook_write(EmuHookScope *scope, uint32_t addr, const uint8_t *buf, size_t len); /* byte by byte through the bus, as emu_write_mem */
int32_t emu_hook_load(EmuHookScope *scope, uint32_t addr, uint32_t bytes /* 1, 2, 4 */, uint32_t *out); /* as the firmware loads: register side effects */
int32_t emu_hook_store(EmuHookScope *scope, uint32_t addr, uint32_t bytes, uint32_t value);
int32_t emu_hook_now(EmuHookScope *scope, uint32_t *out);                                  /* the tick word (machine.now) */
int32_t emu_hook_table_has(EmuHookScope *scope, uint32_t address, uint32_t *present);
int32_t emu_hook_table_add(EmuHookScope *scope, uint32_t address, uint32_t access, const char *phase, uint32_t *added);
int32_t emu_hook_table_remove(EmuHookScope *scope, uint32_t address);

/* quirk switches (appended to ABI 5, no bump). name is a field of emu_aeon_exec::Quirks: bg_bnf_is_vendor, mul_sets_high,
 * bg_bf_is_13_bit (bg.bf 13 bits instead of the vendor 23), mtspr1_stores_to_memory (the reference emulator's bug), ext_insn (gate for the
 * vendor extension instructions), sr_flag_mirror (SR bits 9 and 10 mirror F and CY; off = the reference emulator's plain latch). All default
 * off except bg_bnf_is_vendor (ON), mul_sets_high (ON) and
 * sr_flag_mirror (ON since V3). An unknown name is EMU_ERR. */
int32_t emu_set_quirk(EmuHandle *h, const char *name, uint32_t on);
int32_t emu_get_quirk(EmuHandle *h, const char *name, uint32_t *on);

/* Store watch with guard semantics (appended to ABI 5, no bump: probe with hasattr / dlsym).
 * emu_watch_add_ex is emu_watch_add plus flags, a pc filter and the action EMU_WATCH_DENY. The pc filter limits the watch to
 * accesses of a block that STARTS in [pc_lo, pc_hi) (pc_hi 0: no filter). DENY takes stores only (kinds == EMU_WATCH_WRITE):
 * the store does not happen, the run ends with EMU_ERR whose message contains "denied by watch <id>", and emu_watch_stop
 * reports the hit. emu_watch_cap sets the most hits kept (default
 * 100000; later ones are counted in seq and in *total of emu_watch_hits only). emu_hook_watch_seq, in a scoped hook, gives
 * how many hits have happened so far: hits with a larger seq came after the hook ran (a mark for "inside the module call"). */
#define EMU_WATCH_DENY 2u     /* action: refuse the store and end the run with an error (stores only) */
#define EMU_WATCH_NO_TICK 1u  /* emu_watch_add_ex flag: accesses made by the tick handler do not match */
int32_t emu_watch_add_ex(EmuHandle *h, uint32_t start, uint32_t len, uint32_t kinds, uint32_t action, uint32_t flags,
                         uint32_t pc_lo, uint32_t pc_hi, uint32_t *out_id);
int32_t emu_watch_cap(EmuHandle *h, size_t cap);
int32_t emu_hook_watch_seq(EmuHookScope *scope, uint64_t *out);
/* Takes off every device added with emu_register_callback (the machine's own stay); *removed (nullable) receives how many. */
int32_t emu_unregister_callbacks(EmuHandle *h, uint32_t *removed);
/* Adds an SPR to the assumption table for this machine: mfspr/mtspr/emu_write_spr of it then work. */
int32_t emu_spr_allow(EmuHandle *h, uint32_t number);

#endif

/* Single instruction steps and instruction-level watch stops (appended to ABI 5, no bump: probe with hasattr / dlsym).
 * emu_step_insn is one pass of the run loop with a block limit of 1: the due tick event, the hook(s) at
 * the pc (a machine stand-in redirects and the step goes on at the target, so it counts with the instruction that follows), then
 * exactly one instruction. *ran = 1 when the instruction ran, 0 when a caller hook stopped the run before it. emu_watch_exact(on)
 * makes a STOP watch end its block right after the accessing instruction instead of at the end of the block (the run's blocks
 * and tick boundaries are unchanged; the hit keeps the block-start pc). Off by default. */
int32_t emu_step_insn(EmuHandle *h, uint32_t *ran);
int32_t emu_watch_exact(EmuHandle *h, uint32_t on);

/* register learn mode (appended to ABI 5, no bump). emu_load_flash_learn is emu_load_flash with an EMPTY strict table and
 * learn on: a register access that table, documented ranges and rules do not allow is recorded (access merged, phase = first
 * toucher) and the run goes on; reads give the latch value, 0 if nothing wrote the byte (as the reference emulator). Off by default. */
typedef struct EmuUsedRow { uint32_t address; uint32_t flags; } EmuUsedRow;            /* 8 bytes; flags EMU_TABLE_READ|WRITE */
int32_t emu_load_flash_learn(EmuHandle *h, const uint8_t *data, size_t len);
int32_t emu_learn_mode(EmuHandle *h, uint32_t *on);                                      /* 1 if the loaded machine is in learn mode */
int32_t emu_learned_read(EmuHandle *h, EmuTableRow *out, size_t cap, size_t *count);    /* table rows with EMU_TABLE_ASSUMED_ZERO merged from read-before-write */
int32_t emu_used_read(EmuHandle *h, EmuUsedRow *out, size_t cap, size_t *count);        /* every register touched, with access (bus.used) */

/* A DDC/CI session and the 8051 PM core (appended to ABI 5, no bump: probe with hasattr / dlsym).
 *
 * emu_ddc_send sends ONE message to the loaded machine through the firmware's own main loop and does NOT restore a snapshot
 * (`emu ddc` restores before every message; a caller that needs set-then-get state uses this). The machine must be at the top
 * of the main loop (MAIN_LOOP) for the first message. kind: 0 raw payload, 1 get VCP (arg = code), 2 set VCP (arg = code << 16 |
 * value), 3 vendor register read (arg = handle). absent: register banks taken as not clocked. passes: main loop runs (2). */
#define EMU_DDC_REPLY_MAX 136
#define EMU_DDC_ENDED_MAX 256
typedef struct EmuDdcReply {
    uint32_t hung_at; uint32_t has_hung;  /* a hang: the register address a load never completed at */
    uint32_t reply_len; uint32_t ended_len;
    uint8_t reply[EMU_DDC_REPLY_MAX];     /* length byte, data, checksum */
    uint8_t ended[EMU_DDC_ENDED_MAX];     /* "replied", "no reply", "hang", ... or the emulator's error text; NUL terminated */
} EmuDdcReply;                            /* 408 bytes */
int32_t emu_ddc_send(EmuHandle *h, uint32_t kind, const uint8_t *payload, size_t len, uint32_t arg, uint32_t port,
                     uint32_t passes, const uint32_t *absent, size_t nabsent, EmuDdcReply *out);

/* The Rust 8051 (emu-i8051) as its own opaque handle, Emu8051. Same rules as EmuHandle: status 0/1/2, single thread, a per-thread
 * registry that turns stale handles into an error, calls from inside the model callback refused. emu8051_create returns NULL on
 * failure (reason in emu8051_last_error(NULL)); `images` holds the n code images back to back, `lens` their byte lengths (no image:
 * one erased bank). Writing XDATA 0x1019 (EMU8051_BANKS set changes the address) selects the bank with that number. */
typedef struct Emu8051 Emu8051;
typedef int32_t (*Emu8051ModelFn)(void *ctx, uint32_t addr, int32_t is_write, uint32_t *value); /* 0 ok; else the run stops */
Emu8051 *emu8051_create(const uint8_t *images, const uint32_t *lens, size_t n);
int32_t emu8051_destroy(Emu8051 *h);
const char *emu8051_last_error(const Emu8051 *h);
/* Every MOVX read and write is served by `function` (NULL: plain RAM that reads 0 until written). */
int32_t emu8051_set_model(Emu8051 *h, Emu8051ModelFn function, void *ctx);
/* Event log: on != 0 records, in order, XDATA reads (kind 0), XDATA writes (1) and writes to the SFRs selected by sfr_mask
 * (16 bytes, bit n of byte k = SFR 0x80 + 8k + n; NULL keeps the selection) (2). Word = kind << 24 | value << 16 | address. */
int32_t emu8051_log(Emu8051 *h, uint32_t on, const uint8_t *sfr_mask);
int32_t emu8051_events(Emu8051 *h, uint32_t *out, size_t cap, size_t *count, uint32_t clear); /* *count = events recorded */
int32_t emu8051_iram_written(Emu8051 *h, uint8_t *out256, uint32_t clear);                   /* 1 = an instruction wrote it */
/* Fields (emu8051_get; emu8051_set takes 0..4 and 6): 0 pc, 1 icount, 2 in_service, 3 code bank (set: select), 4 highest SP seen,
 * 5 events logged (get only), 6 number of banks (get) / the bank register address (set). */
int32_t emu8051_get(Emu8051 *h, uint32_t field, uint64_t *out);
int32_t emu8051_set(Emu8051 *h, uint32_t field, uint64_t value);
/* Memory: space 0 internal RAM 0..0xFF, 1 SFR file 0x80..0xFF (stored values), 2 XDATA 0..0xFFFF, 3 code of the selected bank
 * (read only). A write is a poke: no model call, no event, no iram_written mark. */
int32_t emu8051_read(Emu8051 *h, uint32_t space, uint32_t addr, uint8_t *out, size_t len);
int32_t emu8051_write(Emu8051 *h, uint32_t space, uint32_t addr, const uint8_t *data, size_t len);
int32_t emu8051_step(Emu8051 *h); /* one instruction, no timer tick */
/* flags bit 0: do not test the stops before the first instruction; bit 1: tick mode (every 16th instruction ticks the timers,
 * stops are tested AFTER an instruction). Without bit 1 the stops are tested BEFORE each instruction (the run ends standing on
 * the stop). *executed = instructions run (also on an error); *reason: 0 budget used up, 1 stopped. */
int32_t emu8051_run(Emu8051 *h, uint64_t budget, const uint16_t *stops, size_t nstops, uint32_t flags, uint64_t *executed,
                    uint32_t *reason);
