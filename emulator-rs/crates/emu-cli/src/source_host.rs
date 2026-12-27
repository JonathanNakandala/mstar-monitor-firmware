//! The host-side verbs of a source file during `emu run --source` (S5): `host_read` (an EDID read through the emulator's
//! models), `edid_change` (the EDID presented changes) and `ddc` (a DDC/CI message through the emulator's own `DdcHost`).
//! The run is cut at each verb's tick; the verbs run with the machine at the top of its main loop. Everything is the
//! emulator's: nothing opens a device, and a `ddc` message that is not a read is refused at parse unless the file sets
//! `allow_writes`.

use crate::errors::usage;
use crate::source_cmd::load;
use crate::source_serve::{model_of, serve};
use emu_machine::{DdcHost, DdcMap, Machine, RunEnd, Session};
use emu_source::{Action, Clock, build_edid, inspect, preset};
use std::collections::BTreeMap;
use std::path::Path;

/// What a host verb does.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum HostAction {
    /// Read these EDID blocks.
    Read(Vec<u8>),
    /// Present this preset.
    Edid(String),
    /// Send this DDC/CI message.
    Ddc(Vec<u8>),
}

/// One host verb at a tick.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct HostStep {
    /// Ticks since the attach.
    pub at: u64,
    /// The port.
    pub port: String,
    /// The verb.
    pub action: HostAction,
}

/// The host verbs of a source file, in time order.
///
/// # Errors
/// The file does not load; a host verb on the instruction clock (the host verbs run on ticks).
pub fn steps(path: &Path) -> anyhow::Result<Vec<HostStep>> {
    let file = load(path)?;
    let mut out = Vec::new();
    for e in file.timeline.resolved() {
        let (port, action) = match &e.action {
            Action::HostRead { port, blocks, .. } => (port, HostAction::Read(blocks.clone())),
            Action::EdidChange { port, preset, .. } => (port, HostAction::Edid(preset.clone())),
            Action::Ddc { port, payload } => (port, HostAction::Ddc(payload.clone())),
            _ => continue,
        };
        if e.clock == Clock::Insns {
            let msg = format!("{}: $.timeline[{}]: host verbs run on the tick clock", path.display(), e.index);
            return Err(usage(msg));
        }
        out.push(HostStep { at: e.at, port: port.clone(), action });
    }
    Ok(out)
}

struct Host {
    edids: BTreeMap<String, (String, Vec<u8>)>,
}

impl Host {
    fn edid(&mut self, port: &str) -> anyhow::Result<&(String, Vec<u8>)> {
        if !self.edids.contains_key(port) {
            self.edids.insert(port.to_owned(), ("synthetic_uhd60".to_owned(), build("synthetic_uhd60")?));
        }
        self.edids.get(port).ok_or_else(|| usage("no EDID"))
    }

    fn run(&mut self, m: &mut Machine, step: &HostStep) -> anyhow::Result<()> {
        let (at, port) = (step.at, &step.port);
        match &step.action {
            HostAction::Edid(name) => {
                self.edids.insert(port.clone(), (name.clone(), build(name)?));
                eprintln!("source: edid_change {port} at {at} ticks: now presenting {name}");
            }
            HostAction::Read(blocks) => {
                let (name, edid) = self.edid(port)?.clone();
                let bytes = serve(port, &edid, blocks)?;
                let info = inspect(&bytes);
                let sums: Vec<&str> = info.checksums.iter().map(|c| if *c { "ok" } else { "bad" }).collect();
                eprintln!(
                    "source: host_read {port} at {at} ticks: blocks {blocks:?} of {name}, {} bytes through the {}, checksums [{}]",
                    bytes.len(),
                    model_of(port),
                    sums.join(", ")
                );
            }
            HostAction::Ddc(payload) => {
                let map = DdcMap::for_run(m.board()).map_err(usage)?;
                let reply = DdcHost::with_map(m, &[], map).send(payload, 0, 2).map_err(|e| usage(e.to_string()))?;
                eprintln!(
                    "source: ddc {port} at {at} ticks: sent {:02x?} ended {} reply {:02x?}",
                    reply.sent, reply.ended, reply.reply
                );
            }
        }
        Ok(())
    }
}

fn build(name: &str) -> anyhow::Result<Vec<u8>> {
    let spec = preset(name).ok_or_else(|| usage(format!("unknown EDID preset {name:?}")))?;
    build_edid(&spec).map_err(|e| usage(e.to_string()))
}

/// Runs `ticks` of the session, doing each host verb at its tick.
///
/// # Errors
/// A failing run, a DDC map the board lacks, an EDID the models cannot serve.
pub fn run(m: &mut Machine, session: &mut Session, ticks: u32, steps: &[HostStep]) -> anyhow::Result<RunEnd> {
    let mut host = Host { edids: BTreeMap::new() };
    let stop = |m: &Machine, e| crate::exec::stop(m, e);
    for step in steps {
        let until = u32::try_from(step.at).unwrap_or(u32::MAX).min(ticks);
        let now = session.elapsed(m).map_err(|e| stop(m, e))?;
        if until > now && session.run(m, until - now).map_err(|e| stop(m, e))? == RunEnd::Standby {
            return Ok(RunEnd::Standby);
        }
        if step.at > u64::from(ticks) {
            eprintln!(
                "source: {:?} at {} ticks is after the run ({ticks} ticks) and was not done",
                step.action, step.at
            );
            continue;
        }
        host.run(m, step)?;
    }
    let now = session.elapsed(m).map_err(|e| stop(m, e))?;
    if ticks > now { session.run(m, ticks - now).map_err(|e| stop(m, e)) } else { Ok(RunEnd::Time) }
}
