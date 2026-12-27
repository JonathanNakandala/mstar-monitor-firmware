//===----------------------------------------------------------------------===//
//
// Part of the LLVM Project, under the Apache License v2.0 with LLVM Exceptions.
// See https://llvm.org/LICENSE.txt for license information.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// AEON R2 code generator: selection patterns for the proven T0 subset only, plus the few pseudo instructions the
// selector needs. Included at the end of the register and instruction definitions of Aeon.td; it refers to the generated
// instruction definitions (AeonGenInsts.td, single source of truth for encodings) and adds nothing to the MC layer.
//
// Tier rule: a real instruction may be named here only when its mnemonic is T0 for the reference board
// (emulator-rs/data/isa/aeon_r2_confidence.json). The AsmPrinter checks the tier of every emitted form again
// (AeonAsmPrinter.cpp, aeonPolicyCheck), so a mistake here cannot reach an object file.
//
// Compare and branch: the compare flag F is written by the sf* forms and read by bn.bf/bn.bnf/cmov. A compare is never
// live across instructions here: every comparison is one pseudo (BRCC_*, SELECT_*, SETCC_*) that the AsmPrinter expands
// into the sf form plus the bf/bnf or cmov that consumes it, so F needs no allocation and cannot be clobbered between.

// ---------------------------------------------------------------------------------------------------------------------
// Selection DAG nodes
def SDT_AeonCallSeqStart : SDCallSeqStart<[SDTCisVT<0, i32>, SDTCisVT<1, i32>]>;
def SDT_AeonCallSeqEnd : SDCallSeqEnd<[SDTCisVT<0, i32>, SDTCisVT<1, i32>]>;
def AeonCallSeqStart : SDNode<"ISD::CALLSEQ_START", SDT_AeonCallSeqStart, [SDNPHasChain, SDNPOutGlue]>;
def AeonCallSeqEnd : SDNode<"ISD::CALLSEQ_END", SDT_AeonCallSeqEnd, [SDNPHasChain, SDNPOptInGlue, SDNPOutGlue]>;

def SDT_AeonCall : SDTypeProfile<0, -1, [SDTCisVT<0, i32>]>;
def AeonCall : SDNode<"AeonISD::CALL", SDT_AeonCall, [SDNPHasChain, SDNPOptInGlue, SDNPOutGlue, SDNPVariadic]>;
def AeonRetGlue : SDNode<"AeonISD::RET_GLUE", SDTNone, [SDNPHasChain, SDNPOptInGlue, SDNPVariadic]>;
def AeonHi : SDNode<"AeonISD::HI", SDTIntUnaryOp>;   // bg.movhi rd,_hi(sym)
def AeonLo : SDNode<"AeonISD::LO", SDTIntUnaryOp>;   // lo(sym) as the signed low half (addi or load displacement)
def SDT_AeonBrCC : SDTypeProfile<0, 4, [SDTCisVT<0, i32>, SDTCisVT<1, i32>, SDTCisVT<2, i32>, SDTCisVT<3, OtherVT>]>;
def AeonBrCC : SDNode<"AeonISD::BR_CC", SDT_AeonBrCC, [SDNPHasChain]>;   // cc, lhs, rhs (register or immediate), dest
def SDT_AeonSelCC : SDTypeProfile<1, 5, [SDTCisVT<0, i32>, SDTCisVT<1, i32>, SDTCisVT<2, i32>, SDTCisVT<3, i32>,
                                         SDTCisSameAs<0, 4>, SDTCisSameAs<0, 5>]>;
def AeonSelCC : SDNode<"AeonISD::SELECT_CC", SDT_AeonSelCC>;             // cc, lhs, rhs, tval, fval

// ---------------------------------------------------------------------------------------------------------------------
// Immediate leaves (ranges of the T0 forms)
def i32s5 : ImmLeaf<i32, [{ return isInt<5>(Imm); }]>;
def i32s8 : ImmLeaf<i32, [{ return isInt<8>(Imm); }]>;
def i32s16 : ImmLeaf<i32, [{ return isInt<16>(Imm); }]>;
def i32u5 : ImmLeaf<i32, [{ return isUInt<5>(Imm); }]>;
def i32u8 : ImmLeaf<i32, [{ return isUInt<8>(Imm); }]>;
def i32u16 : ImmLeaf<i32, [{ return isUInt<16>(Imm); }]>;
def i32lo0 : ImmLeaf<i32, [{ return (Imm & 0xffff) == 0; }]>;
// Conditions with an immediate sf form (the lowering turns lt/ge/ult/uge against a constant into these).
def immcc : TImmLeaf<i32, [{ return Imm == ISD::SETEQ || Imm == ISD::SETNE || Imm == ISD::SETLE || Imm == ISD::SETGT ||
                                    Imm == ISD::SETULE || Imm == ISD::SETUGT; }]>;
def i32m1 : ImmLeaf<i32, [{ return Imm == -1; }]>;
def i32ffff : ImmLeaf<i32, [{ return Imm == 0xffff; }]>;
def HiHalf : SDNodeXForm<imm, [{ return CurDAG->getTargetConstant((N->getZExtValue() >> 16) & 0xffff, SDLoc(N), MVT::i32); }]>;
def LoHalf : SDNodeXForm<imm, [{ return CurDAG->getTargetConstant(N->getZExtValue() & 0xffff, SDLoc(N), MVT::i32); }]>;

// ---------------------------------------------------------------------------------------------------------------------
// Pseudo instructions
class AeonPseudo<dag outs, dag ins, list<dag> pattern = []> : Instruction {
  let Namespace = "Aeon";
  let OutOperandList = outs;
  let InOperandList = ins;
  let AsmString = "";
  let Pattern = pattern;
  let isPseudo = 1;
  let isCodeGenOnly = 1;
}

def brtarget : Operand<OtherVT>;
def calltarget : Operand<i32>;

let Defs = [R1], Uses = [R1] in {
def ADJCALLSTACKDOWN : AeonPseudo<(outs), (ins i32imm:$amt1, i32imm:$amt2), [(AeonCallSeqStart timm:$amt1, timm:$amt2)]>;
def ADJCALLSTACKUP : AeonPseudo<(outs), (ins i32imm:$amt1, i32imm:$amt2), [(AeonCallSeqEnd timm:$amt1, timm:$amt2)]>;
}

let isBranch = 1, isTerminator = 1, isBarrier = 1 in
def JMP : AeonPseudo<(outs), (ins brtarget:$dst), [(br bb:$dst)]>;                  // bn.j

let isReturn = 1, isTerminator = 1, isBarrier = 1, Uses = [R9] in
def RET : AeonPseudo<(outs), (ins), [(AeonRetGlue)]>;                                // bt.jr r9

let isCall = 1, Defs = [R9], Uses = [R1] in {
def CALL : AeonPseudo<(outs), (ins calltarget:$dst, variable_ops), []>;              // bg.jal sym
def CALLR : AeonPseudo<(outs), (ins GPR:$dst, variable_ops), []>;                    // bt.jalr reg
}

// A 32-bit constant in a register.
let isReMaterializable = 1, isAsCheapAsAMove = 1, isMoveImm = 1 in
def LI : AeonPseudo<(outs GPR:$d), (ins i32imm:$v), []>;

// Compare and branch: operands are the condition code (ISD::CondCode as an immediate, normalised by the lowering), the
// two compared values and the target. The immediate form is only built for the conditions that have an immediate sf form.
let isBranch = 1, isTerminator = 1 in {
def BRCC_RR : AeonPseudo<(outs), (ins i32imm:$cc, GPR:$a, GPR:$b, brtarget:$dst), []>;
def BRCC_RI : AeonPseudo<(outs), (ins i32imm:$cc, GPR:$a, i32imm:$b, brtarget:$dst), []>;
}
// Select and set on a comparison: sf form plus bn.cmov / bn.cmovii.
def SELECT_RR : AeonPseudo<(outs GPR:$d), (ins i32imm:$cc, GPR:$a, GPR:$b, GPR:$t, GPR:$f), []>;
def SELECT_RI : AeonPseudo<(outs GPR:$d), (ins i32imm:$cc, GPR:$a, i32imm:$b, GPR:$t, GPR:$f), []>;
def SETCC_RR : AeonPseudo<(outs GPR:$d), (ins i32imm:$cc, GPR:$a, GPR:$b), []>;
def SETCC_RI : AeonPseudo<(outs GPR:$d), (ins i32imm:$cc, GPR:$a, i32imm:$b), []>;

// ---------------------------------------------------------------------------------------------------------------------
// Calls, returns, jumps
def : Pat<(AeonCall tglobaladdr:$dst), (CALL tglobaladdr:$dst)>;
def : Pat<(AeonCall texternalsym:$dst), (CALL texternalsym:$dst)>;
def : Pat<(AeonCall GPR:$dst), (CALLR GPR:$dst)>;

def : Pat<(AeonBrCC immcc:$cc, i32:$a, i32s16:$b, bb:$dst), (BRCC_RI immcc:$cc, GPR:$a, i32s16:$b, bb:$dst)>;
def : Pat<(AeonBrCC timm:$cc, i32:$a, i32:$b, bb:$dst), (BRCC_RR timm:$cc, GPR:$a, GPR:$b, bb:$dst)>;
def : Pat<(AeonSelCC immcc:$cc, i32:$a, i32s16:$b, i32:$t, i32:$f), (SELECT_RI immcc:$cc, GPR:$a, i32s16:$b, GPR:$t, GPR:$f)>;
def : Pat<(AeonSelCC timm:$cc, i32:$a, i32:$b, i32:$t, i32:$f), (SELECT_RR timm:$cc, GPR:$a, GPR:$b, GPR:$t, GPR:$f)>;
def : Pat<(AeonSelCC immcc:$cc, i32:$a, i32s16:$b, (i32 1), (i32 0)), (SETCC_RI immcc:$cc, GPR:$a, i32s16:$b)>;
def : Pat<(AeonSelCC timm:$cc, i32:$a, i32:$b, (i32 1), (i32 0)), (SETCC_RR timm:$cc, GPR:$a, GPR:$b)>;

// ---------------------------------------------------------------------------------------------------------------------
// Constants: one pseudo, so that the register allocator can recompute a constant instead of keeping it in a
// saved register across calls; the printer picks the shortest form.
def : Pat<(i32 imm:$c), (LI imm:$c)>;

// Addresses: movhi of the carry-adjusted high half, then the signed low half in an addi or a load/store displacement.
def : Pat<(AeonHi tglobaladdr:$g), (BG_MOVHI tglobaladdr:$g)>;
def : Pat<(AeonHi texternalsym:$g), (BG_MOVHI texternalsym:$g)>;
def : Pat<(add GPR:$hi, (AeonLo tglobaladdr:$g)), (BG_ADDI GPR:$hi, tglobaladdr:$g)>;
def : Pat<(add GPR:$hi, (AeonLo texternalsym:$g)), (BG_ADDI GPR:$hi, texternalsym:$g)>;

// ---------------------------------------------------------------------------------------------------------------------
// Arithmetic and logic
def : Pat<(add i32:$a, i32:$b), (BN_ADD GPR:$a, GPR:$b)>;
let AddedComplexity = 10 in
def : Pat<(add i32:$a, i32s8:$c), (BN_ADDI GPR:$a, i32s8:$c)>;
let AddedComplexity = 5 in
def : Pat<(add i32:$a, i32s16:$c), (BG_ADDI GPR:$a, i32s16:$c)>;
def : Pat<(sub i32:$a, i32:$b), (BN_SUB GPR:$a, GPR:$b)>;
def : Pat<(and i32:$a, i32:$b), (BN_AND GPR:$a, GPR:$b)>;
def : Pat<(or i32:$a, i32:$b), (BN_OR GPR:$a, GPR:$b)>;
def : Pat<(xor i32:$a, i32:$b), (BN_XOR GPR:$a, GPR:$b)>;
def : Pat<(mul i32:$a, i32:$b), (BN_MUL GPR:$a, GPR:$b)>;
def : Pat<(sdiv i32:$a, i32:$b), (BN_DIV GPR:$a, GPR:$b)>;
def : Pat<(udiv i32:$a, i32:$b), (BN_DIVU GPR:$a, GPR:$b)>;
def : Pat<(shl i32:$a, i32:$b), (BN_SLL GPR:$a, GPR:$b)>;
def : Pat<(srl i32:$a, i32:$b), (BN_SRL GPR:$a, GPR:$b)>;
def : Pat<(sra i32:$a, i32:$b), (BN_SRA GPR:$a, GPR:$b)>;
let AddedComplexity = 10 in {
def : Pat<(shl i32:$a, i32u5:$s), (BN_SLLI GPR:$a, i32u5:$s)>;
def : Pat<(srl i32:$a, i32u5:$s), (BN_SRLI GPR:$a, i32u5:$s)>;
def : Pat<(sra i32:$a, i32u5:$s), (BN_SRAI GPR:$a, i32u5:$s)>;
def : Pat<(and i32:$a, i32u8:$c), (BN_ANDI GPR:$a, i32u8:$c)>;
def : Pat<(or i32:$a, i32u8:$c), (BN_ORI GPR:$a, i32u8:$c)>;
def : Pat<(and i32:$a, i32ffff), (BN_EXTHZ GPR:$a)>;
}
let AddedComplexity = 5 in
def : Pat<(or i32:$a, i32u16:$c), (BG_ORI GPR:$a, i32u16:$c)>;
// not and nand: bn.nand rd,a,b is ~(a & b)
def : Pat<(xor i32:$a, i32m1), (BN_NAND GPR:$a, GPR:$a)>;
def : Pat<(not (and i32:$a, i32:$b)), (BN_NAND GPR:$a, GPR:$b)>;
def : Pat<(sext_inreg i32:$a, i8), (BN_EXTBS GPR:$a)>;
def : Pat<(sext_inreg i32:$a, i16), (BN_EXTHS GPR:$a)>;
def : Pat<(ineg i32:$a), (BN_SUB R0, GPR:$a)>;

// ---------------------------------------------------------------------------------------------------------------------
// Loads and stores are selected in AeonISelDAGToDAG.cpp (the generated defs keep the displacement and the base as two
// separate operands, which a tablegen complex pattern cannot fill). The bn forms reach a small signed displacement from a
// register (6 bits scaled by 4, 7 scaled by 2, 8 bytes), the bg forms 14, 15 and 16 bits, and only the bg forms take a
// symbol (lo(sym) with the linker's carry) or a far constant. The sign extending half word load from a bg address is
// bg.lhz then bn.exths (bg.lhs is not T0). The address of a stack object (ISD::FrameIndex) is bn.addi rd,sp,offset,
// widened to bg.addi by frame index elimination when it must be.
