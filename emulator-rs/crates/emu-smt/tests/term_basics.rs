//! Term construction, printing and the evaluator on small known cases.

#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_aeon_exec::word::Word;
use emu_smt::env::emit;
use emu_smt::print::render;
use emu_smt::rows::ROWS;
use emu_smt::sexp::Script;
use emu_smt::{Quirks, Term};
use std::collections::HashMap;

fn run(t: Term, a: u64, b: u64) -> u64 {
    let text = format!(
        "(declare-const a (_ BitVec 32))\n(declare-const b (_ BitVec 32))\n{}",
        render(&[("out".to_string(), t.id())], "s")
    );
    let inputs = HashMap::from([("a".to_string(), a), ("b".to_string(), b)]);
    Script::parse(&text).unwrap().run(&inputs).unwrap()["out"].v
}

#[test]
fn equal_terms_are_the_same_handle() {
    let (a, b) = (Term::var("a", 32), Term::var("b", 32));
    assert_eq!(a.add(b), a.add(b));
    assert_ne!(a.add(b), b.add(a));
    assert_eq!(a.and(Term::lit(31)).and(Term::lit(31)), a.and(Term::lit(31)));
}

#[test]
fn shifts_follow_the_pcode_size_rules() {
    let (a, b) = (Term::var("a", 32), Term::var("b", 32));
    assert_eq!(run(a.shl(b), 0xf, 32), 0);
    assert_eq!(run(a.shr(b), 0x8000_0000, 40), 0);
    assert_eq!(run(a.sar(b), 0x8000_0000, 99), 0xffff_ffff);
    assert_eq!(run(a.ror(b), 0x1234_5678, 0), 0x1234_5678);
    assert_eq!(run(a.ror(b), 1, 1), 0x8000_0000);
}

#[test]
fn division_edge_and_scans() {
    let (a, b) = (Term::var("a", 32), Term::var("b", 32));
    assert_eq!(run(a.sdiv(b), 0x8000_0000, 0xffff_ffff), 0x8000_0000);
    assert_eq!(run(a.clz(), 0, 0), 0xffff_ffff);
    assert_eq!(run(a.clz(), 1, 0), 31);
    assert_eq!(run(a.ff1(), 0, 0), 0);
    assert_eq!(run(a.ff1(), 0x8000_0000, 0), 32);
    assert_eq!(run(a.mulhs(b), 0xffff_ffff, 2), 0xffff_ffff);
    assert_eq!(run(a.mulhu(b), 0xffff_ffff, 2), 1);
}

#[test]
fn shared_subterms_are_named_once_and_fragments_do_not_depend_on_build_order() {
    let (a, b) = (Term::var("a", 32), Term::var("b", 32));
    let s = a.add(b);
    let text = render(&[("o".to_string(), s.mul(s).id())], "rt");
    assert_eq!(text.matches("(define-fun rt1 ").count(), 1, "{text}");
    assert!(text.contains("(bvmul rt1 rt1)"), "{text}");
    let first: Vec<String> = ROWS.iter().map(|r| emit(r, &Quirks::default())).collect();
    let second: Vec<String> = ROWS.iter().rev().map(|r| emit(r, &Quirks::default())).collect();
    assert!(first.iter().rev().eq(second.iter()));
}
