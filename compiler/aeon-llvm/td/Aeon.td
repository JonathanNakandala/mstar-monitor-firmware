//===----------------------------------------------------------------------===//
//
// Part of the LLVM Project, under the Apache License v2.0 with LLVM Exceptions.
// See https://llvm.org/LICENSE.txt for license information.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// AEON R2 target description. Hand written part: registers, instruction size classes.
// Operand definitions and all 508 instruction definitions come from the generated include files (gen_td.py).
include "llvm/Target/Target.td"

// Registers r0..r31 and v0..v31, names as the original assembler spells them.
class AeonReg<bits<5> num, string n> : Register<n> {
  let HWEncoding{4-0} = num;
  let Namespace = "Aeon";
}
foreach i = 0-31 in
  def R#i : AeonReg<i, "r"#i>, DwarfRegNum<[i]>;
foreach i = 0-31 in
  def V#i : AeonReg<i, "v"#i>;

// Class order is the allocation order for the code generator: argument registers, then the scratch registers
// r23-r31 (call clobbered, cheapest to use), then the callee-saved r10-r22, then the registers the allocator never
// hands out (r0 zero, r1 sp, r2 scratch/reserved, r9 link; AeonRegisterInfo::getReservedRegs). The MC layer addresses
// registers as Aeon::R0 + n and by HWEncoding, never by position in this class.
def GPR : RegisterClass<"Aeon", [i32], 32,
                        (add (sequence "R%u", 3, 8), (sequence "R%u", 23, 31), (sequence "R%u", 10, 22), R0, R1, R2, R9)>;
def VPR : RegisterClass<"Aeon", [i32], 32, (sequence "V%u", 0, 31)>;
// LLVM 23: every target remaps the generic pseudo-instruction pointer operands.
defm : RemapAllTargetPseudoPointerOperands<GPR>;

// One class per instruction size: the Inst field width selects the generated decoder table (16, 24, 32 bits),
// Size feeds MCInstrDesc::getSize() which the emitter uses to write N bytes.
class AeonI<int size, dag outs, dag ins, string asm> : Instruction {
  let Namespace = "Aeon";
  let Size = size;
  let OutOperandList = outs;
  let InOperandList = ins;
  let AsmString = asm;
  let DecoderNamespace = "Aeon";
}
class AeonI16<dag outs, dag ins, string asm> : AeonI<2, outs, ins, asm> { field bits<16> Inst; }
class AeonI24<dag outs, dag ins, string asm> : AeonI<3, outs, ins, asm> { field bits<24> Inst; }
class AeonI32<dag outs, dag ins, string asm> : AeonI<4, outs, ins, asm> { field bits<32> Inst; }

include "AeonGenOperands.td"
include "AeonGenInsts.td"

// `l.beqi r4,40,L` and friends become `bn.sfeqi r4,40` + `bn.bf L` (7 bytes with bg.bf) when the immediate or the
// distance leaves the compare-and-branch forms (original assembler macro). One MCInst, encoded by hand in
// AeonCodeEmitter: operands (sf opcode, wide bf flag, target expression, operands of the sf form...).
def AEON_LMACRO : Instruction {
  let Namespace = "Aeon";
  let Size = 7;
  let OutOperandList = (outs);
  let InOperandList = (ins);
  let AsmString = "";
  let isPseudo = 1;
  let isCodeGenOnly = 1;
}

include "AeonCodeGen.td"

def AeonInstrInfo : InstrInfo;
def AeonAsmParserInfo : AsmParser { let ShouldEmitMatchRegisterName = 1; }
def AeonAsmWriter : AsmWriter { let PassSubtarget = 1; }
def : ProcessorModel<"generic", NoSchedModel, []>;

def Aeon : Target {
  let InstructionSet = AeonInstrInfo;
  let AssemblyParsers = [AeonAsmParserInfo];
  let AssemblyWriters = [AeonAsmWriter];
}
