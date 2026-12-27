//! Argument definitions of `emu restore` (clap derive).

use crate::cli::Image;
use clap::Args;
use std::path::PathBuf;

/// `emu restore`.
#[derive(Args, Debug)]
#[command(after_help = "Access: reads the files you name, writes none.")]
pub struct RestoreArgs {
    /// Image (the same one the snapshot was taken from).
    #[command(flatten)]
    pub image: Image,
    /// File made by `emu snapshot`, or a state saved by the menu window, from the same firmware.
    pub snapshot: PathBuf,
    /// Instructions to run after that.
    #[arg(long, default_value_t = 0)]
    pub steps: u64,
    /// Print the state as JSON.
    #[arg(long)]
    pub json: bool,
    /// Keep the last N blocks of the run and print how it got to its end: registers, call stack, instructions.
    /// Useful for a saved crash.
    #[arg(long, value_name = "N")]
    pub record: Option<usize>,
    /// Button to press after that, by its name in `emu keys`; repeatable.
    #[arg(long, value_name = "KEY")]
    pub press: Vec<String>,
    /// Ticks to run after each `--press`.
    #[arg(long, default_value_t = 5000)]
    pub wait: u32,
}
