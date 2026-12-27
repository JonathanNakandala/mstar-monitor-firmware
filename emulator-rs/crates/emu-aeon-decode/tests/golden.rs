//! Golden decodes, one or two per group: single instruction encodings and the text the vendor's disassembler prints.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::indexing_slicing)]

use emu_aeon_decode::{
    AluInsn, AluOp, BranchInsn, CacheInsn, CmpInsn, Cond, Enc, Insn, MemInsn, SprInsn, SysInsn, SysOp, decode,
};
use emu_core::{Addr, Reg, Spr, Width};

fn dec(pc: u32, hex: &str) -> (Insn, usize) {
    let bytes: Vec<u8> = (0..hex.len() / 2).map(|i| u8::from_str_radix(&hex[2 * i..2 * i + 2], 16).unwrap()).collect();
    decode(Addr::new(pc), &bytes).unwrap()
}

fn r(n: u8) -> Reg {
    Reg::new(n).unwrap()
}

fn text(pc: u32, hex: &str) -> String {
    dec(pc, hex).0.to_string().split_whitespace().collect::<Vec<_>>().join(" ")
}

#[test]
fn texts_match_the_vendor_disassembler() {
    let cases = [
        (0x1000, "ec67a6e7", "bg.sh -0x591a(r7),r3"),
        (0x1000, "f54eb0b4", "bg.lbs r10,-0x4f4c(r14)"),
        (0x1000, "09832b", "bn.lhz r12,0x2a(r3)"),
        (0x1000, "5b5c21", "bn.xori r26,r28,0x21"),
        (0x1000, "9550", "bt.movhi r10,0x10"),
        (0x1000, "22fc44", "bn.beqi r23,-0x1,1011"),
        (0x1000, "d15d359a", "bg.beqi r10,-0x3,16b3"),
        (0x1000, "c0127b40", "bg.sfeqi r0,-0x6c26"),
        (0x1000, "5c9fe9", "bn.sfnei r4,-0x1"),
        (0x1000, "0c07f9", "bn.sh -0x8(r7),r0"),
        (0x1000, "498b39", "bn.cmovir r12,0xb,r7"),
        (0x1000, "d46a0835", "bg.bgtu r3,r10,1106"),
        (0x1000, "c08027ee", "bg.sfgtui r4,0x13f"),
    ];
    for (pc, hex, want) in cases {
        assert_eq!(text(pc, hex), want, "{hex}");
    }
}

#[test]
fn alu_group() {
    // bn.ori r3,r0,0x1 is three bytes.
    let (insn, len) = dec(0x100, "506001");
    assert_eq!(len, 3);
    assert_eq!(
        insn,
        Insn::Alu(AluInsn::Rri { enc: Enc::Medium, op: emu_aeon_decode::AluImmOp::Ori, rd: r(3), ra: r(0), imm: 1 })
    );
    assert_eq!(insn.to_string(), "bn.ori     r3,r0,0x1");
    let (add, _) = dec(0x100, "40221c");
    assert_eq!(add, Insn::Alu(AluInsn::Rrr { enc: Enc::Medium, op: AluOp::Add, rd: r(1), ra: r(2), rb: r(3) }));
    assert_eq!(add.to_string(), "bn.add     r1,r2,r3");
}

#[test]
fn cmp_group() {
    let (insn, len) = dec(0, "5c9fe9");
    assert_eq!(len, 3);
    assert!(matches!(insn, Insn::Cmp(CmpInsn::Ri { cond: Cond::Ne, imm: -1, .. })), "{insn:?}");
}

#[test]
fn mem_group() {
    let (insn, len) = dec(0, "09832b");
    assert_eq!(len, 3);
    assert_eq!(
        insn,
        Insn::Mem(MemInsn::Load {
            enc: Enc::Medium,
            width: Width::Half,
            signed: false,
            rd: r(12),
            ra: r(3),
            off: 0x2a
        })
    );
}

#[test]
fn branch_group_targets_are_absolute() {
    let (insn, len) = dec(0x1000, "22fc44");
    assert_eq!(len, 3);
    assert_eq!(
        insn,
        Insn::Branch(BranchInsn::CondRi { enc: Enc::Medium, cond: Cond::Eq, ra: r(23), imm: -1, target: 0x1011 })
    );
}

#[test]
fn spr_group() {
    // bg.mtspr r0,r3,0x11.
    let (insn, len) = dec(0x103, "c060011d");
    assert_eq!(len, 4);
    assert_eq!(insn, Insn::Spr(SprInsn::Mtspr { ra: r(0), rb: r(3), spr: Spr(0x11) }));
}

#[test]
fn sys_group() {
    assert_eq!(dec(0x100, "8001"), (Insn::Sys(SysInsn::Nop { enc: Enc::Short, code: 0 }), 2));
    assert_eq!(dec(0x100, "8400").0.mnemonic(), "bt.rfe");
    assert!(matches!(dec(0x100, "8400").0, Insn::Sys(SysInsn::Op(SysOp::Rfe))));
}

#[test]
fn cache_group_and_ext() {
    // bg.syncwritebuffer: 111101 00000 00000 ... low nibble 5 (see the vendor table).
    let (insn, len) = dec(0, "f4000005");
    assert_eq!(len, 4);
    assert!(matches!(insn, Insn::Cache(CacheInsn::SyncWriteBuffer)), "{insn:?}");
    // A form without a typed variant stays generic and still prints exactly: bg.divl, bg.ldww.
    let (ext, len) = dec(0x1000, "a0411f00");
    assert_eq!(len, 4);
    assert!(matches!(&ext, Insn::Ext(e) if e.name() == "bg.divl" && e.operands().len() == 4), "{ext:?}");
    assert_eq!(ext.to_string(), "bg.divl    r2,r1,r3,0x38");
    assert_eq!(dec(0x1000, "a46d2f00").0.to_string(), "bg.ldww    r3,0x5e0(r13),q0x0,0x0");
}

#[test]
fn unknown_and_short() {
    let (insn, len) = dec(0, "01");
    assert_eq!((insn.to_string().as_str(), len), (".word 0x01", 1));
    assert!(decode(Addr::new(0), &[]).is_err());
    // An announced 4-byte instruction with 3 bytes available is a short buffer, not Unknown.
    assert!(decode(Addr::new(0), &[0xc0, 0x60, 0x01]).is_err());
}
