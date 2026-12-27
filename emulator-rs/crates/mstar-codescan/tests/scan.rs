//! Made-up programs, encoded here instruction by instruction, with known functions, calls, texts and tables.
#![allow(missing_docs)]

use mstar_codescan::{RefKind, Scan, StartKind, scan};

const BASE: u32 = 0x0012_3400;
const RET: [u8; 2] = 0x8529_u16.to_be_bytes(); // bt.jr r9

#[derive(Default)]
struct Asm(Vec<u8>);

impl Asm {
    fn here(&self) -> usize {
        self.0.len()
    }
    fn half(&mut self, w: u16) {
        self.0.extend(w.to_be_bytes());
    }
    fn long(&mut self, w: u32) {
        self.0.extend(w.to_be_bytes());
    }
    /// `bt.addi r1,-8`: the stack set-up.
    fn enter(&mut self) -> usize {
        let at = self.here();
        self.half(0x9c00 | 1 << 5 | 0x18);
        at
    }
    fn leave(&mut self) {
        self.half(0x9c00 | 1 << 5 | 8);
        self.0.extend(RET);
    }
    fn jump(&mut self, to: usize, link: bool) {
        let off = (to as u32).wrapping_sub(self.here() as u32) & 0x01ff_ffff;
        self.long(0xe400_0000 | off << 1 | u32::from(!link));
    }
    /// `bg.movhi rD,hi` and `bg.ori rD,rD,lo`.
    fn address(&mut self, rd: u32, to: usize) -> usize {
        let v = BASE + to as u32;
        self.long(0xc000_0001 | rd << 21 | (v >> 16) << 5);
        let at = self.here();
        self.long(0xc800_0000 | rd << 21 | rd << 16 | v & 0xffff);
        at
    }
    fn nop_to(&mut self, at: usize) {
        while self.here() < at {
            self.half(0x8001);
        }
        assert_eq!(self.here(), at);
    }
    fn zero_to(&mut self, at: usize) {
        assert!(self.here() <= at);
        self.0.resize(at, 0);
    }
    fn word(&mut self, to: usize) {
        self.0.extend((BASE + to as u32).to_le_bytes());
    }
}

fn kind(s: &Scan, at: usize) -> Option<StartKind> {
    s.starts.iter().find(|x| x.at == at).map(|x| x.kind)
}

fn run(a: &Asm) -> Scan {
    scan(&a.0, BASE, &[])
}

#[test]
fn a_called_function_is_found_with_its_caller() {
    let mut a = Asm::default();
    a.enter();
    let call = a.here();
    a.jump(0x40, true);
    a.leave();
    a.nop_to(0x40);
    a.enter();
    a.leave();
    let leaf_call = a.enter() + 2;
    a.jump(0x80, true);
    a.leave();
    a.nop_to(0x80);
    a.0.extend(RET);
    a.zero_to(0x100);
    let s = run(&a);
    assert_eq!(kind(&s, 0x40), Some(StartKind::Called));
    assert_eq!(kind(&s, 0x80), Some(StartKind::Called), "a leaf without a stack set-up is known by its call");
    assert!(s.calls.iter().any(|c| (c.from, c.to, c.jump) == (call, 0x40, false)));
    assert!(s.calls.iter().any(|c| (c.from, c.to) == (leaf_call, 0x80)));
    assert_eq!(s.areas.len(), 1);
    assert!(s.areas[0].end <= 0x82, "the zeros behind the code are not code");
}

/// A function that is called, which hands its result over with a jump, uses a jump table and two texts.
fn rich() -> Asm {
    let mut a = Asm::default();
    a.enter(); // 0
    a.jump(0x40, true);
    a.leave();
    a.nop_to(0x40);
    a.enter();
    a.address(3, 0x304);
    a.address(5, 0x200);
    a.half(0x8400 | 7 << 5 | 9); // bt.jr r7: the switch
    a.nop_to(0x60);
    a.leave(); // case 0
    a.leave(); // case 1
    a.nop_to(0x7e);
    a.half(0x9801 | 3 << 5); // bt.movi r3,1: not reached, and runs into the next one
    assert_eq!(a.here(), 0x80); // reached by nothing but a word in the data
    a.half(0x9800 | 3 << 5 | 1); // bt.movi r3,1
    a.0.extend(RET);
    assert_eq!(a.enter(), 0x84); // reached by nothing at all
    a.leave();
    a.zero_to(0x200);
    a.word(0x60);
    a.word(0x64);
    a.zero_to(0x240);
    a.word(0x80);
    a.word(0x320);
    a.zero_to(0x304);
    a.0.extend(b"first text\0");
    a.zero_to(0x320);
    a.0.extend(b"second text\0");
    a.zero_to(0x400);
    a
}

#[test]
fn each_way_of_finding_a_function_is_named() {
    let s = run(&rich());
    assert_eq!((kind(&s, 0x40), kind(&s, 0x84)), (Some(StartKind::Called), Some(StartKind::Guess)));
    assert_eq!((kind(&s, 0x60), kind(&s, 0x64)), (None, None), "a case of a switch is no function");
    let of_0x40 = s.starts.iter().find(|x| x.at == 0x40).unwrap();
    assert!(of_0x40.stack && of_0x40.end >= 0x68, "the cases belong to the function: {of_0x40:x?}");
}

#[test]
fn a_pointer_to_a_function_without_a_stack_set_up_needs_the_end_of_other_code_before_it() {
    let mut a = rich();
    assert_eq!(kind(&run(&a), 0x80), None);
    a.0[0x7e..0x80].copy_from_slice(&RET);
    assert_eq!(kind(&run(&a), 0x80), Some(StartKind::Pointer));
    a.0[0x7c..0x80].copy_from_slice(&[RET[0], RET[1], 0x80, 0x01]);
    assert_eq!(kind(&run(&a), 0x80), Some(StartKind::Pointer), "padding in between does not matter");
}

#[test]
fn built_addresses_and_pointers_lead_to_texts() {
    let a = rich();
    let s = run(&a);
    let texts: Vec<&[u8]> = s.texts.iter().map(|t| &a.0[t.start..t.end]).collect();
    assert_eq!(texts, [b"first text".as_slice(), b"second text"]);
    let hit: Vec<_> = s.refs.iter().filter(|r| r.value == BASE + 0x304).collect();
    assert_eq!(hit.len(), 1);
    assert_eq!((hit[0].at, hit[0].kind), (0x46, RefKind::Built));
    assert!(s.pointers.iter().any(|p| (p.at, p.to, p.table) == (0x244, 0x320, 0x240)));
}

#[test]
fn a_jump_to_a_function_behind_another_one_is_a_start() {
    let mut a = Asm::default();
    a.enter();
    a.jump(0x20, true);
    a.jump(0x40, true);
    a.leave();
    a.nop_to(0x20);
    a.enter();
    a.jump(0x60, false);
    a.nop_to(0x40);
    a.enter();
    a.leave();
    a.nop_to(0x5e);
    a.0.extend(RET);
    a.half(0x9801 | 3 << 5);
    a.0.extend(RET);
    a.zero_to(0x100);
    let s = run(&a);
    assert_eq!(kind(&s, 0x60), Some(StartKind::Called));
    assert!(s.calls.iter().any(|c| c.to == 0x60 && c.jump));
}

#[test]
fn a_first_function_behind_zeros_is_found_at_any_place() {
    for zeros in 0x40..0x44 {
        let mut a = Asm::default();
        a.zero_to(zeros);
        a.enter(); // nothing refers to it
        a.jump(zeros + 0x10, true);
        a.leave();
        a.nop_to(zeros + 0x10);
        a.enter();
        a.leave();
        a.zero_to(0x100);
        let s = run(&a);
        let found: Vec<_> = s.starts.iter().map(|x| (x.at, x.kind)).collect();
        assert_eq!(found, [(zeros, StartKind::Guess), (zeros + 0x10, StartKind::Called)]);
    }
}

/// Eight texts at uneven places, each used once.
fn with_texts() -> Asm {
    let places = [0x200, 0x20b, 0x219, 0x22c, 0x241, 0x259, 0x277, 0x298];
    let mut a = Asm::default();
    a.enter();
    a.jump(0x10, true);
    a.leave();
    a.nop_to(0x10);
    a.enter();
    for p in places {
        a.address(3, p);
    }
    a.leave();
    for p in places {
        a.zero_to(p);
        a.0.extend(b"some text\0");
    }
    a.zero_to(0x400);
    a
}

#[test]
fn the_load_address_is_checked_against_all_others() {
    let a = with_texts();
    let good = run(&a).fit;
    assert_eq!((good.built, good.texts, good.given), (8, 8, 8));
    assert!(good.other_hits <= 2, "{good:?}");
    let wrong = scan(&a.0, BASE + 0x400, &[]).fit;
    assert!(wrong.given <= 2);
    assert_eq!((wrong.other, wrong.other_hits), (BASE, 8));
}

#[test]
fn closed_spans_are_neither_read_nor_followed() {
    let a = rich();
    let all = run(&a);
    let s = scan(&a.0, BASE, &[(0x300, 0x310), (0x40, 0x44)]);
    assert_eq!(s.texts.len(), all.texts.len() - 1);
    for (from, to) in [(0x300, 0x310), (0x40, 0x44)] {
        assert!(s.starts.iter().all(|x| !(from..to).contains(&x.at)));
        assert!(s.calls.iter().all(|c| !(from..to).contains(&c.to) && !(from..to).contains(&c.from)));
        assert!(s.refs.iter().all(|r| !(from..to).contains(&r.at)));
        assert!(s.texts.iter().all(|t| t.end <= from || t.start >= to));
    }
}

#[test]
fn code_that_goes_into_a_closed_span_is_noted_apart() {
    let mut a = Asm::default();
    a.enter();
    a.jump(0x40, true); // a call of an open function
    a.jump(0x80, true); // a call into the closed span
    a.leave();
    a.nop_to(0x40);
    a.enter();
    a.jump(0x60, true);
    a.leave();
    a.nop_to(0x60);
    a.jump(0x84, false); // a jump into it
    a.nop_to(0x80);
    a.enter();
    a.leave();
    a.nop_to(0xa0);
    let all = scan(&a.0, BASE, &[]);
    assert!(all.calls_closed.is_empty() && all.calls.iter().any(|c| c.to == 0x80), "{:x?}", all.calls);
    let s = scan(&a.0, BASE, &[(0x80, 0x90)]);
    let into: Vec<_> = s.calls_closed.iter().map(|c| (c.to, c.jump)).collect();
    assert_eq!(into, [(0x80, false), (0x84, true)]);
    assert!(s.calls.iter().all(|c| !(0x80..0x90).contains(&c.to)));
    assert_eq!(s.calls_outside, 0);
}

#[test]
fn a_closed_span_inside_a_function_ends_what_is_known_of_it() {
    let s = scan(&rich().0, BASE, &[(0x46, 0x47)]);
    assert!(s.starts.iter().all(|x| x.at >= 0x47 || x.end <= 0x46), "{:x?}", s.starts);
    assert!(s.refs.iter().all(|r| r.value != BASE + 0x304));
}

#[test]
fn a_text_ends_with_a_zero_byte() {
    let app = b"\xffnot a text\xffa real text\0abc\0----------\0";
    let s = scan(app, BASE, &[]);
    let found: Vec<_> = s.texts.iter().map(|t| &app[t.start..t.end]).collect();
    assert_eq!(found, [b"a real text"]);
}

#[test]
fn a_call_forgets_the_registers_that_a_function_may_change() {
    let mut a = Asm::default();
    a.enter();
    a.jump(0x40, true);
    a.leave();
    a.nop_to(0x20);
    a.enter();
    a.jump(0x30, true);
    a.leave();
    a.nop_to(0x30);
    a.0.extend(RET);
    a.nop_to(0x40);
    a.enter();
    for rd in [3, 10] {
        a.long(0xc000_0001 | rd << 21 | (BASE >> 16) << 5); // the upper half before the call, the lower half after it
        a.jump(0x30, true);
        a.long(0xc800_0000 | rd << 21 | rd << 16 | (0x3400 + rd));
    }
    a.leave();
    a.zero_to(0x100);
    let s = run(&a);
    let built: Vec<u32> = s.refs.iter().map(|r| r.value).collect();
    assert_eq!(built, [BASE + 10], "r3 may be changed by the called function, r10 is given back");
}

#[test]
fn random_bytes_and_odd_sizes_give_nothing_and_do_not_fail() {
    let mut x = 1u32;
    let noise: Vec<u8> = std::iter::repeat_with(|| {
        x = x.wrapping_mul(1_664_525).wrapping_add(1_013_904_223);
        (x >> 24) as u8
    })
    .take(200_000)
    .collect();
    let s = scan(&noise, BASE, &[(5, 3), (199_999, 900_000)]);
    assert!(s.starts.len() <= 2, "{}", s.starts.len());
    for n in 0..8 {
        assert_eq!(scan(&noise[..n], u32::MAX, &[]).starts.len(), 0);
    }
}
