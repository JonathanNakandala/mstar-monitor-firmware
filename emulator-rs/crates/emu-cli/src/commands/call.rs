//! `emu call`: call one firmware function on a booted machine and report what it returned (`Machine::call`).
//!
//! The machine boots to the first main-loop call (or the application entry, or stays at reset), optionally runs some
//! ticks as a session (the OSD and display set-up need about 2,000), then the function is called with r3.. = the
//! arguments and r9 = a return address nothing executes. The result of a normal return is r11 (r3 is printed too, the
//! step functions of the OSD answer there). Registers and memory stay as the function left them; the command ends there.

use crate::cli::Image;
use crate::cli_hw::word;
use crate::errors::usage;
use crate::exec::stop;
use crate::load;
use clap::{Args, ValueEnum};
use emu_machine::{BOOT_LIMIT, CallEnd, CallObservation, CallOptions, Machine, Phase, Session};
use serde_json::json;

/// Where the machine is when the function is called.
#[derive(ValueEnum, Debug, Clone, Copy, PartialEq, Eq)]
pub enum At {
    /// Not at all, for a function that needs nothing set up.
    Reset,
    /// Until the main program starts.
    App,
    /// Until its main loop runs (the default).
    MainLoop,
}

/// `emu call`.
#[derive(Args, Debug)]
#[command(after_help = "Access: reads the files you name. Writes only the file given with `--trust-json`.")]
pub struct CallArgs {
    /// Image.
    #[command(flatten)]
    pub image: Image,
    /// Address of the function (decimal or 0x hex).
    #[arg(value_parser = word)]
    pub addr: u32,
    /// Arguments of the function (registers r3 and up), at most 6; comma separated or repeated.
    #[arg(long = "args", value_name = "N", value_delimiter = ',', value_parser = word)]
    pub args: Vec<u32>,
    /// Also stop at this address (repeatable).
    #[arg(long = "stop", value_name = "ADDR", value_parser = word)]
    pub stops: Vec<u32>,
    /// Give up the call after this many instructions, with exit status 1.
    #[arg(long, default_value_t = 3_000_000)]
    pub limit: u64,
    /// How far to start the firmware before the call.
    #[arg(long, value_enum, default_value = "main-loop")]
    pub at: At,
    /// Ticks to let the firmware run after that, before the call. Drawing functions need about 2,000.
    #[arg(long, default_value_t = 0)]
    pub settle: u32,
    /// Go on at unknown registers instead of stopping.
    #[arg(long)]
    pub learn: bool,
    /// Give up the boot after this many instructions.
    #[arg(long, default_value_t = BOOT_LIMIT)]
    pub boot_limit: u64,
    /// Print one JSON object instead of text.
    #[arg(long)]
    pub json: bool,
    /// Also print the registers before and after, the stack writes, the hardware registers used and how the call
    /// ended. A call that hangs or fails is then a result, not an error.
    #[arg(long)]
    pub regs_after: bool,
    /// Put bytes into memory before the call: a JSON file `[{"addr": A, "old": HEX, "new": HEX}, ...]`. With `old`,
    /// those bytes must be there. Memory only, not registers or flash.
    #[arg(long, value_name = "FILE")]
    pub pokes: Option<std::path::PathBuf>,
    #[command(flatten)]
    pub trust: crate::trust_flags::TrustArgs,
}

/// The end of RAM: `--pokes` writes nothing above it (no register, flash view or SRAM).
const RAM_END: u64 = 0x1000_0000;

fn poke(m: &mut Machine, path: &std::path::Path) -> anyhow::Result<()> {
    let bad = |what: String| usage(format!("{}: {what}", path.display()));
    let list: Vec<serde_json::Value> =
        serde_json::from_slice(&load::read_file(path)?).map_err(|e| bad(e.to_string()))?;
    let hex = |v: &serde_json::Value| {
        let s = v.as_str()?;
        (0..s.len()).step_by(2).map(|i| u8::from_str_radix(s.get(i..i + 2)?, 16).ok()).collect::<Option<Vec<u8>>>()
    };
    for (i, p) in list.iter().enumerate() {
        let addr = p.get("addr").and_then(serde_json::Value::as_u64).and_then(|a| u32::try_from(a).ok());
        let (Some(addr), Some(new)) = (addr, p.get("new").and_then(hex)) else {
            return Err(bad(format!("entry {i}: addr (number) and new (hex) are needed")));
        };
        if u64::from(addr) + new.len() as u64 > RAM_END {
            return Err(bad(format!("entry {i}: {addr:#x} is not RAM")));
        }
        if let Some(old) = p.get("old").and_then(hex)
            && m.read_memory(addr, old.len()).map_err(|e| bad(e.to_string()))? != old
        {
            return Err(bad(format!("entry {i}: the bytes at {addr:#x} are not the expected ones")));
        }
        m.write_memory(addr, &new).map_err(|e| bad(e.to_string()))?;
    }
    Ok(())
}

fn stores(v: &[emu_machine::StackStore]) -> serde_json::Value {
    v.iter().map(|s| json!({"addr": s.addr, "size": s.size, "value": s.value, "pc": s.pc})).collect()
}

fn regs(o: &CallObservation) -> serde_json::Value {
    let pick = |r: &[u32; 32]| -> serde_json::Value {
        r.iter().enumerate().skip(1).map(|(i, v)| (format!("r{i}"), json!(*v))).collect()
    };
    json!({"before": pick(&o.before), "after": pick(&o.after)})
}

fn observed(a: &CallArgs, m: &mut Machine) -> anyhow::Result<u8> {
    let opts = CallOptions { limit: a.limit, ..CallOptions::default() };
    let o = m.call_observed(a.addr, &a.args, &a.stops, &opts).map_err(|e| stop(m, e))?;
    if a.json {
        let detail = match &o.end {
            CallEnd::Fault(t) => json!(t),
            CallEnd::Stopped(pc) => json!(pc),
            _ => json!(null),
        };
        println!(
            "{}",
            json!({"addr": a.addr, "args": a.args, "end": o.end.name(), "detail": detail, "pc": o.pc, "r11": o.result(),
                   "instructions": o.instructions, "registers": regs(&o), "frame_stores": stores(&o.frame_stores),
                   "caller_stores": stores(&o.caller_stores), "mmio_reads": o.mmio_reads, "mmio_writes": o.mmio_writes})
        );
        return Ok(0);
    }
    println!(
        "{}  r11 {:#010x}  {} instructions  mmio {} reads {} writes",
        o.end.name(),
        o.result(),
        o.instructions,
        o.mmio_reads,
        o.mmio_writes
    );
    for (i, (b, a)) in o.before.iter().zip(&o.after).enumerate().skip(1) {
        let mark = if b == a { ' ' } else { '*' };
        println!("  r{i:<2} {b:#010x} -> {a:#010x} {mark}");
    }
    for (label, v) in [("frame", &o.frame_stores), ("caller", &o.caller_stores)] {
        for s in v {
            println!(
                "  {label} store {} byte(s) at {:#010x} = {:#010x} (block {:#010x})",
                s.size, s.addr, s.value, s.pc
            );
        }
    }
    Ok(0)
}

fn boot(m: &mut Machine, a: &CallArgs) -> anyhow::Result<()> {
    match a.at {
        At::Reset => {
            if a.settle > 0 {
                return Err(usage("--settle needs the main loop (--at main-loop)"));
            }
        }
        At::App => {
            if a.settle > 0 {
                return Err(usage("--settle needs the main loop (--at main-loop)"));
            }
            m.run_to_phase(Phase::App).map_err(|e| stop(m, e))?;
        }
        At::MainLoop => {
            m.main_loop().and_then(|at| m.run_until(&[at], a.boot_limit)).map_err(|e| stop(m, e))?;
            if a.settle > 0 {
                let mut session = Session::attach(m, true).map_err(|e| stop(m, e))?;
                let ran = session.run(m, a.settle);
                session.close(m);
                ran.map_err(|e| stop(m, e))?;
            }
        }
    }
    Ok(())
}

/// Runs the command.
pub fn run(a: &CallArgs) -> anyhow::Result<u8> {
    if a.args.len() > Machine::CALL_MAX_ARGS {
        return Err(usage(format!("{} arguments, at most {}", a.args.len(), Machine::CALL_MAX_ARGS)));
    }
    let mut m = load::machine_with(&a.image, a.learn, None)?;
    boot(&mut m, a)?;
    if let Some(path) = &a.pokes {
        poke(&mut m, path)?;
    }
    a.trust.attach(&mut m)?;
    if a.regs_after {
        let code = observed(a, &mut m);
        a.trust.finish(&mut m)?;
        return code;
    }
    let before = m.cpu.icount;
    let called = m.call(a.addr, &a.args, &a.stops, a.limit).map_err(|e| stop(&m, e));
    a.trust.finish(&mut m)?;
    let pc = called?;
    let returned = pc == Machine::CALL_RETURN;
    let (r11, r3, used) = (m.cpu.r[11], m.cpu.r[3], m.cpu.icount - before);
    if a.json {
        println!(
            "{}",
            json!({"addr": a.addr, "args": a.args, "returned": returned, "pc": pc, "r11": r11, "r3": r3,
                   "instructions": used, "icount": m.cpu.icount})
        );
    } else if returned {
        println!("returned r11 {r11:#010x} r3 {r3:#010x}  {used} instructions");
    } else {
        println!("stopped at {pc:#010x}  r11 {r11:#010x} r3 {r3:#010x}  {used} instructions");
    }
    Ok(0)
}
