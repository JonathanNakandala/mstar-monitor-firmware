//! Spec plus a choice of rows becomes a [`Plan`]: each `sets` entry is resolved to RIU bytes through the spec's own
//! addressing and filed as a served byte, a latch arm, a packet byte, a paged window entry or a timeline step.

use super::options::Options;
use super::plan::{Ack, Arm, LatchDef, Origin, Phase, Plan};
use super::spec::{RegSpec, Spec};
use super::specparts::{ScenarioSpec, SetSpec};
use super::value::{self, Edit};
use super::{builder_dp, builder_end};
use crate::inputsignal::Tag;
use emu_core::{EmuError, EmuResult};
use std::collections::BTreeMap;

/// How the firmware acknowledges `reg`: its write mask, or a level for the event word when `Options::level_event`.
pub(super) fn ack_of(reg: &RegSpec, opts: &Options) -> Ack {
    if opts.level_event && reg.id == "hdmi.rx_ev_264" {
        Ack::Level
    } else {
        reg.write_mask.map_or(Ack::ClearOnes, Ack::Masked)
    }
}

/// Where an arm happens: at the start, at the first step of a timeline row, or at its last.
#[derive(Clone, Copy, PartialEq, Eq)]
pub(super) enum When {
    Start,
    FirstStep,
    LastStep,
}

/// A packet window being filled by one or more rows.
pub(super) struct Packet {
    pub row: String,
    pub tag: Tag,
    pub bytes: BTreeMap<u32, u8>,
}

pub(super) struct Builder<'a> {
    pub spec: &'a Spec,
    pub opts: &'a Options,
    pub plan: Plan,
    pub packets: BTreeMap<String, Packet>,
    pub steps: Vec<Phase>,
    pub arms: Vec<(Arm, When)>,
    pub capture: Option<String>,
    pub detach: bool,
    pub hdmi: bool,
    pub dp: bool,
    pub dp_window: usize,
    pub avi_vic: Option<u8>,
}

fn invalid(why: &str) -> EmuError {
    EmuError::InvalidArgument(format!("scenario: {why}"))
}

impl<'a> Builder<'a> {
    pub(super) fn new(spec: &'a Spec, opts: &'a Options) -> Self {
        Self {
            spec,
            opts,
            plan: Plan { rx: opts.rx, ..Plan::default() },
            packets: BTreeMap::new(),
            steps: Vec::new(),
            arms: Vec::new(),
            capture: None,
            detach: false,
            hdmi: false,
            dp: false,
            dp_window: 0,
            avi_vic: None,
        }
    }

    pub(super) fn dp_rx(&self) -> u32 {
        self.spec.ports.iter().find(|p| p.record_index == 1).map_or(1, |p| p.rx_index)
    }

    pub(super) fn rx_of(&self, reg: &RegSpec) -> u32 {
        if reg.block.starts_with("dp") { self.dp_rx() } else { self.opts.rx }
    }

    pub(super) fn origin(&mut self, register: &str, row: &str, tag: Tag) -> usize {
        self.plan.origins.push(Origin { register: register.to_owned(), row: row.to_owned(), tag });
        self.plan.origins.len() - 1
    }

    /// The registers as the row names them: `pm.cable_hdmi0` is the pin of HDMI 1, HDMI 2 has `pm.cable_hdmi1`.
    fn lookup(&self, id: &str) -> Option<&'a RegSpec> {
        let renamed = (self.opts.rx == 1).then(|| id.replace("_hdmi0", "_hdmi1"));
        self.spec.register(renamed.as_deref().unwrap_or(id))
    }

    pub(super) fn put_scalar(&mut self, reg: &RegSpec, row: &ScenarioSpec, set: &SetSpec) {
        let values = value::phases(&set.value);
        if values.is_empty() {
            self.plan.ignored.push(format!("{}: {} = {:?} (no number)", row.id, set.reg, set.value));
            return;
        }
        let o = self.origin(&reg.id, &row.id, set.tag);
        let rx = self.rx_of(reg);
        if reg.id.starts_with("pm.cable_hdmi") {
            // Only bit 0 of the pin register is the cable; the other bits stay the latch's (as in the Python port).
            self.plan.masks.extend((0..u32::from(reg.bytes)).map(|k| (self.spec.byte_of(reg, rx, k), 0x01)));
        }
        for (i, v) in values.iter().enumerate() {
            let bytes = (0..u32::from(reg.bytes)).map(|k| (self.spec.byte_of(reg, rx, k), (*v >> (8 * k)) as u8, o));
            if values.len() == 1 {
                self.plan.initial.bytes.extend(bytes);
            } else {
                while self.steps.len() <= i {
                    self.steps.push(Phase::default());
                }
                if let Some(step) = self.steps.get_mut(i) {
                    step.bytes.extend(bytes);
                }
            }
        }
    }

    fn latch(&mut self, reg: &RegSpec, row: &ScenarioSpec, set: &SetSpec) {
        let rx = self.rx_of(reg);
        let addr = self.spec.byte_of(reg, rx, 0);
        let bits = value::bit_mask(&set.value).or_else(|| value::first_number(&set.value));
        let Some(bits) = bits else {
            self.plan.ignored.push(format!("{}: {} = {:?} (no bits)", row.id, set.reg, set.value));
            return;
        };
        if !self.plan.latches.iter().any(|l| l.addr == addr) {
            let origin = self.origin(&reg.id, &row.id, set.tag);
            let ack = ack_of(reg, self.opts);
            let ack_addr = reg.write_handles.first().map(|h| self.spec.byte_of_handle(reg, rx, *h));
            self.plan.latches.push(LatchDef { addr, size: reg.bytes, ack, ack_addr, origin });
        }
        let when = if set.value.contains("again") {
            When::LastStep
        } else if set.value.contains("transition") {
            When::FirstStep
        } else {
            When::Start
        };
        self.arms.push((Arm { addr, bits }, when));
    }

    fn packet(&mut self, reg: &RegSpec, row: &ScenarioSpec, set: &SetSpec) {
        let packet = self.packets.entry(reg.id.clone()).or_insert_with(|| Packet {
            row: row.id.clone(),
            tag: set.tag,
            bytes: BTreeMap::new(),
        });
        for edit in value::packet_edits(&set.value) {
            match edit {
                Edit::Set(i, v) => packet.bytes.insert(i, v),
                Edit::Or(i, v) => packet.bytes.insert(i, packet.bytes.get(&i).copied().unwrap_or(0) | v),
            };
        }
    }

    fn set(&mut self, row: &ScenarioSpec, set: &SetSpec) {
        if set.reg.starts_with("capture.") {
            self.capture = Some(set.reg.clone());
            return;
        }
        if set.reg == "dp rows" && set.value.contains("detached") {
            self.detach = true;
            self.dp = true;
            return;
        }
        let Some(reg) = self.lookup(&set.reg) else {
            self.plan.ignored.push(format!("{}: {} (not a register of the spec: {})", row.id, set.reg, set.value));
            return;
        };
        self.hdmi |= reg.block.starts_with("hdmi_");
        self.dp |= reg.block.starts_with("dp_");
        if self.spec.is_packet_window(reg) {
            self.packet(reg, row, set);
        } else if reg.role == "latch_w1c" || reg.role == "latch_event" {
            self.latch(reg, row, set);
        } else if reg.block == "dp_sdp" || reg.block == "dp_rx" {
            builder_dp::set(self, reg, row, set);
        } else if reg.role == "input" {
            self.put_scalar(reg, row, set);
        } else {
            self.plan.ignored.push(format!(
                "{}: {} (role {:?}: the firmware writes it, nothing is served)",
                row.id, set.reg, reg.role
            ));
        }
    }

    /// Rows in order, with the default base put first when no row is standalone (overlay, timeline and switch rows).
    fn select(&self, ids: &[&str]) -> EmuResult<Vec<&'a ScenarioSpec>> {
        let mut rows = Vec::new();
        for id in ids {
            rows.push(self.spec.scenario(id).ok_or_else(|| invalid(&format!("unknown row {id}")))?);
        }
        let standalone =
            |r: &ScenarioSpec| r.sets.iter().any(|s| s.reg == "hdmi.rx_clk_count" || s.reg.starts_with("dp."));
        if !rows.iter().any(|r| standalone(r)) {
            let base = self.spec.scenario(&self.opts.default_base);
            rows.insert(0, base.ok_or_else(|| invalid(&format!("unknown base {}", self.opts.default_base)))?);
        }
        Ok(rows)
    }
}

/// Builds the plan of the rows `ids` (base first; a missing base is `opts.default_base`).
///
/// # Errors
/// `InvalidArgument` for an unknown row id.
pub fn build(spec: &Spec, ids: &[&str], opts: &Options) -> EmuResult<Plan> {
    let mut b = Builder::new(spec, opts);
    let rows = b.select(ids)?;
    b.plan.rows = rows.iter().map(|r| r.id.clone()).collect();
    for row in &rows {
        for set in &row.sets {
            b.set(row, set);
        }
    }
    Ok(builder_end::finish(b))
}
