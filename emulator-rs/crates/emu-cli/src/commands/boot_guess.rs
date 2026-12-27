//! `emu boot` on a guessed profile (`generic-mstar`): boot as far as the image goes and say which milestone that was.
//!
//! Unknown registers are recorded, not fatal (learn mode), because nothing is known about them; they read zero. A stall
//! or a fault is a normal end here, not an error: the report is the result.

use crate::{cached::BootArgs, format, load};
use emu_machine::{Machine, PHASES};

/// Runs the boot and prints the report.
pub fn run(a: &BootArgs) -> anyhow::Result<u8> {
    let mut m = load::machine_with(&a.image, true, None)?;
    let mut last = "stage1";
    let mut stopped = None;
    for phase in PHASES {
        if m.board().phase_entry(phase).is_none() {
            stopped = Some(format!("no entry address is known for {}", phase.name()));
            break;
        }
        if let Err(e) = m.run_to_phase(phase) {
            stopped = Some(format!("{} was not reached: {e}", phase.name()));
            break;
        }
        last = phase.name();
        println!("{:<8} entry at icount {:>12}  pc {:#010x}  (guessed address)", last, m.cpu.icount, m.cpu.pc);
    }
    report(&m, last, stopped.as_deref());
    Ok(0)
}

fn report(m: &Machine, last: &str, stopped: Option<&str>) {
    println!("{}", format::summary(m));
    println!("last milestone reached: {last}");
    if let Some(why) = stopped {
        println!("stopped: {why}");
    }
    println!(
        "registers touched: {} (all unknown, read as zero). Guesses only: a milestone here means the program counter got \
         to a guessed address, not that the board boots.",
        m.register_table().len()
    );
}
