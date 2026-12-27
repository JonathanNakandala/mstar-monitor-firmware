//! One run of a loaded program, with the ABI monitor looking at every instruction when it is on.

use super::abi::Monitor;
use emu_aeon_decode::decode;
use emu_core::{Addr, EmuError};
use emu_machine::{BareEnd, BareMachine, BareRun};

/// Runs like [`BareMachine::run`]; with a monitor each instruction is decoded before it executes and shown to it.
pub fn run(m: &mut BareMachine, max_insns: u64, mon: Option<&mut Monitor>) -> BareRun {
    let Some(mon) = mon else { return m.run(max_insns) };
    let (start, park) = (m.machine.cpu.icount, m.harness().park);
    mon.start(&m.machine.cpu);
    let end = loop {
        if let Some(code) = m.exit_code() {
            break BareEnd::Exit(code);
        }
        let pc = m.machine.cpu.pc;
        if pc == park {
            break BareEnd::Park;
        }
        if m.machine.cpu.icount - start >= max_insns {
            break BareEnd::MaxInsns;
        }
        let insn = m.machine.read_memory(pc, 4).ok().and_then(|b| decode(Addr::new(pc), &b).ok()).map(|(i, _)| i);
        if let Some(i) = &insn {
            mon.before(i, &m.machine.cpu);
        }
        match m.machine.step_insn() {
            Ok(true) => {}
            Ok(false) => break BareEnd::Fault(EmuError::InvalidArgument("a hook asked to stop".into())),
            Err(e) => break BareEnd::Fault(e),
        }
        if let Some(i) = &insn {
            mon.after(pc, i, &m.machine.cpu);
        }
    };
    BareRun { end, instructions: m.machine.cpu.icount - start }
}
