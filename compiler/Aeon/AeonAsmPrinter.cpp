//===----------------------------------------------------------------------===//
//
// Part of the LLVM Project, under the Apache License v2.0 with LLVM Exceptions.
// See https://llvm.org/LICENSE.txt for license information.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// AEON R2 assembly printer: lowers machine instructions to MCInst, expands the compare pseudos into their sf form plus
// the bf/bnf or cmov that consumes the flag, and refuses to emit anything outside the T0 subset (the tier check is the
// safety net behind the selector: it reads the same policy table as the assembler, for the board given with -aeon-board).
#include "Aeon.h"
#include "AeonAbi.h"
#include "AeonInstrInfo.h"
#include "AeonMCInstLower.h"
#include "AeonTargetMachine.h"
#include "AeonMC.h"
#include "MCTargetDesc/AeonOptions.h"
#include "TargetInfo/AeonTargetInfo.h"
#include "llvm/ADT/SmallSet.h"
#include "llvm/CodeGen/AsmPrinter.h"
#include "llvm/CodeGen/MachineFunction.h"
#include "llvm/CodeGen/MachineInstr.h"
#include "llvm/MC/MCContext.h"
#include "llvm/MC/MCInst.h"
#include "llvm/MC/MCStreamer.h"
#include "llvm/MC/TargetRegistry.h"
#include "llvm/Support/CommandLine.h"
#include "llvm/Support/Compiler.h"
#include "llvm/Support/ErrorHandling.h"

using namespace llvm;

#define DEBUG_TYPE "aeon-asm-printer"

namespace {
class AeonAsmPrinter : public AsmPrinter {
public:
  AeonAsmPrinter(TargetMachine &TM, std::unique_ptr<MCStreamer> Streamer) : AsmPrinter(TM, std::move(Streamer), ID) {}

  StringRef getPassName() const override { return "AEON Assembly Printer"; }
  bool runOnMachineFunction(MachineFunction &MF) override;
  void emitInstruction(const MachineInstr *MI) override;
  static char ID;

private:
  void emitChecked(const MCInst &I);
  void emitRR(unsigned Opc, MCOperand A, MCOperand B);
  void emitCompare(const MachineInstr *MI);
  void shorten(MCInst &I);
  uint64_t FunctionBytes = 0;
  SmallSet<unsigned, 8> Refused; // opcodes already reported
};
} // namespace

char AeonAsmPrinter::ID = 0;
static cl::opt<bool> ShortForms("aeon-short-forms", cl::init(true), cl::desc("AEON: emit the 16-bit add, add-immediate and jump forms"));
INITIALIZE_PASS(AeonAsmPrinter, "aeon-asm-printer", "AEON Assembly Printer", false, false)

extern "C" LLVM_ABI LLVM_EXTERNAL_VISIBILITY void LLVMInitializeAeonAsmPrinter() {
  RegisterAsmPrinter<AeonAsmPrinter> X(getTheAeonTarget());
}

bool AeonAsmPrinter::runOnMachineFunction(MachineFunction &MF) {
  // Function size cap: bn.bf reaches a signed 15 bit count of halfwords, and far branches are not relaxed yet.
  const AeonInstrInfo &TII = *static_cast<const AeonInstrInfo *>(MF.getSubtarget().getInstrInfo());
  uint64_t Size = 0;
  for (const MachineBasicBlock &MBB : MF)
    for (const MachineInstr &MI : MBB)
      Size += TII.getInstSizeInBytes(MI);
  const AeonAbi &Abi = aeonAbi();
  if (Size > Abi.MaxFunctionBytes)
    aeonFatal(Twine("AEON: function '") + MF.getName() + "' is " + Twine(Size) + " bytes, above the " +
                       Twine(Abi.MaxFunctionBytes) +
                       "-byte cap of the target data (bn.bf reach; far branches are not relaxed yet); split the function");
  FunctionBytes = Size;
  SetupMachineFunction(MF);
  emitFunctionBody();
  return false;
}

// Every MCInst goes through here: a mnemonic the policy does not admit for the board is an ordinary error (once per
// mnemonic) with the policy's own message, which names the option that would admit it. No object is written.
void AeonAsmPrinter::emitChecked(const MCInst &I) {
  std::string Why = aeonPolicyCheck(I.getOpcode(), aeonPolicy());
  if (!Why.empty() && Refused.insert(I.getOpcode()).second)
    MF->getFunction().getContext().emitError(Twine("board '") + aeonPolicy().Board +
                                             "': the code needs an instruction that is not confirmed for it: " + Why);
  EmitToStreamer(*OutStreamer, I);
}

void AeonAsmPrinter::emitRR(unsigned Opc, MCOperand A, MCOperand B) {
  MCInst I;
  I.setOpcode(Opc);
  I.addOperand(A);
  I.addOperand(B);
  emitChecked(I);
}

// the 16-bit two-operand forms where the destination is also a source: bt.add rD,rA (rD += rA) and
// bt.addi rD,imm5. Sizes computed before this are upper bounds.
void AeonAsmPrinter::shorten(MCInst &I) {
  unsigned Opc = I.getOpcode();
  if (Opc == Aeon::BN_ADD) {
    unsigned D = I.getOperand(0).getReg(), A = I.getOperand(1).getReg(), B = I.getOperand(2).getReg();
    if (D != A && D != B)
      return;
    MCInst S;
    S.setOpcode(Aeon::BT_ADD);
    S.addOperand(I.getOperand(0));
    S.addOperand(MCOperand::createReg(D == A ? B : A));
    I = S;
  } else if (Opc == Aeon::BN_ADDI || Opc == Aeon::BG_ADDI) {
    const MCOperand &Imm = I.getOperand(2);
    // The stack pointer keeps bn.addi/bg.addi.
    if (I.getOperand(0).getReg() != I.getOperand(1).getReg() || I.getOperand(0).getReg() == aeonGpr(aeonAbi().Sp) ||
        !Imm.isImm() || !Imm.getImm() || !isInt<5>(Imm.getImm()))
      return;
    MCInst S;
    S.setOpcode(Aeon::BT_ADDI);
    S.addOperand(I.getOperand(0));
    S.addOperand(Imm);
    I = S;
  }
}

// Compare pseudos: sf form, then the consumer of the flag.
void AeonAsmPrinter::emitCompare(const MachineInstr *MI) {
  AeonMCInstLower Lower(OutContext, *this);
  unsigned Opc = MI->getOpcode();
  bool IsBranch = Opc == Aeon::BRCC_RR || Opc == Aeon::BRCC_RI;
  bool IsSelect = Opc == Aeon::SELECT_RR || Opc == Aeon::SELECT_RI;
  bool IsImm = Opc == Aeon::BRCC_RI || Opc == Aeon::SELECT_RI || Opc == Aeon::SETCC_RI;
  unsigned Base = IsBranch ? 0 : 1; // the select and set forms have the result first
  unsigned CC = MI->getOperand(Base).getImm();
  // a fused compare-and-branch where one exists. The object path relaxes it by distance; the text path writes the
  // original's `l.X` pseudo (InstPrinter), except bg.bles / bg.bleu, which have none and stay in reach only below 8 KB.
  if (IsBranch && aeonFuseBranches()) {
    AeonFusedBranch F;
    MCOperand A0 = Lower.lowerOperand(MI->getOperand(1)), B0 = Lower.lowerOperand(MI->getOperand(2));
    if (aeonFusedBranch(CC, IsImm, IsImm ? B0.getImm() : 0, F)) {
      MCInst I;
      I.setOpcode(F.Opc);
      I.addOperand(F.Swap ? B0 : A0);
      I.addOperand(F.Swap ? A0 : B0);
      I.addOperand(Lower.lowerOperand(MI->getOperand(3)));
      I.addOperand(MCOperand::createImm(AEON_RELAXABLE_MARK));
      if (!(OutStreamer->hasRawTextSupport() && (F.Opc == Aeon::BG_BLES || F.Opc == Aeon::BG_BLEU) && FunctionBytes > 8000)) {
        emitChecked(I);
        return;
      }
    }
  }
  AeonCmpPlan P;
  if (!aeonCmpPlan(CC, P))
    aeonFatal("AEON: no compare form for this condition code");
  MCOperand A = Lower.lowerOperand(MI->getOperand(Base + 1));
  MCOperand B = Lower.lowerOperand(MI->getOperand(Base + 2));
  bool SetPolarity;
  if (IsImm) {
    int64_t V = B.getImm();
    unsigned Sf = isInt<8>(V) ? P.SfBn : P.SfBg;
    if (!Sf)
      aeonFatal("AEON: no immediate compare form for this condition code");
    emitRR(Sf, A, B);
    SetPolarity = true;
  } else {
    emitRR(P.SfRR, P.Swap ? B : A, P.Swap ? A : B);
    SetPolarity = P.BranchIfSet;
  }
  MCInst I;
  if (IsBranch) {
    I.setOpcode(SetPolarity ? Aeon::BN_BF : Aeon::BN_BNF);
    I.addOperand(Lower.lowerOperand(MI->getOperand(3)));
  } else if (IsSelect) {
    MCOperand T = Lower.lowerOperand(MI->getOperand(Base + 3)), F = Lower.lowerOperand(MI->getOperand(Base + 4));
    I.setOpcode(Aeon::BN_CMOV);
    I.addOperand(Lower.lowerOperand(MI->getOperand(0)));
    I.addOperand(SetPolarity ? T : F);
    I.addOperand(SetPolarity ? F : T);
  } else { // set: 1 when the condition holds
    I.setOpcode(Aeon::BN_CMOVII);
    I.addOperand(Lower.lowerOperand(MI->getOperand(0)));
    I.addOperand(MCOperand::createImm(SetPolarity ? 1 : 0));
    I.addOperand(MCOperand::createImm(SetPolarity ? 0 : 1));
  }
  emitChecked(I);
}

void AeonAsmPrinter::emitInstruction(const MachineInstr *MI) {
  AeonMCInstLower Lower(OutContext, *this);
  MCInst I;
  switch (MI->getOpcode()) {
  case Aeon::JMP:
    // the 2-byte jump, marked so that the assembler widens it by distance (bt, bn, bg).
    I.setOpcode(ShortForms ? Aeon::BT_J : Aeon::BN_J);
    I.addOperand(Lower.lowerOperand(MI->getOperand(0)));
    if (ShortForms)
      I.addOperand(MCOperand::createImm(AEON_RELAXABLE_MARK));
    break;
  case Aeon::LI: {
    MCOperand D = Lower.lowerOperand(MI->getOperand(0));
    SmallVector<AeonImmStep, 2> Steps;
    aeonImmSteps(static_cast<uint32_t>(MI->getOperand(1).getImm()), Steps);
    for (unsigned N = 0; N != Steps.size(); ++N) {
      MCInst S;
      S.setOpcode(Steps[N].Opc);
      S.addOperand(D);
      if (Steps[N].ReadsReg)
        S.addOperand(N ? D : MCOperand::createReg(Aeon::R0));
      S.addOperand(MCOperand::createImm(Steps[N].Imm));
      emitChecked(S);
    }
    return;
  }
  case Aeon::CALL:
    I.setOpcode(Aeon::BG_JAL);
    I.addOperand(Lower.lowerOperand(MI->getOperand(0)));
    break;
  case Aeon::CALLR:
    I.setOpcode(Aeon::BT_JALR);
    I.addOperand(Lower.lowerOperand(MI->getOperand(0)));
    break;
  case Aeon::RET:
    I.setOpcode(Aeon::BT_JR);
    I.addOperand(MCOperand::createReg(aeonGpr(aeonAbi().Link)));
    break;
  case Aeon::BRCC_RR:
  case Aeon::BRCC_RI:
  case Aeon::SELECT_RR:
  case Aeon::SELECT_RI:
  case Aeon::SETCC_RR:
  case Aeon::SETCC_RI:
    emitCompare(MI);
    return;
  default:
    if (MI->getDesc().isPseudo())
      aeonFatal("AEON: pseudo instruction reached the printer unexpanded");
    Lower.lower(MI, I);
    if (ShortForms)
      shorten(I);
    break;
  }
  emitChecked(I);
}
