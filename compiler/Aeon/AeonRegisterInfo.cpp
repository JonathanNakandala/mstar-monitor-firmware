//===----------------------------------------------------------------------===//
//
// Part of the LLVM Project, under the Apache License v2.0 with LLVM Exceptions.
// See https://llvm.org/LICENSE.txt for license information.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

#include "AeonRegisterInfo.h"
#include "Aeon.h"
#include "AeonInstrInfo.h"
#include "AeonSubtarget.h"
#include "llvm/ADT/BitVector.h"
#include "llvm/CodeGen/MachineFrameInfo.h"
#include "llvm/CodeGen/MachineFunction.h"
#include "llvm/CodeGen/MachineInstrBuilder.h"
#include "llvm/Support/ErrorHandling.h"

using namespace llvm;

#define GET_REGINFO_TARGET_DESC
#include "AeonGenRegisterInfo.inc"

AeonRegisterInfo::AeonRegisterInfo(const AeonAbi &A) : AeonGenRegisterInfo(aeonGpr(A.Link)), Abi(A) {
  for (unsigned N : Abi.CalleeSaved)
    CalleeSaved.push_back(aeonGpr(N));
  CalleeSaved.push_back(0);
  // A call preserves the stack pointer and every callee-saved register except the link register (the call writes it).
  PreservedMask.assign((getNumRegs() + 31) / 32, 0);
  auto Keep = [&](MCRegister R) { PreservedMask[R.id() / 32] |= 1u << (R.id() % 32); };
  Keep(aeonGpr(0));
  Keep(aeonGpr(Abi.Sp));
  for (unsigned N : Abi.CalleeSaved)
    if (N != Abi.Link)
      Keep(aeonGpr(N));
}

bool AeonRegisterInfo::shouldRealignStack(const MachineFunction &MF) const {
  return MF.getFunction().hasFnAttribute(AeonAlignStackAttr) && MF.getFrameInfo().getMaxAlign() > Align(Abi.StackAlign);
}

BitVector AeonRegisterInfo::getReservedRegs(const MachineFunction &MF) const {
  BitVector Reserved(getNumRegs());
  Reserved.set(aeonGpr(0));       // reads as zero
  Reserved.set(aeonGpr(Abi.Sp));
  Reserved.set(aeonGpr(Abi.Link));
  for (unsigned N : Abi.NeverAllocated) // r2: call-clobbered scratch the compiler never uses
    Reserved.set(aeonGpr(N));
  if (hasStackRealignment(MF))
    Reserved.set(callerSpRegister());
  Reserved.set(Aeon::F);
  Reserved.set(Aeon::CY);
  return Reserved;
}

// The address operand is the frame index; the displacement immediate sits before it in loads and stores
// (rd, off, base / off, base, src) and after it in addi (rd, base, imm).
bool AeonRegisterInfo::eliminateFrameIndex(MachineBasicBlock::iterator II, int SPAdj, unsigned FIOperandNum,
                                           RegScavenger *RS) const {
  MachineInstr &MI = *II;
  MachineBasicBlock &MBB = *MI.getParent();
  MachineFunction &MF = *MBB.getParent();
  const AeonInstrInfo &TII = *static_cast<const AeonInstrInfo *>(MF.getSubtarget().getInstrInfo());
  DebugLoc DL = MI.getDebugLoc();
  int FI = MI.getOperand(FIOperandNum).getIndex();
  unsigned Opc = MI.getOpcode();
  bool IsAddi = Opc == Aeon::BN_ADDI || Opc == Aeon::BG_ADDI;
  unsigned ImmIdx = IsAddi ? FIOperandNum + 1 : FIOperandNum - 1;

  Register Base;
  int64_t Off = MF.getSubtarget().getFrameLowering()->getFrameIndexReference(MF, FI, Base).getFixed() + SPAdj +
                MI.getOperand(ImmIdx).getImm();
  MI.getOperand(FIOperandNum).ChangeToRegister(Base, false);

  // Field of the instruction: bits, scale. Widen the bn form to its bg twin when the offset does not fit.
  struct Form { unsigned Opc, Bits, Shift, Wide; };
  static const Form Forms[] = {
      {Aeon::BN_LWZ, 6, 2, Aeon::BG_LWZ},  {Aeon::BN_SW, 6, 2, Aeon::BG_SW},   {Aeon::BN_LHZ, 7, 1, Aeon::BG_LHZ},
      {Aeon::BN_SH, 7, 1, Aeon::BG_SH},    {Aeon::BN_LBZ, 8, 0, Aeon::BG_LBZ}, {Aeon::BN_LBS, 8, 0, Aeon::BG_LBS},
      {Aeon::BN_SB, 8, 0, Aeon::BG_SB},    {Aeon::BN_LHS, 7, 1, 0},            {Aeon::BN_ADDI, 8, 0, Aeon::BG_ADDI},
      {Aeon::BG_LWZ, 14, 2, 0},            {Aeon::BG_SW, 14, 2, 0},            {Aeon::BG_LHZ, 15, 1, 0},
      {Aeon::BG_SH, 15, 1, 0},             {Aeon::BG_LBZ, 16, 0, 0},           {Aeon::BG_LBS, 16, 0, 0},
      {Aeon::BG_SB, 16, 0, 0},             {Aeon::BG_ADDI, 16, 0, 0},
  };
  const Form *F = nullptr;
  for (const Form &C : Forms)
    if (C.Opc == Opc)
      F = &C;
  if (!F)
    aeonFatal("AEON: frame index in an unexpected instruction");
  auto Fits = [&](unsigned Bits, unsigned Shift) {
    return (Off & ((1 << Shift) - 1)) == 0 && isIntN(Bits, Off >> Shift);
  };
  if (!Fits(F->Bits, F->Shift)) {
    if (F->Wide) {
      const Form *W = nullptr;
      for (const Form &C : Forms)
        if (C.Opc == F->Wide)
          W = &C;
      if (Fits(W->Bits, W->Shift)) {
        MI.setDesc(TII.get(F->Wide));
        MI.getOperand(ImmIdx).ChangeToImmediate(Off);
        return false;
      }
    } else if (Opc == Aeon::BN_LHS && Fits(15, 1)) {
      // bg.lhs is not T0: bg.lhz then bn.exths in place.
      Register Dst = MI.getOperand(0).getReg();
      MI.setDesc(TII.get(Aeon::BG_LHZ));
      MI.getOperand(ImmIdx).ChangeToImmediate(Off);
      BuildMI(MBB, std::next(II), DL, TII.get(Aeon::BN_EXTHS), Dst).addReg(Dst);
      return false;
    }
    aeonFatal(Twine("AEON: frame offset ") + Twine(Off) + " in function '" + MF.getName() +
                       "' is beyond the reach of the instruction's offset field (16 bits); the frame is too large");
  }
  MI.getOperand(ImmIdx).ChangeToImmediate(Off);
  return false;
}
