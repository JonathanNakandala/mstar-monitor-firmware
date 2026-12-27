//! `ddc-conform IMAGE`: a DDC/CI and MCCS conformance run of one firmware in the offline emulator. Every check starts from
//! the same booted snapshot. Output: a plain summary, then `check <tab> verdict <tab> detail`. No device, no transport.

use ddc_validate::cli::{self, Args, Spec, number};
use ddc_validate::firmware::{self, Overrides, yes_no};
use std::process::ExitCode;

#[path = "ddc_conform/session.rs"]
mod session;

#[path = "ddc_conform/framing.rs"]
mod framing;

#[path = "ddc_conform/features.rs"]
mod features;

#[path = "ddc_conform/plain.rs"]
mod plain;

use session::Session;

const HELP: &str =
    "ddc-conform FIRMWARE: how well a firmware follows the DDC/CI rules. It runs the firmware in the emulator and never
talks to a monitor. The monitor is recognised from the file, and its settings are used.

  --json              print everything as one JSON object
  --board ID          a monitor id or a board folder, when the file is not recognised
  --map FILE          where the firmware keeps received messages, in place of the board's own map
  --limit N           most instructions until the firmware waits for messages
  --no-pm-peer yes|no leave out the model of the second processor
  --port-var ADDR     the byte in which the firmware notes which port asked
  --poke ADDR=BYTE    change a byte after the start; can be repeated
  --watch ADDR        also show this byte before and after a change of input; can be repeated
  --peek ADDR         only show this byte and what each port answers for the input, no checks; can be repeated
  -h, --help          this text

Exit code: 0 no FAIL, 1 at least one FAIL, 2 wrong use, or the check could not be done.";

const SPEC: Spec = Spec {
    valued: &["--board", "--map", "--limit", "--no-pm-peer", "--port-var", "--poke", "--watch", "--peek"],
    switches: &["--json"],
    max_bare: 1,
};

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    if cli::wants_help(&args) {
        println!("{HELP}");
        return ExitCode::SUCCESS;
    }
    match cli::parse(&args, SPEC).and_then(|a| run(&a)) {
        Ok(code) => ExitCode::from(code),
        Err(e) => {
            eprintln!("error: {e}\n`ddc-conform --help` shows the options.");
            ExitCode::from(2)
        }
    }
}

fn address(text: &str) -> Result<u32, String> {
    u32::try_from(number(text)?).map_err(|e| format!("{text}: {e}"))
}

fn addresses(a: &Args, name: &str) -> Result<Vec<u32>, String> {
    a.all(name).iter().map(|v| address(v)).collect()
}

fn run(a: &Args) -> Result<u8, String> {
    let image = a.bare.first().ok_or("give a firmware file")?;
    let poke = |v: &String| {
        let (at, b) = v.split_once('=').ok_or("--poke ADDR=BYTE")?;
        Ok::<_, String>((address(at)?, address(b)?))
    };
    let pokes = a.all("--poke").iter().map(poke).collect::<Result<Vec<_>, _>>()?;
    let (watch, peeks) = (addresses(a, "--watch")?, addresses(a, "--peek")?);
    let port_var = a.one("--port-var").map(address).transpose()?;
    let overrides = Overrides {
        board: a.one("--board").map(str::to_owned),
        map: a.one("--map").map(str::to_owned),
        limit: a.number("--limit")?,
        no_pm_peer: a.one("--no-pm-peer").map(|v| yes_no("--no-pm-peer", v)).transpose()?,
    };
    eprintln!("Starting the firmware in the emulator. This can take some minutes.");
    let f = firmware::boot(image, &overrides)?;
    let rules = f.rules;
    let mut s = Session::new(f.machine, f.map, &pokes)?;
    if !peeks.is_empty() {
        return peek(&mut s, &peeks);
    }
    let done = framing::checks(&mut s)
        .and_then(|()| features::checks(&mut s, port_var.or(rules.port_var)))
        .and_then(|()| features::switch_values(&mut s, &watch));
    if let Err(e) = done {
        // What was found so far is worth showing, but it is no verdict.
        s.log.iter().for_each(|l| println!("{}\t{}\t{}", l.check, l.verdict, l.detail));
        return Err(format!("stopped before the end: {e}"));
    }
    s.finish();
    Ok(plain::report(&s.log, s.with_data, &rules).print(a.has("--json")))
}

/// Booted RAM and Get VCP 60 on each port only, no checks.
fn peek(s: &mut Session, addresses: &[u32]) -> Result<u8, String> {
    for a in addresses {
        println!("peek\tNOTE\t{a:#010x} = {:02x}", s.peek(*a)?);
    }
    for port in 0..4 {
        s.reset()?;
        let d = s.raw(&session::frame(&[1, 0x60]), port)?;
        let v =
            Session::parse_get(0x60, d.as_deref()).map_or_else(|| "no answer".into(), |v| format!("{:04X}", v.current));
        println!("input\tNOTE\tport{port} Get 60 = {v}");
    }
    Ok(0)
}
