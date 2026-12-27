//! Checks a patched AEON R2 application (a loader module, or slot code) against the stock image, from the bytes alone. It shares
//! only the instruction decoder with the emulator, and no code with the compiler, the linker or `patch.py`.
//!
//! What it proves and what it cannot is listed in `emulator-rs/crates/binlint/README.md`.

mod bodycall;
mod callguard;
mod decl;
mod drive;
mod exits;
mod flow;
mod input;
mod ram;
mod report;
mod run;
mod scan;
mod slot;
mod step;
mod stock;
mod value;
mod walk;

pub use input::{Input, Target, json as input_json};
pub use report::{Report, Status};

/// Runs every rule.
///
/// # Errors
/// Inputs that cannot be checked at all (unreadable description, images of different size, unknown names).
pub fn check(input: &Input) -> Result<Report, String> {
    let mut plan = decl::plan(input)?;
    let mut report = Report::new();
    slot::hooks(input, &mut plan, &mut report)?;
    scan::declared(input, &plan, &mut report);
    scan::inbound(input, &plan, &mut report);
    drive::data(input, &plan, &mut report);
    run::run(input, &plan, &mut report);
    Ok(report)
}
