//! HDMI and input scenarios: a data-driven port of the spec (`hdmi_input_spec.json`) onto the register
//! file. The spec is parsed at load time and is the only source of register addresses, offsets, roles and row values.
//!
//! **Every row is `proposed`**: its values are derived from firmware code and public packet formats, not measured, and
//! each served byte is logged with the spec register, row and evidence tag ([`AccessLog`]) so a measurement can replace it.
//!
//! One module per concern: `spec` (the JSON), `addressing` (handles and bytes), `value` (value text), `plan` (resolved
//! data), `builder*` (spec to plan), `latch` (write-1-to-clear flags and one-shot events), `paged` (the `DisplayPort`
//! packet window), `capture` and `modes` (capture rows), `core` (the running state and timeline), `log`, `rule`.
//! Evidence tags: [C] confirmed in the firmware, [I] inferred, [U] unknown.

// Prose names of packets and signals (InfoFrame, DisplayPort, FreeSync) are not code.
#![allow(clippy::doc_markdown)]

pub mod addressing;
mod builder;
mod builder_dp;
mod builder_end;
mod capture;
mod core;
pub mod documented;
mod latch;
mod log;
mod modes;
mod options;
pub mod osd_rows;
mod paged;
pub mod pip_pbp;
mod plan;
mod rule;
mod spec;
mod specparts;
pub mod usb_select;
mod value;

pub use self::core::{Core, Requests};
pub use builder::build;
pub use log::{AccessLog, Served};
pub use modes::{Mode, mode_of_vic};
pub use options::Options;
pub use plan::{Ack, Arm, LatchDef, Origin, PagedDef, Phase, Plan, STATUS, STATUS_LISTED, Varying};
pub use rule::{ScenarioHandle, ScenarioRule};
pub use spec::{RegSpec, Spec};
pub use specparts::{CaptureField, CaptureSpec, PortSpec, ScenarioSpec, SetSpec};

use emu_core::EmuResult;
use std::cell::RefCell;
use std::rc::Rc;

/// A scenario ready to attach: the resolved plan and how it repeats packets.
#[derive(Clone, Debug)]
pub struct Scenario {
    plan: Plan,
    rearm: Option<u32>,
    rearm_events: bool,
}

impl Scenario {
    /// The rows `ids` of `spec` (an overlay, timeline or switch row gets `options.default_base` underneath).
    ///
    /// # Errors
    /// `InvalidArgument` for an unknown row id.
    pub fn new(spec: &Spec, ids: &[&str], options: &Options) -> EmuResult<Self> {
        Ok(Self { plan: build(spec, ids, options)?, rearm: options.rearm_ticks, rearm_events: options.rearm_events })
    }

    /// As [`Scenario::new`] on the checked-in spec.
    ///
    /// # Errors
    /// `InvalidArgument` for an unknown row id, `InvalidImage` if the spec does not parse.
    pub fn from_embedded(ids: &[&str], options: &Options) -> EmuResult<Self> {
        Self::new(&Spec::embedded()?, ids, options)
    }

    /// The resolved plan.
    #[must_use]
    pub fn plan(&self) -> &Plan {
        &self.plan
    }

    /// Starts it at tick 0: the running state, shared with the register rule.
    #[must_use]
    pub fn start(self) -> ScenarioHandle {
        Rc::new(RefCell::new(Core::new(self.plan, self.rearm, self.rearm_events)))
    }

    /// Status of every row: always `proposed`.
    #[must_use]
    pub fn status(&self) -> &'static str {
        STATUS
    }
}

#[cfg(test)]
mod audio_clock_tests;
#[cfg(test)]
mod rules_tests;
#[cfg(test)]
mod spec_tests;
#[cfg(test)]
mod tests;
