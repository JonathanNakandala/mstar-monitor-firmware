//! The test assembler agrees with the decoder (so the synthetic programs mean what the tests say).
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic, clippy::indexing_slicing)]

mod common;

use common::*;
use emu_aeon_decode::decode;
use emu_core::Addr;

fn text(w: u32, at: u32) -> String {
    decode(Addr::new(at), &w.to_be_bytes()).unwrap().0.to_string().split_whitespace().collect::<Vec<_>>().join(" ")
}

#[test]
fn words_decode_as_intended() {
    assert_eq!(text(movhi(3, 0xa0f0), 0), "bg.movhi r3,0xa0f0");
    assert_eq!(text(ori(3, 3, 0x100), 0), "bg.ori r3,r3,0x100");
    assert_eq!(text(andi(4, 4, 0x80), 0), "bg.andi r4,r4,0x80");
    assert_eq!(text(lbz(4, 3, 0), 0), "bg.lbz r4,0x0(r3)");
    assert_eq!(text(lwz(4, 3, 8), 0), "bg.lwz r4,0x8(r3)");
    assert_eq!(text(sb(5, 0, 4), 0), "bg.sb 0x0(r5),r4");
    assert_eq!(text(sfeqi(4, 0), 0), "bg.sfeqi r4,0x0");
    assert_eq!(text(sfnei(4, 0x5a), 0), "bg.sfnei r4,0x5a");
    assert_eq!(text(bf(-8), 0x120), "bg.bf 118");
    assert_eq!(text(bnf(12), 0x120), "bg.bnf 12c");
    assert_eq!(text(j(0), 0x120), "bg.j 120");
    assert_eq!(text(j(-4), 0x120), "bg.j 11c");
    assert_eq!(text(jal(0x40), 0x120), "bg.jal 160");
}
