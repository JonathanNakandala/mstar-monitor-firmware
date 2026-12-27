//! The 8051 PM core over the C ABI: `emu8051_*`, a second opaque handle next to `EmuHandle`.
//!
//! Appended to ABI 5 without a bump (new functions only; Python probes them with `hasattr`). The same rules as
//! `lib.rs`: every entry returns a status (0 ok, 1 error, 2 caught panic), the handle is single-thread and checked
//! against a per-thread registry, the last error is kept per handle, and a call made from inside the model callback
//! is refused. `emu8051_create` returns null on failure with the reason in `emu8051_last_error(NULL)`.

// Every slice below is bounds-checked first (`check`, `min` with the length, fixed-size arrays), so indexing cannot fail.
#![allow(clippy::indexing_slicing)]

use crate::cpu8051_model::{Emu8051ModelFn, ModelRegion, SfrLog, Shared};
use crate::handle::{in_slice, out_slice, put};
use emu_bus::Bus;
use emu_core::Addr;
use emu_i8051::{Cpu8051, RunEnd};
use std::cell::{Cell, RefCell};
use std::collections::HashSet;
use std::ffi::{CString, c_char, c_void};
use std::panic::{AssertUnwindSafe, catch_unwind};
use std::rc::Rc;

/// Opaque to C. Single-thread.
pub struct Emu8051 {
    pub(crate) cpu: Cpu8051,
    pub(crate) shared: Rc<RefCell<Shared>>,
    pub(crate) max_sp: u8,
    error: CString,
    poisoned: bool,
}

thread_local! {
    static LAST: RefCell<CString> = RefCell::new(CString::default());
    static LIVE: RefCell<HashSet<usize>> = RefCell::new(HashSet::new());
    static BUSY: Cell<bool> = const { Cell::new(false) };
}

fn text(m: &str) -> CString {
    CString::new(m.replace('\0', " ")).unwrap_or_default()
}

fn fail(m: &str) -> i32 {
    LAST.with(|l| *l.borrow_mut() = text(m));
    1
}

pub(crate) fn call(h: *mut Emu8051, f: impl FnOnce(&mut Emu8051) -> Result<(), String>) -> i32 {
    if BUSY.with(Cell::get) {
        return fail("re-entrant call: a model callback may not call the library");
    }
    if h.is_null() || !LIVE.with(|s| s.borrow().contains(&(h as usize))) {
        return fail("null, destroyed or foreign-thread 8051 handle");
    }
    // SAFETY: `h` is in this thread's registry (made by `emu8051_create` here, not yet destroyed); the busy flag below
    // makes any re-entrant call return before it takes a reference, so nothing aliases this one.
    let handle = unsafe { &mut *h };
    if handle.poisoned {
        handle.error = text("handle poisoned by an earlier internal panic; destroy it");
        return 2;
    }
    BUSY.with(|b| b.set(true));
    let result = catch_unwind(AssertUnwindSafe(|| f(handle)));
    BUSY.with(|b| b.set(false));
    match result {
        Ok(Ok(())) => {
            handle.error = CString::default();
            0
        }
        Ok(Err(m)) => {
            handle.error = text(&m);
            1
        }
        Err(_) => {
            handle.poisoned = true;
            handle.error = text("internal panic caught at the C boundary");
            2
        }
    }
}

/// Builds a CPU from `n` code images, concatenated in `images` with the byte length of each in `lens`. No image gives one
/// erased bank. Returns null on failure (see `emu8051_last_error(NULL)`).
///
/// # Safety
/// `images` must point to `sum(lens)` readable bytes and `lens` to `n` readable u32.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu8051_create(images: *const u8, lens: *const u32, n: usize) -> *mut Emu8051 {
    let made = catch_unwind(AssertUnwindSafe(|| -> Result<Box<Emu8051>, String> {
        // SAFETY: per this function's contract; null is rejected when `n > 0`.
        let lens = unsafe { in_slice(lens, n) }?;
        let total: usize = lens.iter().map(|l| *l as usize).sum();
        // SAFETY: as above.
        let mut data = unsafe { in_slice(images, total) }?;
        let mut banks = Vec::new();
        for l in lens {
            let (head, rest) = data.split_at(*l as usize);
            banks.push(head.to_vec());
            data = rest;
        }
        let shared = Rc::new(RefCell::new(Shared::new()));
        let mut bus = Bus::new();
        bus.add_mapped(Box::new(ModelRegion(Rc::clone(&shared))), Addr::new(0)).map_err(|e| e.to_string())?;
        let mut cpu = Cpu8051::with_xdata(banks, bus);
        cpu.set_sfr_device(Box::new(SfrLog(Rc::clone(&shared))));
        Ok(Box::new(Emu8051 { cpu, shared, max_sp: 0, error: CString::default(), poisoned: false }))
    }));
    match made {
        Ok(Ok(b)) => {
            let p = Box::into_raw(b);
            LIVE.with(|s| s.borrow_mut().insert(p as usize));
            p
        }
        Ok(Err(m)) => {
            fail(&m);
            std::ptr::null_mut()
        }
        Err(_) => {
            fail("internal panic in emu8051_create");
            std::ptr::null_mut()
        }
    }
}

/// Destroys a handle; null, stale and foreign-thread handles are an error status and nothing else.
///
/// # Safety
/// `h` must be null or a pointer from `emu8051_create` on this thread.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu8051_destroy(h: *mut Emu8051) -> i32 {
    if BUSY.with(Cell::get) || !LIVE.with(|s| s.borrow_mut().remove(&(h as usize))) {
        return fail("emu8051_destroy: null, already destroyed, foreign-thread or re-entrant");
    }
    // SAFETY: the registry held `h`, so it came from `Box::into_raw` and is removed exactly once.
    match catch_unwind(AssertUnwindSafe(|| drop(unsafe { Box::from_raw(h) }))) {
        Ok(()) => 0,
        Err(_) => 2,
    }
}

/// The last error of `h` (or of the thread if `h` is not live).
///
/// # Safety
/// `h` must be null or a handle pointer; stale ones are detected, not dereferenced.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu8051_last_error(h: *const Emu8051) -> *const c_char {
    let live = !BUSY.with(Cell::get) && !h.is_null() && LIVE.with(|s| s.borrow().contains(&(h as usize)));
    if live {
        // SAFETY: `h` is in this thread's registry.
        unsafe { &*h }.error.as_ptr()
    } else {
        LAST.with(|l| l.borrow().as_ptr())
    }
}

/// Installs the XDATA model (`None` goes back to plain RAM). The function and `ctx` stay in use until the handle is destroyed.
///
/// # Safety
/// `h` must be a handle pointer; `function` must not unwind and must tolerate being called from this thread with `ctx`,
/// which must stay valid while the model is installed.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu8051_set_model(h: *mut Emu8051, function: Option<Emu8051ModelFn>, ctx: *mut c_void) -> i32 {
    call(h, |e| {
        e.shared.borrow_mut().model = function.map(|f| (f, ctx));
        Ok(())
    })
}

/// Switches the event log on or off and selects the logged SFRs (`sfr_mask`: 16 bytes, bit n of byte k = SFR
/// `0x80 + 8k + n`; null keeps the selection). Turning it off or on keeps the events recorded so far.
///
/// # Safety
/// `h` must be a handle pointer; `sfr_mask` null or 16 readable bytes.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu8051_log(h: *mut Emu8051, on: u32, sfr_mask: *const u8) -> i32 {
    call(h, |e| {
        let mut s = e.shared.borrow_mut();
        if !sfr_mask.is_null() {
            // SAFETY: non-null and 16 readable bytes per the contract.
            s.sfr_mask.copy_from_slice(unsafe { in_slice(sfr_mask, 16) }?);
        }
        s.log_on = on != 0;
        Ok(())
    })
}

/// Copies up to `cap` event words (kind in bits 24.., value in 16..24, address in 0..16; kinds 0 xdata read, 1 xdata
/// write, 2 logged SFR write) to `out`; `*count` receives the number recorded. `clear` != 0 empties the log afterwards.
///
/// # Safety
/// `h` must be a handle pointer; `out` must have room for `cap` u32 (or be null with `cap` 0); `count` writable.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu8051_events(
    h: *mut Emu8051,
    out: *mut u32,
    cap: usize,
    count: *mut usize,
    clear: u32,
) -> i32 {
    call(h, |e| {
        let mut s = e.shared.borrow_mut();
        // SAFETY: per the contract.
        let dst = unsafe { out_slice(out, cap) }?;
        let n = dst.len().min(s.events.len());
        dst[..n].copy_from_slice(&s.events[..n]);
        // SAFETY: per the contract.
        unsafe { put(count, s.events.len()) }?;
        if clear != 0 {
            s.events.clear();
        }
        Ok(())
    })
}

/// Which internal RAM bytes instructions wrote since the last clear (`out`: 256 bytes of 0 or 1); `clear` != 0 resets.
///
/// # Safety
/// `h` must be a handle pointer; `out` 256 writable bytes.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu8051_iram_written(h: *mut Emu8051, out: *mut u8, clear: u32) -> i32 {
    call(h, |e| {
        // SAFETY: per the contract.
        let dst = unsafe { out_slice(out, 256) }?;
        for (d, w) in dst.iter_mut().zip(e.cpu.iram_written.iter()) {
            *d = u8::from(*w);
        }
        if clear != 0 {
            e.cpu.iram_written = [false; 256];
        }
        Ok(())
    })
}

/// Runs the CPU. Without `EMU8051_RUN_TICK` it executes instructions with no timer ticks, stopping BEFORE an instruction
/// whose address is in `stops` (so a hook address is reported, not run); `EMU8051_RUN_SKIP_FIRST` skips that test for the
/// first instruction (to step off a stop). With `EMU8051_RUN_TICK` it is `Cpu8051::run_until` (every 16th instruction ticks
/// the timers; stops are tested AFTER an instruction). `*executed` receives the instructions run (also on an error);
/// `*reason` 0 budget used up, 1 stopped. The highest SP seen after any instruction is kept (`emu8051_get` field 4).
///
/// # Safety
/// `h` must be a handle pointer; `stops` null or `nstops` readable u16; `executed` and `reason` writable.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn emu8051_run(
    h: *mut Emu8051,
    budget: u64,
    stops: *const u16,
    nstops: usize,
    flags: u32,
    executed: *mut u64,
    reason: *mut u32,
) -> i32 {
    call(h, |e| {
        // SAFETY: per the contract.
        let stops = unsafe { in_slice(stops, nstops) }?;
        let start = e.cpu.icount;
        let outcome = if flags & 2 != 0 {
            e.cpu.run_until(budget, stops).map(|r| u32::from(r == RunEnd::Stopped))
        } else {
            run_plain(e, budget, stops, flags & 1 != 0)
        };
        e.max_sp = e.max_sp.max(e.cpu.sfr[1]);
        // SAFETY: per the contract.
        unsafe { put(executed, e.cpu.icount - start) }?;
        // SAFETY: per the contract.
        unsafe { put(reason, outcome.map_err(|x| x.to_string())?) }
    })
}

fn run_plain(e: &mut Emu8051, budget: u64, stops: &[u16], mut skip: bool) -> emu_core::EmuResult<u32> {
    for _ in 0..budget {
        if !skip && stops.contains(&e.cpu.pc) {
            return Ok(1);
        }
        skip = false;
        let step = e.cpu.step();
        e.max_sp = e.max_sp.max(e.cpu.sfr[1]);
        step?;
    }
    Ok(0)
}
