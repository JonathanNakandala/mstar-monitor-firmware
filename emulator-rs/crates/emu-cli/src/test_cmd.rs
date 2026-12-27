//! `emu test FILE...`: runs scenario files (JSON lines of requests and expectations, `emu_session::scenario`) and prints one JSON
//! report on stdout (`emu.test/1`). Exit status 0 when every expectation holds (or the scenario was skipped because a needed
//! file is absent), 1 when one does not, 2 when a scenario could not run (a request failed, a line is malformed, a file is
//! unreadable). The same safety rules as `emu serve` apply: stdio and the scratch folder only, no network.

use crate::errors::usage;
use clap::Args;
use emu_session::Server;
use emu_session::scenario::{run, summarize};
use serde_json::{Value, json};
use std::path::PathBuf;

/// `emu test`.
#[derive(Args, Debug)]
#[command(
    after_help = "Access: reads the files you name. Writes only under the folder given with `--scratch`, and starts in the one given with `--cache-dir`. No network."
)]
pub struct TestArgs {
    /// Test files, one JSON object a line. The format: `emulator-rs/docs/serve.md`.
    #[arg(required = true, value_name = "FILE")]
    pub files: Vec<PathBuf>,
    /// The folder for everything a test writes. It is made if missing.
    #[arg(long, value_name = "DIR")]
    pub scratch: PathBuf,
    /// Where a `load` with `"cache": true` keeps started machines (default: `boot-cache` in the scratch folder).
    #[arg(long, value_name = "DIR")]
    pub cache_dir: Option<PathBuf>,
    /// Saved settings for every `load` that names none (`emulator-rs/docs/settings_profiles.md`). Dell UP2718Q
    /// only.
    #[arg(long, value_name = "FILE")]
    pub settings: Option<PathBuf>,
    /// Replace `{NAME}` in the test files by VALUE (repeatable), such as `IMAGE=firmware.bin`. `{SCRATCH}` is
    /// always the scratch folder.
    #[arg(long = "var", value_name = "NAME=VALUE")]
    pub vars: Vec<String>,
    /// Add to the report which modelled or guessed hardware the code at `LO:HI` relied on (repeatable).
    #[arg(long, value_name = "LO:HI")]
    pub trust: Vec<String>,
}

/// Runs the scenarios; the exit status is the report's.
pub fn run_all(a: &TestArgs) -> anyhow::Result<u8> {
    let vars: Vec<(String, String)> = a
        .vars
        .iter()
        .map(|v| {
            v.split_once('=')
                .map(|(k, x)| (k.to_owned(), x.to_owned()))
                .ok_or_else(|| usage(format!("--var {v}: expected NAME=VALUE")))
        })
        .collect::<Result<_, _>>()?;
    let mut vars = vars;
    vars.push(("SCRATCH".to_owned(), a.scratch.display().to_string()));
    let settings = crate::load::settings(a.settings.as_deref())?;
    let trust = crate::trust_flags::config(&a.trust)?;
    let mut reports: Vec<Value> = Vec::new();
    for f in &a.files {
        let shown = f.display().to_string();
        let report = match std::fs::read_to_string(f) {
            Ok(text) => {
                let server = Server::new(&a.scratch, a.cache_dir.clone()).map_err(usage)?;
                let mut server = server.with_settings(settings.clone()).with_trust(trust.clone());
                let mut report = run(&mut server, &text, &shown, &vars);
                if trust.is_some()
                    && let Some(o) = report.as_object_mut()
                {
                    o.insert("trust".into(), server.trust_json().unwrap_or(Value::Null));
                }
                report
            }
            Err(e) => json!({"file": shown, "name": shown, "status": "error", "requests": 0, "failed": 0,
                "expectations": [], "error": format!("{shown}: {e}")}),
        };
        eprintln!("emu test: {shown}: {}", report.get("status").and_then(Value::as_str).unwrap_or("?"));
        reports.push(report);
    }
    let report = summarize(&reports);
    println!("{}", serde_json::to_string_pretty(&report)?);
    Ok(report.get("exit").and_then(Value::as_u64).and_then(|c| u8::try_from(c).ok()).unwrap_or(2))
}
