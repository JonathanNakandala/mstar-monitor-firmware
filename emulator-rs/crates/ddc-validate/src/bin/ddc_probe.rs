//! `ddc-probe IMAGE (caps|sweep|readback|stale|truncated|raw)`: chained DDC probes on ONE offline emulator machine (set then
//! get, stale-buffer reuse, capability string readout). The emulator only: no device, no transport.

use ddc_validate::caps;
use ddc_validate::cli::{self, Args, Spec};
use ddc_validate::emu::{self, Run};
use ddc_validate::firmware::{self, Overrides, yes_no};
use ddc_validate::report::hex;
use ddc_validate::vendor::Family;
use emu_machine::{DdcHost, DdcMap, Machine};
use std::process::ExitCode;

#[path = "ddc_probe/raw.rs"]
mod raw;

const HELP: &str =
    "ddc-probe FIRMWARE PROBE: a closer look at one thing. It runs the firmware in the emulator and never talks to a
monitor. It prints what happens and gives no verdict; for that, use ddc-conform.

  caps        the list of supported codes, piece by piece
  sweep       ask for all 256 codes and compare with the list
  readback    set brightness, contrast, gains and volume, and read them again
  stale       questions without a code after a complete one
  truncated   \"set\" messages that are too short
  raw         one question with wrong lengths and checksums; --code HEX for another code than 10

  --board ID          a monitor id or a board folder, when the file is not recognised
  --map FILE          where the firmware keeps received messages, in place of the board's own map
  --limit N           most instructions until the firmware waits for messages
  --no-pm-peer yes|no leave out the model of the second processor
  -h, --help          this text

Exit code: 0 the probe ran, 2 wrong use, or it could not run.";

const PROBES: [&str; 6] = ["caps", "sweep", "readback", "stale", "truncated", "raw"];

const SPEC: Spec =
    Spec { valued: &["--board", "--map", "--limit", "--no-pm-peer", "--code"], switches: &[], max_bare: 2 };

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    if cli::wants_help(&args) {
        println!("{HELP}");
        return ExitCode::SUCCESS;
    }
    match cli::parse(&args, SPEC).and_then(|a| run(&a)) {
        Ok(()) => ExitCode::SUCCESS,
        Err(e) => {
            eprintln!("error: {e}\n`ddc-probe --help` shows the probes and options.");
            ExitCode::from(2)
        }
    }
}

/// The machine, its DDC map and a snapshot of it at the first pass (for probes whose messages must not influence each
/// other: the emulator has no transmit interrupt, so a firmware that counts unacknowledged replies fills up).
struct Probe {
    machine: Machine,
    map: DdcMap,
    base: Vec<u8>,
    family: Family,
}

impl Probe {
    fn send(&mut self, payload: &[u8]) -> Result<Run, String> {
        let r = DdcHost::with_map(&mut self.machine, &[], self.map.clone())
            .send(payload, 0, 2)
            .map_err(|e| e.to_string())?;
        Ok(Run { sent: r.sent, ended: r.ended, reply: r.reply, hung_at: r.hung_at })
    }

    /// As [`Probe::send`] on the machine as it was before the first message.
    fn send_fresh(&mut self, payload: &[u8]) -> Result<Run, String> {
        let base = std::mem::take(&mut self.base);
        self.machine.restore(&base).map_err(|e| e.to_string())?;
        self.base = base;
        self.send(payload)
    }

    /// `(result, max, current)` of a Get VCP, `None` if the reply was not a Get VCP reply.
    fn get(&mut self, code: u8) -> Result<Option<(u8, u16, u16)>, String> {
        let r = self.send(&[1, code])?;
        let d = r.reply.get(1..r.reply.len().saturating_sub(1)).unwrap_or(&[]);
        Ok(match d {
            [2, res, c, _, mh, ml, ch, cl] if *c == code => {
                Some((*res, u16::from_be_bytes([*mh, *ml]), u16::from_be_bytes([*ch, *cl])))
            }
            _ => None,
        })
    }
}

fn run(a: &Args) -> Result<(), String> {
    let [image, probe] = a.bare.as_slice() else { return Err("give a firmware file and a probe".into()) };
    // Before the start of the firmware, which takes a while.
    if !PROBES.contains(&probe.as_str()) {
        return Err(format!("unknown probe {probe}: one of {}", PROBES.join(", ")));
    }
    let code = a.one("--code").map_or(Ok(0x10), |c| {
        u8::from_str_radix(c.trim_start_matches("0x"), 16).map_err(|_| format!("--code: not a hex byte: {c:?}"))
    })?;
    let f = firmware::boot(
        image,
        &Overrides {
            board: a.one("--board").map(str::to_owned),
            map: a.one("--map").map(str::to_owned),
            limit: a.number("--limit")?,
            no_pm_peer: a.one("--no-pm-peer").map(|v| yes_no("--no-pm-peer", v)).transpose()?,
        },
    )?;
    println!("Rules: {}", f.rules.describe());
    let base = f.machine.snapshot();
    let mut p = Probe { machine: f.machine, map: f.map, base, family: f.rules.family };
    match probe.as_str() {
        "caps" => caps_probe(&mut p),
        "sweep" => sweep(&mut p),
        "readback" => readback(&mut p),
        "stale" => stale(&mut p),
        "truncated" => truncated(&mut p),
        _ => raw::probe(&mut p.machine, &p.map, code),
    }
}

fn read_caps(p: &mut Probe, quiet: bool) -> Result<String, String> {
    let (mut frags, mut offset) = (Vec::new(), 0u16);
    loop {
        let [hi, lo] = offset.to_be_bytes();
        let r = p.send_fresh(&[0xF3, hi, lo])?;
        for f in &emu::judge(&r, p.family) {
            println!("fragment at {offset}: {f}");
        }
        let d = r.reply.get(1..r.reply.len().saturating_sub(1)).unwrap_or(&[]);
        let [0xE3, _, _, data @ ..] = d else {
            return Err(format!("offset {offset}: not a capabilities reply: {}", hex(&r.reply)));
        };
        frags.push((offset, data.to_vec()));
        if data.len() < 32 || frags.len() > 80 {
            break;
        }
        offset += data.len() as u16;
    }
    let (text, fs) = caps::reassemble(&frags);
    if !quiet {
        println!("{} fragments, {} bytes\n{text}", frags.len(), text.len());
        for f in fs.into_iter().chain(caps::parse(&text).1) {
            println!("{f}");
        }
    }
    Ok(text)
}

fn caps_probe(p: &mut Probe) -> Result<(), String> {
    read_caps(p, false).map(|_| ())
}

/// Get VCP on all 256 codes: which answer, how, and how that compares with the capability string.
fn sweep(p: &mut Probe) -> Result<(), String> {
    let advertised: Vec<u8> = caps::parse(&read_caps(p, true)?).0.vcp.iter().map(|e| e.code).collect();
    let (mut supported, mut odd) = (Vec::new(), 0);
    for code in 0..=255u8 {
        let r = p.send_fresh(&[1, code])?;
        let d = r.reply.get(1..r.reply.len().saturating_sub(1)).unwrap_or(&[]);
        match d {
            [2, 0, _, _, mh, ml, ch, cl] => {
                supported.push(code);
                println!(
                    "{code:02X} answers: max {} current {}",
                    u16::from_be_bytes([*mh, *ml]),
                    u16::from_be_bytes([*ch, *cl])
                );
            }
            [2, 1, ..] => {}
            _ => {
                odd += 1;
                println!("{code:02X}: reply {} ({})", hex(&r.reply), r.ended);
            }
        }
        let skip = ["vcp-unsupported-values", "vcp-range", "vcp-access", "vendor"];
        for f in emu::judge(&r, p.family).iter().filter(|f| !skip.contains(&f.rule)) {
            println!("{code:02X}: {f}");
        }
    }
    println!("supported ({}): {}", supported.len(), hex(&supported));
    println!("advertised ({}): {}", advertised.len(), hex(&advertised));
    let only = |a: &[u8], b: &[u8]| hex(&a.iter().copied().filter(|c| !b.contains(c)).collect::<Vec<_>>());
    println!("answer Get but not advertised: {}", only(&supported, &advertised));
    println!("advertised but Get unsupported: {}", only(&advertised, &supported));
    println!("non-Get-reply answers: {odd}");
    Ok(())
}

/// Set then Get on the continuous controls: does the value read back?
fn readback(p: &mut Probe) -> Result<(), String> {
    for code in [0x10u8, 0x12, 0x16, 0x18, 0x1A, 0x62] {
        let Some((res, max, cur)) = p.get(code)? else {
            println!("{code:02X}: no Get reply");
            continue;
        };
        if res != 0 {
            println!("{code:02X}: unsupported");
            continue;
        }
        for v in [0u16, max / 2, max, max.saturating_add(1), 0xFFFF] {
            let [hi, lo] = v.to_be_bytes();
            p.send(&[3, code, hi, lo])?;
            let back = p.get(code)?.map(|x| x.2);
            let verdict = if back == Some(v) { "ok" } else { "DIFFERS" };
            let back = back.map_or_else(|| "nothing".into(), |b| b.to_string());
            println!("{code:02X}: max {max} start {cur} set {v} read back {back} {verdict}");
        }
    }
    Ok(())
}

/// Does a Get with no code byte answer from the previous message's bytes?
fn stale(p: &mut Probe) -> Result<(), String> {
    for prior in [0x10u8, 0x12, 0x16] {
        p.send(&[1, prior])?;
        let r = p.send(&[1])?;
        println!("Get {prior:02X} then Get with no code: {}", hex(&r.reply));
        let r = p.send(&[0xF3])?;
        println!("  then F3 with no offset: {}", hex(&r.reply));
    }
    Ok(())
}

fn shown(value: Option<(u8, u16, u16)>) -> String {
    value.map_or_else(
        || "no answer".into(),
        |(result, max, now)| format!("result {result}, maximum {max}, current {now}"),
    )
}

/// Set VCP frames that are too short: is the value applied from stale bytes?
fn truncated(p: &mut Probe) -> Result<(), String> {
    let before = p.get(0x10)?;
    println!("brightness before: {}", shown(before));
    p.send(&[3, 0x10, 0, 0x21])?;
    println!("after full set 0x21: {}", shown(p.get(0x10)?));
    for short in [&[3u8, 0x10, 0x00][..], &[3, 0x10], &[3]] {
        p.send(&[3, 0x10, 0, 0x30])?;
        p.send(&[3, 0x12, 0x01, 0x55])?; // stale bytes: contrast 0x155 then a short brightness set
        p.send(short)?;
        println!("{} -> brightness: {}; contrast: {}", hex(short), shown(p.get(0x10)?), shown(p.get(0x12)?));
    }
    Ok(())
}
