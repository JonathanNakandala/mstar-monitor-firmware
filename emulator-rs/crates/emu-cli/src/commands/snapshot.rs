//! `emu snapshot -o file`: run (default: to the application entry) and write the machine's snapshot.

use crate::cli::SnapshotArgs;
use crate::errors::usage;
use crate::exec::{boot, has_target, run_target};
use crate::{format, load};

/// Runs the command.
pub fn run(a: &SnapshotArgs) -> anyhow::Result<u8> {
    let mut m = load::machine(&a.image)?;
    if has_target(&a.target) {
        run_target(&mut m, &a.target)?;
    } else {
        boot(&mut m)?;
    }
    let bytes = m.snapshot();
    std::fs::write(&a.out, &bytes).map_err(|e| usage(format!("cannot write {}: {e}", a.out.display())))?;
    println!("{}", format::summary(&m));
    println!("snapshot {} bytes written to {}", bytes.len(), a.out.display());
    Ok(0)
}
