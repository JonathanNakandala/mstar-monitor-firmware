//! Parser, masking and n-gram index behaviour on small hand-written listings (the reference emulator comparison on
//! real listings is `mstarfw/tests/test_listing_core.py`).

#![allow(clippy::unwrap_used, clippy::indexing_slicing)]

use mstar_listing::{Interner, Unsupported, ngram_index, parse, parse_with};

fn ids(text: &str) -> Vec<u32> {
    parse(text.as_bytes()).unwrap().ids
}

#[test]
fn drops_nops_blank_lines_comments_and_bad_addresses() {
    let text = "100: bt.addi r1,-0x8\n\n; comment\n102: bn.nop\n104: nop.x\nzz: addi r1,r2\n106: bg.\n108: jr r9\n";
    let p = parse(text.as_bytes()).unwrap();
    assert_eq!(p.addr, vec![0x100, 0x108]);
    assert_eq!(p.mnemonics, vec!["addi", "jr"]);
    assert_eq!(p.mn_ids, vec![0, 1]);
}

#[test]
fn newline_styles_and_missing_final_newline() {
    let p = parse(b"1: addi r1,r2\r\n2: addi r1,r2\r3: addi r1,r2\n4: addi r1,r2").unwrap();
    assert_eq!(p.addr, vec![1, 2, 3, 4]);
    assert_eq!(p.n_forms, 1);
}

#[test]
fn ops_span_is_the_stripped_operand_text() {
    let text = "10: bt.lwz   r3,0x10(r4)  \n12: jr\n";
    let p = parse(text.as_bytes()).unwrap();
    let span = |i: usize| &text.as_bytes()[p.ops_span[i].0 as usize..p.ops_span[i].1 as usize];
    assert_eq!(span(0), b"r3,0x10(r4)");
    assert_eq!(span(1), b"");
}

#[test]
fn relocation_masking_classes() {
    let a =
        ids("0: jal 204000\n1: jal 300000\n2: movhi r3,0x1234\n3: movhi r3,0x2345\n4: movi r3,0x7\n5: movi r3,0x8\n\
         6: lwz r3,0x10(r4)\n7: lwz r3,0x11(r4)\n8: lwz r3,0x1000(r4)\n9: lwz r3,0x2000(r4)\n10: lwz r3,0x10(r5)\n");
    assert_eq!(a[0], a[1], "call targets masked");
    assert_eq!(a[2], a[3], "large immediates masked");
    assert_ne!(a[4], a[5], "small immediates kept");
    assert_ne!(a[6], a[7], "small offsets kept");
    assert_eq!(a[8], a[9], "large offsets masked");
    assert_ne!(a[6], a[10], "registers kept");
}

#[test]
fn only_branch_mnemonics_mask_a_hex_target() {
    let a = ids(
        "0: jal 204000\n1: bltu r3,r4,300000\n2: bltu r3,r4,300004\n3: add r3,204000\n4: add r3,300000\n5: jr 12\n",
    );
    assert_ne!(a[0], a[3]);
    assert_eq!(a[1], a[2]);
    assert_ne!(a[3], a[4], "not a branch: the text stays");
}

#[test]
fn python_hash_of_minus_one_and_minus_two_collide_so_the_classes_are_one() {
    let a = ids("0: movi r3,-0x1\n1: movi r3,-0x2\n2: movi r3,-0x3\n3: lwz r3,-0x1(r4)\n4: lwz r3,-0x2(r4)\n");
    assert_eq!(a[0], a[1]);
    assert_ne!(a[1], a[2]);
    assert_eq!(a[3], a[4]);
}

#[test]
fn a_literal_t_operand_equals_a_masked_target() {
    let a = ids("0: jal 204000\n1: jal T\n2: movi r3,I\n3: movi r3,0x1000\n");
    assert_eq!(a[0], a[1]);
    assert_eq!(a[2], a[3]);
}

#[test]
fn unsupported_inputs() {
    assert_eq!(parse("1: addi r1,é\n".as_bytes()), Err(Unsupported::NonAscii));
    assert_eq!(parse(b"-5: addi r1,r2\n"), Err(Unsupported::AddressRange));
    assert_eq!(parse(b"1ffffffff: addi r1,r2\n"), Err(Unsupported::AddressRange));
    assert_eq!(parse(b"-5: nop\n").unwrap().addr, Vec::<u32>::new(), "a skipped line is never an error");
}

#[test]
fn address_syntax_follows_int_base_16() {
    let p = parse(b" 0x10 : a\n0X_1_0: b\n1__0: c\n_10: d\n10_: e\n+20: f\n0x: g\n-0: h\n").unwrap();
    // " 0x10 : a" is the address " 0x10 " (whitespace is stripped), "0X_1_0" has valid underscores.
    assert_eq!(p.addr, vec![0x10, 0x10, 0x20, 0]);
}

#[test]
fn ngram_cap_keeps_windows_seen_at_most_cap_times() {
    let ids = [1, 2, 3, 4, 1, 2, 3, 4, 1, 2, 3, 4, 9];
    let idx = ngram_index(&ids, 4, 6);
    assert_eq!(idx.offsets.len(), idx.grams.len() / 4 + 1);
    let bucket = |g: &[u32]| {
        let b = idx.grams.chunks(4).position(|c| c == g).unwrap();
        idx.positions[idx.offsets[b] as usize..idx.offsets[b + 1] as usize].to_vec()
    };
    assert_eq!(bucket(&[1, 2, 3, 4]), vec![0, 4, 8]);
    assert_eq!(bucket(&[2, 3, 4, 1]), vec![1, 5]);
    assert_eq!(ngram_index(&ids, 4, 2).grams.chunks(4).filter(|c| *c == [1, 2, 3, 4]).count(), 0, "3 > cap 2: dropped");
    assert_eq!(ngram_index(&ids, 4, 0).grams.len(), 0);
    assert_eq!(ngram_index(&[1, 2, 3], 4, 6).offsets, vec![0]);
}

#[test]
fn ngram_buckets_are_in_first_appearance_order() {
    let idx = ngram_index(&[5, 6, 7, 8, 9, 5, 6, 7, 8], 4, 6);
    assert_eq!(&idx.grams[..4], &[5, 6, 7, 8]);
    assert_eq!(idx.positions, vec![0, 5, 1, 2, 3, 4]);
}

#[test]
fn one_interner_gives_equal_ids_across_listings() {
    let mut table = Interner::default();
    let a = parse_with(b"10: jal 100\n12: addi r1,0x4\n", &mut table).unwrap();
    let b = parse_with(b"20: addi r1,0x4\n22: jal 999\n24: jr r9\n", &mut table).unwrap();
    assert_eq!(a.ids, vec![0, 1]);
    assert_eq!(b.ids, vec![1, 0, 2]);
    assert_eq!(b.n_forms, 3);
    assert_eq!(b.mnemonics, vec!["jal", "addi", "jr"]);
}
