//! What the monitor found: depth per stack and per interrupt, frame use per function, and the findings.

use serde_json::{Value, json};
use std::collections::BTreeMap;
use std::fmt::Write;

/// Call chain entries shown per context.
const CHAIN_SHOWN: usize = 40;

/// The kinds of finding.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub enum Kind {
    /// r1 went below the bottom of its stack.
    Overflow,
    /// The deepest main line plus the deepest interrupt do not fit in the stack.
    CombinedOverflow,
    /// r1 left a known stack for an unknown address.
    LeftStack,
    /// r1 is not a multiple of 4.
    MisalignedSp,
    /// A store below r1.
    WriteBelowSp,
    /// A store over a slot that holds a saved register or return address of a live frame.
    ClobberedSave,
    /// Code under test stored into its caller's frame with r1 as the base.
    CallerFrame,
    /// Code under test stored into its caller's frame through a pointer (usually an output argument).
    CallerByPointer,
    /// A load of a frame byte nothing has stored to.
    ReadBeforeWrite,
    /// A store within the 4-byte red zone below r1, outside the code under test.
    RedZoneWrite,
    /// A load below r1.
    ReadBelowSp,
}

impl Kind {
    /// The name in reports.
    #[must_use]
    pub const fn name(self) -> &'static str {
        match self {
            Self::Overflow => "overflow",
            Self::CombinedOverflow => "combined_overflow",
            Self::LeftStack => "left_stack",
            Self::MisalignedSp => "misaligned_sp",
            Self::WriteBelowSp => "write_below_sp",
            Self::ClobberedSave => "clobbered_save",
            Self::CallerFrame => "caller_frame",
            Self::CallerByPointer => "caller_by_pointer",
            Self::ReadBeforeWrite => "read_before_write",
            Self::RedZoneWrite => "red_zone_write",
            Self::ReadBelowSp => "read_below_sp",
        }
    }
}

/// One finding, aggregated over `(kind, violation, pc)`.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Finding {
    /// What was seen.
    pub kind: Kind,
    /// Fails the check (the others are notes).
    pub violation: bool,
    /// The instruction.
    pub pc: u32,
    /// Times seen.
    pub count: u64,
    /// Address and r1 of the first time.
    pub addr: u32,
    /// r1 of the first time.
    pub sp: u32,
    /// Bytes below r1 or above the frame; for a clobbered save the pc of the save.
    pub detail: u32,
}

#[derive(Default)]
pub(crate) struct Findings(BTreeMap<(Kind, bool, u32), Finding>);

impl Findings {
    pub(crate) fn add(&mut self, kind: Kind, violation: bool, pc: u32, addr: u32, sp: u32, detail: u32) {
        let new = Finding { kind, violation, pc, count: 0, addr, sp, detail };
        self.0.entry((kind, violation, pc)).or_insert(new).count += 1;
    }
}

/// The depth reached on one stack, or by interrupts.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct ContextUse {
    /// The stack's name.
    pub name: String,
    /// `(low, high)` of the stack, if known.
    pub bounds: Option<(u32, u32)>,
    /// Deepest use in bytes below the empty stack (interrupt: below the handler's entry).
    pub depth: u32,
    /// r1 at that moment.
    pub sp: u32,
    /// The calls open then: `(callee, r1 at the call)`, outermost first.
    pub chain: Vec<(u32, u32)>,
    top_seen: u32,
}

#[derive(Default)]
pub(crate) struct Usage {
    lines: BTreeMap<String, ContextUse>,
    interrupt: ContextUse,
    pub(crate) interrupts: u64,
    /// Stub bytes to add to the interrupt depth (nested delivery).
    pub(crate) stub: u32,
}

impl Usage {
    pub(crate) fn main_line(
        &mut self,
        name: &str,
        (top, bounds): (Option<u32>, Option<(u32, u32)>),
        sp: u32,
        chain: impl Fn() -> Vec<(u32, u32)>,
    ) {
        if !self.lines.contains_key(name) {
            let fresh = ContextUse { name: name.to_owned(), sp, top_seen: sp, ..ContextUse::default() };
            self.lines.insert(name.to_owned(), fresh);
        }
        let Some(u) = self.lines.get_mut(name) else { return };
        u.bounds = bounds;
        u.top_seen = u.top_seen.max(sp);
        let depth = top.unwrap_or(u.top_seen).saturating_sub(sp);
        if depth > u.depth {
            (u.depth, u.sp, u.chain) = (depth, sp, chain());
        }
    }

    pub(crate) fn interrupt(&mut self, depth: u32, sp: u32, chain: impl Fn() -> Vec<(u32, u32)>) {
        if depth > self.interrupt.depth {
            (self.interrupt.depth, self.interrupt.sp, self.interrupt.chain) = (depth, sp, chain());
        }
    }
}

/// Frame use of one function of a tested range.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct FunctionUse {
    /// Its first instruction in the range.
    pub entry: u32,
    /// Times it ran.
    pub calls: u64,
    /// Deepest use by its own instructions, in bytes below r1 at the call.
    pub frame: u32,
    /// The same with everything it called.
    pub with_callees: u32,
}

/// The results.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct StackReport {
    /// One per stack the main line ran on.
    pub contexts: Vec<ContextUse>,
    /// Interrupt use: depth below the handler's entry, the stub bytes to add, and interrupts seen.
    pub interrupt: ContextUse,
    /// Stub bytes of the nested delivery.
    pub stub: u32,
    /// Interrupts seen.
    pub interrupts: u64,
    /// `(bytes, free)` for the exclusive stacks: deepest main line plus deepest interrupt; negative free does not fit.
    pub worst_case: Option<(u32, i64)>,
    /// The functions of the tested ranges.
    pub functions: Vec<FunctionUse>,
    /// Violations and notes.
    pub findings: Vec<Finding>,
    /// Instructions the monitor saw.
    pub instructions: u64,
}

impl StackReport {
    pub(crate) fn build(usage: &Usage, found: &Findings, functions: Vec<FunctionUse>, instructions: u64) -> Self {
        let contexts: Vec<ContextUse> = usage.lines.values().cloned().collect();
        let mut findings: Vec<Finding> = found.0.values().copied().collect();
        let irq = if usage.interrupts == 0 { 0 } else { usage.interrupt.depth + usage.stub };
        // the firmware's main stack is the largest one with bounds
        let main = contexts.iter().filter_map(|c| c.bounds.map(|(lo, hi)| (hi - lo, c.depth))).max();
        let worst_case = main.map(|(size, depth)| (depth + irq, i64::from(size) - i64::from(depth + irq)));
        if let Some((bytes, free)) = worst_case
            && free < 0
        {
            let f = Finding {
                kind: Kind::CombinedOverflow,
                violation: true,
                pc: 0,
                count: 1,
                addr: 0,
                sp: 0,
                detail: bytes,
            };
            findings.push(f);
        }
        let (interrupt, stub, interrupts) = (usage.interrupt.clone(), usage.stub, usage.interrupts);
        Self { contexts, interrupt, stub, interrupts, worst_case, functions, findings, instructions }
    }

    /// Distinct findings that fail the check.
    #[must_use]
    pub fn violations(&self) -> usize {
        self.findings.iter().filter(|f| f.violation).count()
    }

    /// The report as JSON (`emu run --stack-json`, the `stack` op of `emu serve`).
    #[must_use]
    pub fn to_json(&self) -> Value {
        let chain = |c: &ContextUse| c.chain.iter().rev().take(CHAIN_SHOWN).rev().map(|x| json!(x)).collect::<Vec<_>>();
        let contexts: Vec<Value> = self
            .contexts
            .iter()
            .map(|c| {
                let free = c.bounds.map(|(lo, hi)| i64::from(hi - lo) - i64::from(c.depth));
                json!({"name": c.name, "low": c.bounds.map(|b| b.0), "high": c.bounds.map(|b| b.1), "depth": c.depth,
                    "free": free, "sp": c.sp, "chain": chain(c)})
            })
            .collect();
        let functions: Vec<Value> = self
            .functions
            .iter()
            .map(|f| json!({"entry": f.entry, "calls": f.calls, "frame": f.frame, "with_callees": f.with_callees}))
            .collect();
        let findings: Vec<Value> = self
            .findings
            .iter()
            .map(|f| {
                json!({"kind": f.kind.name(), "violation": f.violation, "pc": f.pc, "count": f.count, "addr": f.addr,
                    "sp": f.sp, "detail": f.detail})
            })
            .collect();
        json!({
            "violations": self.violations(), "instructions": self.instructions, "contexts": contexts,
            "interrupt": {"count": self.interrupts, "depth": self.interrupt.depth, "stub": self.stub,
                "chain": chain(&self.interrupt)},
            "worst_case": self.worst_case.map(|(bytes, free)| json!({"bytes": bytes, "free": free})),
            "functions": functions, "findings": findings,
        })
    }

    /// The report for people.
    #[must_use]
    pub fn text(&self) -> String {
        let mut s = String::new();
        for c in &self.contexts {
            let bounds = c.bounds.map_or_else(
                || "size not known".to_owned(),
                |(lo, hi)| format!("{lo:#x}..{hi:#x}, {} free", i64::from(hi - lo) - i64::from(c.depth)),
            );
            let _ = writeln!(s, "stack {}: deepest {} bytes ({bounds}), r1 {:#x}", c.name, c.depth, c.sp);
        }
        let _ = writeln!(
            s,
            "interrupts: {}, deepest {} bytes below the handler's entry, plus {} for the stub",
            self.interrupts, self.interrupt.depth, self.stub
        );
        if let Some((bytes, free)) = self.worst_case {
            let _ = writeln!(s, "worst case (main line + interrupt): {bytes} bytes, {free} free");
        }
        for f in &self.functions {
            let _ = writeln!(
                s,
                "function {:#x}: calls {}, frame {}, with callees {}",
                f.entry, f.calls, f.frame, f.with_callees
            );
        }
        for f in &self.findings {
            let class = if f.violation { "VIOLATION" } else { "note" };
            let _ = writeln!(
                s,
                "{class} {} at pc {:#x}: {} times, first addr {:#x} r1 {:#x} detail {:#x}",
                f.kind.name(),
                f.pc,
                f.count,
                f.addr,
                f.sp,
                f.detail
            );
        }
        let _ = writeln!(s, "stack check: {} violations, {} instructions seen", self.violations(), self.instructions);
        s
    }
}
