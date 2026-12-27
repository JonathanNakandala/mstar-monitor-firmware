//! Argument definitions of `emu board` (clap derive).

use clap::{Args, Subcommand};
use std::path::PathBuf;

/// `emu board`.
#[derive(Args, Debug)]
pub struct BoardArgs {
    /// What to do.
    #[command(subcommand)]
    pub command: BoardCommand,
}

/// The `emu board` verbs.
#[derive(Subcommand, Debug)]
pub enum BoardCommand {
    /// List the built-in profiles: id, chip, monitor.
    #[command(after_help = "Access: reads no files, writes none.")]
    List,
    /// Print which profile a firmware file belongs to. Exit status 1 if none or several fit.
    #[command(after_help = "Access: reads the files you name, writes none.")]
    Detect {
        /// The firmware file: an update file or a dump, of any length.
        flash: PathBuf,
    },
    /// List what can be done to a board: buttons, sources, switches. These are the names for `--events` files.
    #[command(after_help = "Access: reads the files you name, writes none.")]
    Events {
        /// Board id (`emu board list`), or a profile file.
        board: String,
    },
    /// Check that a profile is well formed.
    #[command(after_help = "Access: reads the files you name, writes none.")]
    Validate {
        /// Id of a built-in profile, or a profile file.
        profile: PathBuf,
    },
}
