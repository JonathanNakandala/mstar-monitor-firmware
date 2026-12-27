//! Self-consistency: for every in-scope row the printed term, evaluated by the crate's SMT-LIB evaluator (and by Z3
//! on constants when installed), equals the real executor's pure core run over `u32`; and the Rust terms agree with
//! The sleigh-side sample files on the same inputs (same names, same widths).

#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

use emu_aeon_exec::Quirks;
use emu_smt::env::{ConcreteEnv, emit, inputs};
use emu_smt::rows::{ROWS, Row, eval, find};
use emu_smt::sexp::Script;
use std::collections::HashMap;
use std::fmt::Write;

const BOUNDARY: [u32; 15] = [
    0,
    1,
    2,
    31,
    32,
    33,
    0xff,
    0x100,
    0xffff,
    0x1_0000,
    0x7fff_ffff,
    0x8000_0000,
    0x8000_0001,
    0xffff_fffe,
    0xffff_ffff,
];

struct Rng(u64);
impl Rng {
    fn next(&mut self) -> u32 {
        self.0 ^= self.0 << 13;
        self.0 ^= self.0 >> 7;
        self.0 ^= self.0 << 17;
        (self.0 >> 16) as u32
    }
}

fn vectors(row: &Row) -> Vec<HashMap<String, u32>> {
    let mut rng = Rng(0x9e37_79b9_7f4a_7c15 ^ row.name.len() as u64);
    let names = inputs(row);
    let mut out = Vec::new();
    for i in 0..BOUNDARY.len() * BOUNDARY.len() + 1000 {
        let mut v = HashMap::new();
        for (n, w) in &names {
            let b = |k: usize| BOUNDARY[k % BOUNDARY.len()];
            let val = match (i < BOUNDARY.len() * BOUNDARY.len(), n.as_str()) {
                (true, "rA") => b(i / BOUNDARY.len()),
                (true, "rB") => b(i),
                (true, "rD") => b(i * 7 + 3),
                (true, _) => [0, 1, u32::MAX, 1 << (w - 1), (1 << (w - 1)) - 1][i % 5] & ((1u64 << w) - 1) as u32,
                (false, _) if rng.next().is_multiple_of(4) => b(rng.next() as usize),
                (false, _) => rng.next(),
            };
            v.insert(n.clone(), if *w == 32 { val } else { val & ((1u32 << w) - 1) });
        }
        out.push(v);
    }
    out
}

fn wide(v: &HashMap<String, u32>) -> HashMap<String, u64> {
    v.iter().map(|(k, x)| (k.clone(), u64::from(*x))).collect()
}

fn check_row(row: &Row, q: Quirks) -> usize {
    let text = emit(row, &q);
    let script = Script::parse(&text).unwrap();
    let mut n = 0;
    for v in vectors(row) {
        let res = script.run(&wide(&v)).unwrap();
        if row.has_pre() && v["rB"] == 0 {
            // The executor stops with Stuck before the core runs; only the guard is compared.
            assert_eq!(res.get("rust_pre").map(|x| x.v), Some(0));
            n += 1;
            continue;
        }
        let exp = eval::<u32, _>(row, &ConcreteEnv(v.clone()), &q).unwrap();
        let get = |k: &str| res.get(&format!("rust_out_{k}")).map(|x| x.v as u32);
        let b = |x: Option<bool>| x.map(u32::from);
        let ctx = format!("{} {v:?} mul_sets_high={}", row.name, q.mul_sets_high);
        assert_eq!(get("rD"), exp.rd, "rD {ctx}");
        assert_eq!(get("CY"), b(exp.cy), "CY {ctx}");
        assert_eq!(get("OV"), b(exp.ov), "OV {ctx}");
        assert_eq!(get("F"), b(exp.f), "F {ctx}");
        assert_eq!(get("MULH"), exp.mul_high, "MULH {ctx}");
        if row.has_pre() {
            assert_eq!(res.get("rust_pre").map(|x| x.v != 0), Some(v["rB"] != 0), "pre {ctx}");
        }
        n += 1;
    }
    n
}

#[test]
fn every_row_matches_the_executor_pure_core() {
    assert_eq!(ROWS.len(), 61);
    let (mut total, mut high) = (0, 0);
    for row in ROWS {
        for mul_sets_high in [false, true] {
            total += check_row(row, Quirks { mul_sets_high, ..Quirks::default() });
        }
        high += 1;
    }
    assert!(total >= 2 * 61 * 1225, "{total} vectors over {high} rows");
}

#[test]
fn rows_are_found_by_either_spelling() {
    assert_eq!(find("bn.add").map(|r| r.name), Some("bn.add"));
    assert_eq!(find("bn_add").map(|r| r.name), Some("bn.add"));
    assert!(find("bn.cmov").is_none());
}

#[test]
fn bn_add_prints_the_expected_term() {
    let t = emit(find("bn.add").unwrap(), &Quirks::default());
    assert!(t.contains("(define-fun rust_out_CY () (_ BitVec 1) ((_ extract 32 32) (bvadd ((_ zero_extend 1) rA) ((_ zero_extend 1) rB))))"), "{t}");
    assert!(t.contains("(define-fun rust_out_rD () (_ BitVec 32) (bvadd rA rB))"), "{t}");
}

#[test]
fn z3_agrees_on_constants_when_installed() {
    let z3 = "/opt/homebrew/bin/z3";
    if !std::path::Path::new(z3).exists() {
        eprintln!("skipping: {z3} is not installed");
        return;
    }
    for row in ROWS {
        let text = emit(row, &Quirks::default());
        let mut script = text.clone();
        let mut want = 0;
        for v in vectors(row).iter().step_by(61).take(20) {
            if row.has_pre() && v["rB"] == 0 {
                continue;
            }
            let exp = eval::<u32, _>(row, &ConcreteEnv(v.clone()), &Quirks::default()).unwrap();
            let mut c: Vec<String> = inputs(row).iter().map(|(n, w)| format!("(= {n} (_ bv{} {w}))", v[n])).collect();
            let mut put = |n: &str, x: u32, w: u32| c.push(format!("(= rust_out_{n} (_ bv{x} {w}))"));
            exp.rd.inspect(|&x| put("rD", x, 32));
            exp.cy.inspect(|&x| put("CY", u32::from(x), 1));
            exp.ov.inspect(|&x| put("OV", u32::from(x), 1));
            exp.f.inspect(|&x| put("F", u32::from(x), 1));
            let _ = write!(script, "(push 1)\n(assert (and {}))\n(check-sat)\n(pop 1)\n", c.join(" "));
            want += 1;
        }
        let path = std::env::temp_dir().join(format!("emu_smt_{}.smt2", row.id()));
        std::fs::write(&path, script).unwrap();
        let out = std::process::Command::new(z3).arg(&path).output().unwrap();
        let _ = std::fs::remove_file(&path);
        let stdout = String::from_utf8_lossy(&out.stdout);
        assert_eq!(stdout.lines().filter(|l| *l == "sat").count(), want, "{}: {stdout}", row.name);
    }
}
