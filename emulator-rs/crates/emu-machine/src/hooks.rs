//! The hooks the Python `Machine.__init__` installs: phase gates, the two stock delay routines, the assert trap and the
//! flash-read recorder, plus the board's `ram_patch` and `ram_write` quirks (not Python; see `board/quirks.rs`).

use crate::board::{Board, Quirk, RamPatch};
use crate::consts::PHASES;
use crate::machine::Machine;
use crate::shared::Shared;
use emu_aeon_exec::{Cpu, HookAction};
use emu_bus::RegisterFile;
use emu_core::{Addr, EmuError, Width};
use std::cell::RefCell;
use std::fmt::Write;
use std::rc::Rc;

/// Installs every machine hook on `cpu`, in the Python order; a hook the board has no address for is not installed.
pub(crate) fn install(cpu: &mut Cpu, shared: &Rc<Shared>, regs: &Rc<RefCell<RegisterFile>>, board: &Board) {
    for phase in PHASES {
        let (shared, regs) = (Rc::clone(shared), Rc::clone(regs));
        let Some(entry) = board.phase_entry(phase) else { continue };
        cpu.add_hook(
            entry,
            Box::new(move |c, _| {
                let name = phase.name();
                if *shared.phase.borrow() != name {
                    name.clone_into(&mut shared.phase.borrow_mut());
                    regs.borrow_mut().set_phase(name);
                    shared.milestones.borrow_mut().push((name.to_owned(), c.icount));
                }
                Ok(HookAction::Run)
            }),
        );
    }
    for q in &board.quirks {
        if let Some(patch) = &q.patch {
            quirk(cpu, shared, &board.id, q, patch);
        }
    }
    let hooks = &board.hooks;
    if let Some(address) = hooks.delay_busy {
        let s = Rc::clone(shared);
        cpu.add_hook(
            address,
            Box::new(move |c, _| {
                s.skipped.set(s.skipped.get() + 1);
                Ok(HookAction::Goto(c.r[9]))
            }),
        );
    }
    if let (Some(address), Some(tick_word)) = (hooks.delay_ms, board.interrupt.tick_word) {
        let s = Rc::clone(shared);
        cpu.add_hook(
            address,
            Box::new(move |c, mem| {
                s.skipped.set(s.skipped.get() + 1);
                let now = mem.load(Addr::new(tick_word), Width::Word)?;
                mem.store(Addr::new(tick_word), Width::Word, now.wrapping_add(c.r[3].max(1)))?;
                s.delayed.set(s.delayed.get() + u64::from(c.r[3].max(1)));
                Ok(HookAction::Goto(c.r[9]))
            }),
        );
    }
    if let Some(address) = hooks.assert_trap {
        cpu.add_hook(address, Box::new(assert_trap));
    }
    if let Some(address) = hooks.flash_read {
        let s = Rc::clone(shared);
        cpu.add_hook(
            address,
            Box::new(move |c, _| {
                s.flash_reads.borrow_mut().push((c.r[3], c.r[4], c.r[5]));
                Ok(HookAction::Run)
            }),
        );
    }
}

fn hex(bytes: &[u8]) -> String {
    bytes.iter().fold(String::new(), |mut out, b| {
        let _ = write!(out, "{b:02x}");
        out
    })
}

/// One `ram_patch` or `ram_write` quirk: at the first arrival at its address the expected bytes are replaced, in
/// emulated RAM. Bytes that are neither the expected nor the new ones are left alone, and that is said once.
#[allow(clippy::print_stderr)]
fn quirk(cpu: &mut Cpu, shared: &Rc<Shared>, board: &str, quirk: &Quirk, patch: &RamPatch) {
    let place = if patch.once {
        format!("write at {:#x} when the pc reaches {:#x}", patch.target, patch.at)
    } else {
        format!("patch at {:#x}", patch.at)
    };
    let what = format!(
        "board {board}: quirk {}: emulator RAM {place}, {} -> {} (no image or file is changed)",
        quirk.id,
        hex(&patch.expect),
        hex(&patch.replace)
    );
    eprintln!("{what}: active");
    let (s, patch) = (Rc::clone(shared), patch.clone());
    let (mut refused, mut done) = (false, false);
    cpu.add_hook(
        patch.at,
        Box::new(move |c, mem| {
            if done {
                return Ok(HookAction::Run);
            }
            let mut have = Vec::with_capacity(patch.expect.len());
            for (i, _) in (0u32..).zip(&patch.expect) {
                have.push(mem.load(Addr::new(patch.target + i), Width::Byte)? as u8);
            }
            if have == patch.expect {
                for (i, b) in (0u32..).zip(&patch.replace) {
                    mem.store(Addr::new(patch.target + i), Width::Byte, u32::from(*b))?;
                }
                let line = format!("{what}: applied at instruction {}", c.icount);
                eprintln!("{line}");
                s.quirks.borrow_mut().push(line);
                done = patch.once;
            } else if have != patch.replace && !refused {
                refused = true;
                let line = format!("{what}: NOT applied, the bytes there are {}", hex(&have));
                eprintln!("{line}");
                s.quirks.borrow_mut().push(line);
            }
            Ok(HookAction::Run)
        }),
    );
}

fn assert_trap(c: &mut Cpu, mem: &mut dyn emu_aeon_exec::CpuMemory) -> emu_core::EmuResult<HookAction> {
    let mut name = Vec::new();
    for i in 0..64 {
        match mem.load(Addr::new(c.r[3].wrapping_add(i)), Width::Byte) {
            Ok(b) if b != 0 => name.push(b as u8),
            _ => break,
        }
    }
    Err(EmuError::Stuck(format!("FirmwareAssert: {} (line {})", String::from_utf8_lossy(&name), c.r[4])))
}

impl Machine {
    /// One line per `ram_patch` or `ram_write` quirk that acted (applied, or refused because the bytes differed). Not part of a
    /// snapshot: a restored machine holds the patched RAM and an empty log.
    #[must_use]
    pub fn quirk_log(&self) -> Vec<String> {
        self.shared.quirks.borrow().clone()
    }

    /// Removes the hook at `address`; true if there was one.
    pub fn remove_hook(&mut self, address: u32) -> bool {
        self.cpu.remove_hook(address)
    }

    /// Whether any hook (machine or caller) is installed at `address`.
    #[must_use]
    pub fn has_hook(&self, address: u32) -> bool {
        self.cpu.has_hook(address)
    }
}
