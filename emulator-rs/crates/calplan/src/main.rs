//! `calplan`: a dry run by construction (nothing here can reach a monitor). Prints the plan as JSON.
//!
//! ```text
//! calplan hdr --current FILE --target FILE [--restore]
//! calplan cal --slot 1|2 --current FILE --target FILE [--restore]
//! ```
//! FILE is the factory tables (3978 bytes), or a CAL slot (its first 13888 bytes are used).
#![allow(clippy::print_stdout, clippy::print_stderr)]

use std::fmt::Write as _;
use std::process::ExitCode;

use calplan::{CAL_RECORD, Plan, plan_cal, plan_hdr, plan_hdr_restore};
use serde_json::json;

fn value<'a>(args: &'a [String], name: &str) -> Option<&'a str> {
    args.iter().position(|a| a == name).and_then(|i| args.get(i + 1)).map(String::as_str)
}

fn run(args: &[String]) -> Result<Plan, String> {
    let kind = args.first().map(String::as_str).ok_or("say hdr or cal")?;
    let restore = args.iter().any(|a| a == "--restore");
    let read = |name: &str| {
        let path = value(args, name).ok_or_else(|| format!("{name} FILE is required"))?;
        std::fs::read(path).map_err(|e| format!("{path}: {e}"))
    };
    let (current, target) = (read("--current")?, read("--target")?);
    let plan = match kind {
        "hdr" if restore => plan_hdr_restore(&current, &target),
        "hdr" => plan_hdr(&current, &target),
        "cal" => {
            let slot = value(args, "--slot").and_then(|s| s.parse().ok()).ok_or("--slot 1|2 is required")?;
            let head = |b: &[u8]| b.get(..CAL_RECORD).map_or_else(|| b.to_vec(), <[u8]>::to_vec);
            plan_cal(slot, &head(&current), &head(&target), restore)
        }
        other => return Err(format!("unknown kind {other:?}")),
    };
    plan.map_err(|e| format!("refused: {e}"))
}

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    match run(&args) {
        Ok(plan) => {
            let (pages, worst) = plan.wear();
            let writes: Vec<_> = plan
                .writes
                .iter()
                .map(|w| {
                    let hex = w.data.iter().fold(String::new(), |mut s, b| {
                        let _ = write!(s, "{b:02x}");
                        s
                    });
                    json!({"offset": w.offset, "hex": hex})
                })
                .collect();
            println!(
                "{}",
                json!({"schema": "calplan/1", "bytes": plan.bytes(), "pages": pages,
                    "most_cycles_on_one_page": worst, "writes": writes})
            );
            ExitCode::SUCCESS
        }
        Err(why) => {
            eprintln!("{why}");
            ExitCode::from(2)
        }
    }
}
