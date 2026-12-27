//! `emu`: the command-line front end to the Rust AEON/MST9U4 emulator.
//!
//! Exit codes: 0 ok (for `compare`: equal), 1 emulation stopped (the error is printed with its address) or `compare` found
//! differences, 2 usage or unreadable input. Evidence tags in docs: [C] confirmed, [I] inferred, [U] unknown.

// A binary crate: `pub` here only marks what other modules of the binary use.
#![allow(unreachable_pub)]

mod board;
mod cached;
mod cli;
mod cli_board;
mod cli_hw;
mod cli_restore;
mod cli_scenario;
mod commands;
mod dcache_flags;
mod delivery_flag;
mod errors;
mod events_file;
mod exec;
mod format;
mod gfx_flag;
mod keys;
mod load;
mod osd;
mod osd_discover;
mod pm_flags;
mod record;
#[cfg(test)]
mod reference;
mod serve_cmd;
mod source_cmd;
mod source_edid;
mod source_host;
mod source_serve;
mod stack_flags;
mod test_cmd;
mod timer_flag;
mod trust_flags;
mod window;

use clap::Parser;
use std::process::ExitCode;

fn main() -> ExitCode {
    let cli = match cli::Cli::try_parse() {
        Ok(cli) => cli,
        Err(e) => {
            // clap prints help and version to stdout and exits 0; real usage errors exit 2.
            let code = if e.use_stderr() { 2 } else { 0 };
            let _ = e.print();
            return ExitCode::from(code);
        }
    };
    pm_flags::set(cli.pm_peer);
    delivery_flag::set(cli.models.delivery);
    timer_flag::set(cli.models.timer_model, cli.models.watchdog);
    let supported = match cli.command {
        cli::Command::Serve(_) => timer_flag::refuse("emu serve"),
        cli::Command::Test(_) => timer_flag::refuse("emu test"),
        cli::Command::Discover(_) => timer_flag::refuse("emu discover"),
        cli::Command::Osd(crate::osd::OsdArgs { command: crate::osd::OsdCommand::Discover(_) }) => {
            timer_flag::refuse("emu osd discover")
        }
        _ => Ok(()),
    };
    match supported.and_then(|()| commands::dispatch(cli.command)) {
        Ok(code) => ExitCode::from(code),
        Err(e) => {
            eprintln!("emu: {e:#}");
            ExitCode::from(errors::exit_code(&e))
        }
    }
}
