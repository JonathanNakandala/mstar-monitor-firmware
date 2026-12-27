//! `emu learn`: run in learn mode and write the register table (the writer of Python `RegisterTable.dump`).
//!
//! Learn mode records every register the run touches that the table does not allow instead of stopping on it.
//! The table starts empty, as the Python learning lab does, unless `--registers FILE` names
//! one to start from; the entries it holds keep their phase and `assumed_zero` and gain the new accesses (Python
//! `Lab.collect`). The file has one entry per line in address order, key order `access, phase, assumed_zero`.

use crate::cli::{Image, Target};
use crate::cli_scenario::SignalRows;
use crate::errors::usage;
use crate::exec::{has_target, run_target, stop};
use crate::{format, load};
use clap::Args;
use emu_bus::Kind;
use emu_machine::{Machine, RunEnd};
use std::path::{Path, PathBuf};

/// `emu learn`.
#[derive(Args, Debug)]
#[command(after_help = "Access: reads the files you name. Writes only the file given with `--write-registers`.")]
pub struct LearnArgs {
    /// Image. `--registers` is the table to start from (default: an empty one).
    #[command(flatten)]
    pub image: Image,
    /// Stop condition (default: the first main-loop call).
    #[command(flatten)]
    pub target: Target,
    /// Scenario rows as the input signal.
    #[command(flatten)]
    pub rows: SignalRows,
    /// Write the registers used, as a table for `--registers`, to this file. An existing file is replaced.
    #[arg(long, value_name = "FILE")]
    pub write_registers: Option<PathBuf>,
}

/// The empty table (`parse_registers` of an empty text); the documented ranges still apply.
const EMPTY_TABLE: &str = if cfg!(windows) { "NUL" } else { "/dev/null" };

/// A machine in learn mode on the image: the table starts from `--registers`, else empty.
pub fn machine(image: &Image) -> anyhow::Result<Machine> {
    let mut image = image.clone();
    if image.registers.is_none() {
        image.registers = Some(PathBuf::from(EMPTY_TABLE));
    }
    load::machine_with(&image, true, None)
}

/// The table of a machine as `RegisterTable.dump` writes it: `{`, one entry per line (comma separated), `}`.
pub fn table_text(m: &Machine) -> String {
    let table = m.register_table();
    let never_written = m.read_before_write();
    let lines: Vec<String> = table
        .addresses()
        .filter_map(|a| table.get(a).map(|e| (a, e)))
        .map(|(a, e)| {
            let mut access = String::new();
            for (kind, c) in [(Kind::Read, 'r'), (Kind::Write, 'w')] {
                if e.access.allows(kind) {
                    access.push(c);
                }
            }
            let zero = e.assumed_zero || never_written.contains(&a);
            format!("  \"{a:#010x}\": {{\"access\":\"{access}\",\"phase\":\"{}\",\"assumed_zero\":{zero}}}", e.phase)
        })
        .collect();
    format!("{{\n{}\n}}\n", lines.join(",\n"))
}

/// Writes the table of the machine to `path`.
pub fn write_table(m: &Machine, path: &Path) -> anyhow::Result<()> {
    std::fs::write(path, table_text(m)).map_err(|e| usage(format!("cannot write {}: {e}", path.display())))
}

/// Runs the command.
pub fn run(a: &LearnArgs) -> anyhow::Result<u8> {
    a.rows.check()?;
    let mut m = machine(&a.image)?;
    let started = m.register_table().len();
    let result = learn(&mut m, a);
    println!("{}", format::summary(&m));
    println!("registers {} (started with {started})", m.register_table().len());
    if let Some(path) = &a.write_registers {
        write_table(&m, path)?;
        println!("wrote {}", path.display());
    }
    let session = result?;
    if let Some((end, passes)) = session {
        let why = if end == RunEnd::Time { "time" } else { "standby" };
        println!("session ended: {why}, {passes} main-loop passes");
    }
    Ok(0)
}

/// Boots (to the first main-loop call when the target needs rows or has none) and runs to the target.
fn learn(m: &mut Machine, a: &LearnArgs) -> anyhow::Result<Option<(RunEnd, u64)>> {
    if !has_target(&a.target) || !a.rows.rows.is_empty() {
        m.main_loop().and_then(|at| m.run_until(&[at], a.target.limit)).map_err(|e| stop(m, e))?;
        a.rows.attach(m)?;
    }
    if !has_target(&a.target) {
        return Ok(None);
    }
    Ok(run_target(m, &a.target)?.session)
}

#[cfg(test)]
mod tests {
    use super::*;
    use emu_bus::StrictTable;

    #[test]
    fn empty_table_text_is_the_python_dump_of_nothing() {
        let m = Machine::with_table(&vec![0u8; 0x0100_0000], StrictTable::load("").unwrap(), true).unwrap();
        assert_eq!(table_text(&m), "{\n\n}\n");
    }
}
