//! The assumption list, built from the baseline: what was read before anything wrote it, what was written and read back,
//! the profile's constants, strobes and stubs, and the model's own constants.

use crate::guard::{handle, protected};
use crate::perturb::{Change, Eeprom};
use crate::scenario::World;
use anyhow::Result;
use emu_bus::DocumentedData;
use emu_devices::inputsignal::displayport_4k60;
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone)]
pub(crate) struct Case {
    pub id: String,
    pub change: Change,
    /// Narrower cases, run only if this one had an effect.
    pub members: Vec<Case>,
}

impl Case {
    fn new(id: String, change: Change) -> Self {
        Self { id, change, members: Vec::new() }
    }

    pub(crate) fn addresses(&self) -> BTreeSet<u32> {
        match &self.change {
            Change::Reset(l) => l.iter().map(|x| x.0).collect(),
            Change::Fixed(l) => l.iter().map(|x| x.0).collect(),
            Change::Unfix(a) => [*a].into(),
            _ => BTreeSet::new(),
        }
    }
}

/// What the baseline runs touched.
#[derive(Default)]
pub(crate) struct Seen {
    pub unwritten: BTreeSet<u32>,
    /// Access address -> (loads, stores, pc of the first access).
    pub uses: BTreeMap<u32, (u64, u64, u32)>,
}

/// Units (16-bit registers: the aligned group of four byte addresses) grouped by register bank.
fn by_bank(addrs: impl Iterator<Item = u32>) -> BTreeMap<u32, BTreeMap<u32, Vec<u32>>> {
    let mut out: BTreeMap<u32, BTreeMap<u32, Vec<u32>>> = BTreeMap::new();
    for a in addrs.filter(|a| !protected(*a)) {
        out.entry(handle(a) >> 8).or_default().entry(a & !3).or_default().push(a);
    }
    out
}

/// A case over `units`, with its two halves as members: an effect is narrowed down to single registers by bisection.
fn bisect(prefix: &str, scope: &str, units: &[(u32, Vec<u32>)], name: &str, v: u8) -> Case {
    let list = units.iter().flat_map(|u| u.1.iter().copied());
    let change = match prefix {
        "reset" => Change::Reset(list.map(|a| (a, v)).collect()),
        _ => Change::Fixed(list.map(|a| (a, u32::from(v) * 0x0101_0101)).collect()),
    };
    let label = match units {
        [(one, _)] => format!("{one:#010x}"),
        [(low, _), .., (high, _)] => format!("{scope}:{low:#010x}-{high:#010x}"),
        [] => scope.to_owned(),
    };
    let mut case = Case::new(format!("{prefix}:{label}:{name}"), change);
    if units.len() > 1 {
        let (low, high) = units.split_at(units.len() / 2);
        case.members = vec![bisect(prefix, scope, low, name, v), bisect(prefix, scope, high, name, v)];
    }
    case
}

fn grouped(prefix: &str, addrs: &[u32], values: &[(&str, u8)]) -> Vec<Case> {
    let mut out = Vec::new();
    for (bank, units) in by_bank(addrs.iter().copied()) {
        let units: Vec<(u32, Vec<u32>)> = units.into_iter().collect();
        for (name, v) in values {
            out.push(bisect(prefix, &format!("bank{bank:04x}"), &units, name, *v));
        }
    }
    out
}

fn constants(seen: &Seen) -> Result<(Vec<Case>, BTreeSet<u32>)> {
    let board = World::board()?;
    let mut out = Vec::new();
    let mut special = BTreeSet::new();
    for (a, v) in &board.fixed_reads {
        special.insert(*a);
        if protected(*a) {
            continue;
        }
        let case =
            |name: String, value: u32| Case::new(format!("fixed:{a:#010x}:{name}"), Change::Fixed(vec![(*a, value)]));
        let mut inverted = case("inverted".into(), !v & 0xffff);
        // Single bits only where the whole-value changes did something.
        inverted.members = (0..16).map(|b| case(format!("bit{b}"), v ^ (1 << b))).collect();
        out.push(inverted);
        out.push(case("zero".into(), 0));
        out.push(case("ones".into(), 0xffff));
        out.push(Case::new(format!("fixed:{a:#010x}:latch"), Change::Unfix(*a)));
    }
    let mut strobes: BTreeMap<u32, u8> =
        [0xA020_5E09, 0xA020_5E15, 0xA020_5E21, 0xA020_5E2D].into_iter().map(|a| (a, 0x80)).collect();
    strobes.insert(0xA020_5FE0, 0x08);
    strobes.extend(DocumentedData::embedded().self_clearing);
    for (a, mask) in strobes {
        special.insert(a);
        if !protected(a) && seen.uses.contains_key(&a) {
            let change = Change::Fixed(vec![(a, u32::from(mask) * 0x0101)]);
            out.push(Case::new(format!("strobe:{a:#010x}:never-clears"), change));
        }
    }
    for d in board.devices.iter().filter(|d| d.kind == "boot-stub") {
        out.push(Case::new(format!("device:{}:absent", d.id), Change::DropDevice(d.id.clone())));
    }
    Ok((out, special))
}

/// The values of the source model, the ones nobody has read from a real receiver.
fn source() -> Vec<Case> {
    let mut out = Vec::new();
    for row in displayport_4k60().iter().filter(|r| !protected(r.address)) {
        for (name, v) in [("inverted", !row.value), ("plus1", row.value.wrapping_add(1))] {
            let id = format!("signal:{:#010x}:{name}", row.address);
            out.push(Case::new(id, Change::Signal(row.address, v)));
        }
    }
    out
}

fn model() -> Vec<Case> {
    let mut out = vec![Case::new("model:none".into(), Change::None)];
    let mut add = |id: &str, c: Change| out.push(Case::new(format!("model:{id}"), c));
    for b in [0x00, 0xff, 0xa5] {
        add(&format!("dram-fill-{b:02x}"), Change::DramFill(b));
    }
    for b in [0x00, 0xff] {
        add(&format!("sram-fill-{b:02x}"), Change::SramFill(b));
    }
    for v in [0xffff_ffff, 0xdead_beef] {
        add(&format!("cpu-regs-{v:08x}"), Change::CpuRegs(v));
    }
    for t in [500, 1000, 1999, 2001, 4000, 8000, 20_000] {
        add(&format!("tick-{t}"), Change::Tick(t));
    }
    add("sr-mask-4", Change::SrMask(4));
    add("tick-vector-delivery", Change::Vector);
    add("tick-budget-20000", Change::Budget(20_000));
    add("no-delay-hooks", Change::NoDelayHooks);
    for q in ["bg_bnf_is_vendor", "mul_sets_high", "bg_bf_is_13_bit", "mtspr1_stores_to_memory", "sr_flag_mirror"] {
        add(&format!("quirk-flip-{q}"), Change::Quirk(q));
    }
    add("eeprom-erased", Change::Eeprom(Eeprom::Erased));
    add("eeprom-all-zero", Change::Eeprom(Eeprom::Zero));
    add("eeprom-absent", Change::Eeprom(Eeprom::Absent));
    out
}

pub(crate) fn all(seen: &Seen) -> Result<Vec<Case>> {
    let (mut out, special) = constants(seen)?;
    out.extend(model());
    out.extend(source());
    let unwritten: Vec<u32> = seen.unwritten.iter().copied().filter(|a| !special.contains(a)).collect();
    let values = [("ff", 0xff), ("5a", 0x5a)];
    out.extend(grouped("reset", &unwritten, &values));
    // Written and read back: the model latches; hardware may change the bits (status) or not keep them.
    let back: Vec<u32> = seen
        .uses
        .iter()
        .filter(|(a, u)| u.0 > 0 && u.1 > 0 && !special.contains(a) && !seen.unwritten.contains(a))
        .map(|(a, _)| *a)
        .collect();
    out.extend(grouped("readback", &back, &[("00", 0x00), ("ff", 0xff)]));
    Ok(out)
}
