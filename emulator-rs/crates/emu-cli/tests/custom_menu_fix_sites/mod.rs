//! Stock's code at each place a fix or the overscan option is hooked, run by itself with chosen registers: what it
//! does is the fix's behaviour, with the block loaded or not.
#![allow(unreachable_pub, clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_aeon_exec::HookAction;
use emu_aeon_exec::spr::SR;
use emu_aeon_exec::tick::SR_TEE;

use crate::menu_keys_support::Keys;

/// No tick interrupt while a probe runs: the machine's next event is put off and the core's timer is masked. The
/// caller's snapshot puts both back.
fn quiet(k: &mut Keys) {
    let sr = k.run.m.cpu.sprs.get(SR);
    k.run.m.cpu.sprs.set(SR, sr & !SR_TEE);
    k.run.m.cpu.next_event = u64::MAX;
}

/// Runs stock's code from `at` to one of `stops` with the registers `r`, reads what `see` wants, and puts the machine
/// back as it was.
fn probe<T>(k: &mut Keys, at: u32, r: &[(usize, u32)], stops: &[u32], see: impl FnOnce(&mut Keys, u32) -> T) -> T {
    let saved = k.run.m.snapshot();
    quiet(k);
    for &(n, value) in r {
        k.run.m.cpu.r[n] = value;
    }
    // A hook splits the block there, so the run stops in the middle of stock's code.
    for &stop in stops {
        k.run.m.cpu.add_hook(stop, Box::new(|_, _| Ok(HookAction::Stop)));
    }
    let ended = k.run.m.call(at, &[], stops, 100_000).unwrap();
    for &stop in stops {
        k.run.m.cpu.remove_hook(stop);
    }
    let seen = see(k, ended);
    k.run.m.restore(&saved).unwrap();
    seen
}

/// The window signal reset's clear of the standby request (`0x23f78e`), with the no-signal debounce armed or not:
/// whether the request (bit 1 of `0x46bb54`) is still pending after it.
pub fn request_kept(k: &mut Keys, armed: bool) -> bool {
    let saved = k.run.m.snapshot();
    k.run.m.write_memory(0x46_A460, &u32::from(armed).wrapping_mul(4).to_le_bytes()).unwrap();
    k.run.m.write_memory(0x46_BB54, &2_u16.to_le_bytes()).unwrap();
    let r = [(5, !2), (6, 2), (10, 0x47_0000)];
    let kept = probe(k, 0x23_F78E, &r, &[0x23_F795], |k, _| k.byte(0x46_BB54) & 2 != 0);
    k.run.m.restore(&saved).unwrap();
    kept
}

/// The mode the frame sync routine goes on with after its `0x22345a`, asked for mode 8 on window 1 by a 2160-line
/// source with `vtotal` lines and a line period of 90 counts of 12 MHz (133.3 kHz: 60 Hz at 2222 lines).
pub fn sync_mode(k: &mut Keys, vtotal: u16) -> u32 {
    let saved = k.run.m.snapshot();
    let record = 0x3B_EF14;
    k.run.m.write_memory(record + 0x1C, &[0]).unwrap();
    k.run.m.write_memory(record + 0x1E, &90_u16.to_le_bytes()).unwrap();
    k.run.m.write_memory(record + 0x20, &vtotal.to_le_bytes()).unwrap();
    k.run.m.write_memory(0x48_7D32, &2160_u16.to_le_bytes()).unwrap();
    let r = [(10, 1), (11, 8), (14, 0), (15, 0x48_0000)];
    let mode = probe(k, 0x22_345A, &r, &[0x22_345E, 0x22_3DAB], |k, _| k.run.m.cpu.r[11]);
    k.run.m.restore(&saved).unwrap();
    mode
}

/// The clock mode 8 asks for when the routine has worked out 600 MHz (`0x223f93`).
pub fn clock_asked(k: &mut Keys) -> u32 {
    probe(k, 0x22_3F93, &[(3, 600_000)], &[0x22_322D], |k, ended| {
        assert_eq!(ended, 0x22_322D, "stock's clock routine is still what is called");
        k.run.m.cpu.r[3]
    })
}

/// Width and height percent the window mode callback takes for a timing that stock shrinks (`0x262ef7`).
pub fn percent(k: &mut Keys) -> (u32, u32) {
    probe(k, 0x26_2EF7, &[], &[0x26_2EFD], |k, _| (k.run.m.cpu.r[5], k.run.m.cpu.r[6]))
}

pub fn register(k: &mut Keys, reg: u32) -> u32 {
    let saved = k.run.m.snapshot();
    quiet(k);
    k.run.m.cpu.r[3] = reg;
    k.run.m.call(0x24_2402, &[], &[], 10_000).unwrap();
    let value = k.run.m.cpu.r[3] & 0xFF;
    k.run.m.restore(&saved).unwrap();
    value
}

/// Both hardware enable bits of pixel compensation: `2E:8C` bit 6 and `2E:6E` bit 1.
pub fn pixcomp_bits(k: &mut Keys) -> (bool, bool) {
    (register(k, 0x2E90_2F8C) & 0x40 != 0, register(k, 0x2E90_2F6E) & 2 != 0)
}

/// What the site probes show: (request kept while armed, request kept when not armed, mode for 40 Hz, mode for 60 Hz,
/// clock asked).
pub fn sites(k: &mut Keys) -> (bool, bool, u32, u32, u32) {
    (request_kept(k, true), request_kept(k, false), sync_mode(k, 3333), sync_mode(k, 2222), clock_asked(k))
}

pub const STOCK_SITES: (bool, bool, u32, u32, u32) = (false, false, 8, 8, 600_000);
pub const FIXED_SITES: (bool, bool, u32, u32, u32) = (true, false, 0, 8, 576_000);
