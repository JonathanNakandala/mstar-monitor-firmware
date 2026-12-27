//! The rules on synthetic instruction streams: each misuse is caught, and the well-behaved program is clean.

use super::monitor::Monitor;
use super::{Kind, StackConfig, StackRegion, StackReport};
use emu_aeon_decode::{BranchInsn, Enc, Insn, MemInsn};
use emu_core::{Reg, Width};

const TOP: u32 = 0x9000;
const RANGE: (u32, u32) = (0x2000, 0x3000);

fn reg(n: u8) -> Reg {
    Reg::new(n).unwrap()
}

/// A program as the monitor sees it: registers and the accesses of each instruction.
struct Sim {
    m: Monitor,
    r: [u32; 32],
}

impl Sim {
    fn new() -> Self {
        let region = StackRegion { name: "main".into(), low: 0x8000, high: TOP, exclusive: true, arm_pc: None };
        let config = StackConfig { regions: vec![region], ranges: vec![RANGE], stub_frame: 0x11c };
        let mut r = [0; 32];
        r[1] = TOP;
        r[10] = 0x1234;
        Self { m: Monitor::new(config, &r), r }
    }

    fn nop() -> Insn {
        Insn::Branch(BranchInsn::Jump { enc: Enc::Medium, link: false, target: 0 })
    }

    fn set(&mut self, pc: u32, n: usize, v: u32) {
        self.r[n] = v;
        self.m.insn(&Self::nop(), pc, &self.r);
    }

    fn frame(&mut self, pc: u32, bytes: i32) {
        self.set(pc, 1, self.r[1].wrapping_add_signed(-bytes));
    }

    fn mem(&mut self, pc: u32, write: bool, base: u8, src: u8, addr: u32) {
        let off = 0;
        let insn = if write {
            MemInsn::Store { enc: Enc::Long, width: Width::Word, ra: reg(base), off, rb: reg(src) }
        } else {
            MemInsn::Load { enc: Enc::Long, width: Width::Word, signed: false, rd: reg(3), ra: reg(base), off }
        };
        self.m.access(write, addr, 4);
        self.m.insn(&Insn::Mem(insn), pc, &self.r);
    }

    fn call(&mut self, pc: u32, target: u32) {
        self.r[9] = pc + 4;
        let jal = Insn::Branch(BranchInsn::Jump { enc: Enc::Long, link: true, target });
        self.m.insn(&jal, pc, &self.r);
    }

    fn report(mut self) -> StackReport {
        self.m.report()
    }
}

fn kinds(r: &StackReport) -> Vec<Kind> {
    r.findings.iter().filter(|f| f.violation).map(|f| f.kind).collect()
}

/// A caller with a 16-byte frame that saves r9 and calls a function in the tested range.
fn entered() -> Sim {
    let mut s = Sim::new();
    s.frame(0x1000, 16);
    s.mem(0x1004, true, 1, 9, TOP - 4);
    s.call(0x1008, 0x2000);
    s.frame(0x2000, 8);
    s.mem(0x2004, true, 1, 9, TOP - 16 - 4);
    s
}

#[test]
fn a_well_behaved_call_is_clean_and_measured() {
    let mut s = entered();
    s.mem(0x2008, false, 1, 0, TOP - 16 - 4);
    s.mem(0x200c, true, 5, 3, TOP - 16 + 4); // an output argument in the caller's frame
    s.frame(0x2010, -8);
    s.set(0x100c, 3, 0); // back at the return address
    let r = s.report();
    assert_eq!(kinds(&r), []);
    assert_eq!((r.contexts[0].depth, r.functions[0].frame, r.functions[0].calls), (24, 8, 1));
    assert!(r.findings.iter().any(|f| f.kind == Kind::CallerByPointer));
}

#[test]
fn a_store_below_r1_is_caught() {
    let mut s = entered();
    s.mem(0x2008, true, 5, 3, TOP - 16 - 8 - 4);
    assert_eq!(kinds(&s.report()), [Kind::WriteBelowSp]);
}

#[test]
fn a_store_into_the_callers_frame_by_r1_is_caught() {
    let mut s = entered();
    s.mem(0x2008, true, 1, 3, TOP - 12);
    assert_eq!(kinds(&s.report()), [Kind::CallerFrame]);
}

#[test]
fn overwriting_a_saved_return_address_through_a_pointer_is_caught() {
    let mut s = entered();
    s.mem(0x2008, true, 5, 3, TOP - 4);
    let r = s.report();
    assert_eq!(kinds(&r), [Kind::ClobberedSave]);
    assert_eq!(r.findings.iter().find(|f| f.violation).map(|f| f.detail), Some(0x1004));
}

#[test]
fn reading_a_fresh_slot_is_caught_in_the_range() {
    let mut s = entered();
    s.mem(0x2008, false, 1, 0, TOP - 16 - 8);
    assert_eq!(kinds(&s.report()), [Kind::ReadBeforeWrite]);
}

#[test]
fn running_off_the_bottom_and_an_odd_r1_are_caught() {
    let mut s = Sim::new();
    s.frame(0x1000, 0x1004);
    assert_eq!(kinds(&s.report()), [Kind::Overflow, Kind::CombinedOverflow]);
    let mut s = Sim::new();
    s.frame(0x1000, 2);
    assert_eq!(kinds(&s.report()), [Kind::MisalignedSp]);
}

#[test]
fn an_interrupt_is_counted_apart_and_added_to_the_worst_case() {
    let mut s = Sim::new();
    s.frame(0x1000, 0x800);
    let resume = s.r;
    s.m.tick(true);
    s.r[1] = (s.r[1] - 0x100) - 0x40;
    s.m.insn(&Sim::nop(), 0x4000, &s.r);
    s.m.tick(false);
    s.r = resume;
    s.set(0x1004, 3, 1);
    let r = s.report();
    assert_eq!((r.contexts[0].depth, r.interrupt.depth, r.worst_case), (0x800, 0x40, Some((0x95c, 0x1000 - 0x95c))));
    assert_eq!(kinds(&r), []);
}

#[test]
fn main_and_interrupt_together_can_overflow() {
    let mut s = Sim::new();
    s.frame(0x1000, 0xf00);
    s.m.tick(true);
    s.r[1] -= 0x110;
    s.m.insn(&Sim::nop(), 0x4000, &s.r);
    s.m.tick(false);
    let r = s.report();
    assert!(kinds(&r).contains(&Kind::CombinedOverflow), "{:?}", r.findings);
}

#[test]
fn an_interrupt_right_after_a_restore_starts_below_the_restored_r1() {
    let mut s = Sim::new();
    s.frame(0x1000, 0x800);
    s.m.restored(&s.r);
    s.m.tick(true);
    s.r[1] = (s.r[1] - 0x100) - 0x40;
    s.m.insn(&Sim::nop(), 0x4000, &s.r);
    s.m.tick(false);
    let r = s.report();
    assert_eq!((r.contexts[0].depth, r.interrupt.depth, r.worst_case), (0x800, 0x40, Some((0x95c, 0x1000 - 0x95c))));
    assert_eq!(kinds(&r), []);
}

#[test]
fn a_restore_into_a_stack_not_yet_armed_takes_it_up() {
    let region = StackRegion { name: "main".into(), low: 0x8000, high: TOP, exclusive: true, arm_pc: Some(0x1000) };
    let config = StackConfig { regions: vec![region], ranges: vec![RANGE], stub_frame: 0x11c };
    let mut r = [0; 32];
    let mut m = Monitor::new(config, &r);
    r[1] = TOP - 0x20;
    m.restored(&r);
    let report = m.report();
    assert_eq!((report.contexts[0].name.as_str(), report.contexts[0].depth), ("main", 0x20));
}
