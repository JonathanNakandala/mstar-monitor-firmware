//===----------------------------------------------------------------------===//
//
// Part of the LLVM Project, under the Apache License v2.0 with LLVM Exceptions.
// See https://llvm.org/LICENSE.txt for license information.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

#include "AeonFrameLowering.h"
#include "Aeon.h"
#include "AeonInstrInfo.h"
#include "AeonSubtarget.h"
#include "llvm/CodeGen/MachineFrameInfo.h"
#include "llvm/CodeGen/MachineFunction.h"
#include "llvm/CodeGen/MachineInstrBuilder.h"
#include "llvm/Support/ErrorHandling.h"

using namespace llvm;

static void adjustSp(MachineBasicBlock &MBB, MachineBasicBlock::iterator I, const DebugLoc &DL, const AeonInstrInfo &TII,
                     const AeonAbi &Abi, int64_t Amount, MachineInstr::MIFlag Flag) {
  if (!Amount)
    return;
  Register Sp = aeonGpr(Abi.Sp);
  if (isInt<8>(Amount))
    BuildMI(MBB, I, DL, TII.get(Aeon::BN_ADDI), Sp).addReg(Sp).addImm(Amount).setMIFlag(Flag);
  else if (isInt<16>(Amount))
    BuildMI(MBB, I, DL, TII.get(Aeon::BG_ADDI), Sp).addReg(Sp).addImm(Amount).setMIFlag(Flag);
  else
    aeonFatal("AEON: stack frame of " + Twine(std::abs(Amount)) + " bytes is beyond the reach of bg.addi (16 bits signed)");
}

static const AeonRegisterInfo &registerInfo(const MachineFunction &MF) {
  return *static_cast<const AeonRegisterInfo *>(MF.getSubtarget().getRegisterInfo());
}

// Two registers that hold nothing at the entry and at the return of a function: not an argument or a result, not saved
// for the caller, not reserved. A frame that realigns the stack uses them in its prologue and epilogue.
static std::pair<Register, Register> freeRegisters(const AeonAbi &Abi) {
  SmallVector<Register, 2> Free;
  for (unsigned N = 1; N != 32 && Free.size() != 2; ++N)
    if (N != Abi.Sp && N != Abi.Link && N != Abi.Result && N != Abi.ResultHi && !is_contained(Abi.Args, N) &&
        !is_contained(Abi.CalleeSaved, N) && !is_contained(Abi.NeverAllocated, N))
      Free.push_back(aeonGpr(N));
  if (Free.size() != 2)
    aeonFatal("AEON: the ABI leaves no free registers to align the stack with");
  return {Free[0], Free[1]};
}

// r1 = (r1 - Size) rounded down to Alignment. The old r1 stays in the first free register until the callee-saved registers
// are stored (spillCalleeSavedRegisters). r1 itself changes once, so nothing below it is ever in use.
static void alignSp(MachineBasicBlock &MBB, const DebugLoc &DL, const AeonInstrInfo &TII, const AeonAbi &Abi,
                    uint64_t Size, Align Alignment) {
  auto [CallerSp, NewSp] = freeRegisters(Abi);
  MachineBasicBlock::iterator I = MBB.begin();
  Register Sp = aeonGpr(Abi.Sp);
  if (!isInt<16>(-int64_t(Size)))
    aeonFatal("AEON: stack frame of " + Twine(Size) + " bytes is beyond the reach of bg.addi (16 bits signed)");
  BuildMI(MBB, I, DL, TII.get(Aeon::BT_MOV), CallerSp).addReg(Sp).setMIFlag(MachineInstr::FrameSetup);
  BuildMI(MBB, I, DL, TII.get(Aeon::BG_ADDI), NewSp).addReg(Sp).addImm(-int64_t(Size)).setMIFlag(MachineInstr::FrameSetup);
  for (unsigned Opc : {Aeon::BN_SRLI, Aeon::BN_SLLI})
    BuildMI(MBB, I, DL, TII.get(Opc), NewSp).addReg(NewSp).addImm(Log2(Alignment)).setMIFlag(MachineInstr::FrameSetup);
  BuildMI(MBB, I, DL, TII.get(Aeon::BT_MOV), Sp).addReg(NewSp, RegState::Kill).setMIFlag(MachineInstr::FrameSetup);
}

bool AeonFrameLowering::hasFPImpl(const MachineFunction &MF) const { return registerInfo(MF).hasStackRealignment(MF); }

StackOffset AeonFrameLowering::getFrameIndexReference(const MachineFunction &MF, int FI, Register &FrameReg) const {
  const MachineFrameInfo &MFI = MF.getFrameInfo();
  const AeonRegisterInfo &TRI = registerInfo(MF);
  if (MFI.isFixedObjectIndex(FI) && TRI.hasStackRealignment(MF)) { // incoming arguments: a known place in the caller's frame
    FrameReg = TRI.callerSpRegister();
    return StackOffset::getFixed(MFI.getObjectOffset(FI));
  }
  FrameReg = aeonGpr(Abi.Sp);
  return StackOffset::getFixed(MFI.getObjectOffset(FI) + int64_t(MFI.getStackSize()));
}

bool AeonFrameLowering::spillCalleeSavedRegisters(MachineBasicBlock &MBB, MachineBasicBlock::iterator MI,
                                                  ArrayRef<CalleeSavedInfo> CSI, const TargetRegisterInfo *TRI) const {
  const MachineFunction &MF = *MBB.getParent();
  if (!registerInfo(MF).hasStackRealignment(MF))
    return false; // the generic stores
  const AeonInstrInfo &TII = *static_cast<const AeonInstrInfo *>(MF.getSubtarget().getInstrInfo());
  DebugLoc DL = MI == MBB.end() ? DebugLoc() : MI->getDebugLoc();
  for (const CalleeSavedInfo &I : CSI)
    TII.storeRegToStackSlot(MBB, MI, I.getReg(), /*isKill=*/true, I.getFrameIdx(), &Aeon::GPRRegClass, Register());
  BuildMI(MBB, MI, DL, TII.get(Aeon::BT_MOV), registerInfo(MF).callerSpRegister())
      .addReg(freeRegisters(Abi).first, RegState::Kill)
      .setMIFlag(MachineInstr::FrameSetup);
  return true;
}

// The loads overwrite the register with the caller's stack pointer, so it moves to a free one first; the epilogue ends with it.
bool AeonFrameLowering::restoreCalleeSavedRegisters(MachineBasicBlock &MBB, MachineBasicBlock::iterator MI,
                                                    MutableArrayRef<CalleeSavedInfo> CSI,
                                                    const TargetRegisterInfo *TRI) const {
  const MachineFunction &MF = *MBB.getParent();
  if (!registerInfo(MF).hasStackRealignment(MF))
    return false; // the generic loads
  const AeonInstrInfo &TII = *static_cast<const AeonInstrInfo *>(MF.getSubtarget().getInstrInfo());
  DebugLoc DL = MI == MBB.end() ? DebugLoc() : MI->getDebugLoc();
  BuildMI(MBB, MI, DL, TII.get(Aeon::BT_MOV), freeRegisters(Abi).first)
      .addReg(registerInfo(MF).callerSpRegister())
      .setMIFlag(MachineInstr::FrameDestroy);
  for (const CalleeSavedInfo &I : reverse(CSI))
    TII.loadRegFromStackSlot(MBB, MI, I.getReg(), I.getFrameIdx(), &Aeon::GPRRegClass, Register());
  return true;
}

void AeonFrameLowering::emitPrologue(MachineFunction &MF, MachineBasicBlock &MBB) const {
  const AeonInstrInfo &TII = *static_cast<const AeonInstrInfo *>(MF.getSubtarget().getInstrInfo());
  uint64_t Size = MF.getFrameInfo().getStackSize();
  // The entry block can be empty (it only falls through to a loop header), and dereferencing begin() of an empty block
  // is the failed ilist sentinel assertion (the debug location was read before adjustSp could see that a leaf needs no adjustment).
  DebugLoc DL = MBB.empty() ? DebugLoc() : MBB.begin()->getDebugLoc();
  if (registerInfo(MF).hasStackRealignment(MF))
    return alignSp(MBB, DL, TII, Abi, Size, MF.getFrameInfo().getMaxAlign());
  adjustSp(MBB, MBB.begin(), DL, TII, Abi, -int64_t(Size), MachineInstr::FrameSetup);
}

void AeonFrameLowering::emitEpilogue(MachineFunction &MF, MachineBasicBlock &MBB) const {
  const AeonInstrInfo &TII = *static_cast<const AeonInstrInfo *>(MF.getSubtarget().getInstrInfo());
  MachineBasicBlock::iterator I = MBB.getLastNonDebugInstr();
  assert(I->getOpcode() == Aeon::RET && "the epilogue goes before the return");
  if (registerInfo(MF).hasStackRealignment(MF)) {
    BuildMI(MBB, I, I->getDebugLoc(), TII.get(Aeon::BT_MOV), aeonGpr(Abi.Sp))
        .addReg(freeRegisters(Abi).first, RegState::Kill)
        .setMIFlag(MachineInstr::FrameDestroy);
    return;
  }
  uint64_t Size = MF.getFrameInfo().getStackSize();
  adjustSp(MBB, I, I->getDebugLoc(), TII, Abi, int64_t(Size), MachineInstr::FrameDestroy);
}

// Outgoing arguments live in the reserved bottom of the frame, so the call frame pseudos only disappear.
MachineBasicBlock::iterator AeonFrameLowering::eliminateCallFramePseudoInstr(MachineFunction &MF, MachineBasicBlock &MBB,
                                                                            MachineBasicBlock::iterator I) const {
  return MBB.erase(I);
}

void AeonFrameLowering::determineCalleeSaves(MachineFunction &MF, BitVector &SavedRegs, RegScavenger *RS) const {
  TargetFrameLowering::determineCalleeSaves(MF, SavedRegs, RS);
  // A function that calls saves the link register (the call writes it, so the generic scan already sees it); make it
  // explicit for a function that only reads it through a tail path.
  if (MF.getFrameInfo().hasCalls())
    SavedRegs.set(aeonGpr(Abi.Link));
  if (registerInfo(MF).hasStackRealignment(MF))
    SavedRegs.set(registerInfo(MF).callerSpRegister());
  if (MF.getFrameInfo().hasVarSizedObjects())
    aeonFatal("AEON: dynamic stack allocation (alloca) is not supported yet");
}
