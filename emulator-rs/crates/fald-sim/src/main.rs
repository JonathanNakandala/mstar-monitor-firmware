//! `fald-sim run --scene S --out DIR [options]`, `fald-sim list`.
#![forbid(unsafe_code)]

use std::process::ExitCode;

use fald_sim::cli::{HELP, parse};
use fald_sim::run::{scene_names, simulate, source, write_outputs};

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    if args.iter().any(|a| a == "--help" || a == "-h") {
        print!("{HELP}");
        return ExitCode::SUCCESS;
    }
    match args.first().map(String::as_str) {
        Some("list") => {
            println!("{}", scene_names().join("\n"));
            ExitCode::SUCCESS
        }
        Some("run") => {
            let result = parse(args.get(1..).unwrap_or(&[])).and_then(|run| {
                let src =
                    source(&run.scene).ok_or_else(|| format!("unknown scene {} (try `fald-sim list`)", run.scene))?;
                println!("{}", run.describe);
                let shown = simulate(&src, &run.config);
                let paths = write_outputs(&run.scene, &shown, &run.out).map_err(|e| e.to_string())?;
                println!("{} frames shown, {} files in {}", shown.len(), paths.len(), run.out.display());
                Ok(())
            });
            if let Err(e) = result {
                eprintln!("fald-sim: {e}");
                return ExitCode::FAILURE;
            }
            ExitCode::SUCCESS
        }
        _ => {
            eprint!("{HELP}");
            ExitCode::FAILURE
        }
    }
}
