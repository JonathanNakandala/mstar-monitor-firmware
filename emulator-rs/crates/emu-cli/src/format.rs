//! Human-readable summaries.

use emu_machine::Machine;

/// One line: where the machine is.
pub fn summary(m: &Machine) -> String {
    format!(
        "pc {:#010x}  icount {}  phase {}  interrupts {}  skipped_delays {}  xip {}",
        m.cpu.pc,
        m.cpu.icount,
        m.phase().name(),
        m.interrupts(),
        m.skipped_delays(),
        m.xip()
    )
}
