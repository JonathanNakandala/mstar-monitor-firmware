//! `osd-discover IMAGE [--board ID] [--out DIR] [--calibrate] [--no-walk] [--no-validate] [--learn] [--draw-top N]`: see `cli`.

use std::process::ExitCode;

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    match emu_osd_discover::cli::run(&args) {
        Ok(()) => ExitCode::SUCCESS,
        Err(e) => {
            eprintln!("osd-discover: {e}");
            ExitCode::from(2)
        }
    }
}
