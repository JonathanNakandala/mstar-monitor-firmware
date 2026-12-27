//===----------------------------------------------------------------------===//
//
// Part of the LLVM Project, under the Apache License v2.0 with LLVM Exceptions.
// See https://llvm.org/LICENSE.txt for license information.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

#ifndef AEON_FRAMELOWERING_H
#define AEON_FRAMELOWERING_H

#include "AeonAbi.h"
#include "llvm/CodeGen/TargetFrameLowering.h"

namespace llvm {
class AeonSubtarget;

// Frame: addi r1,r1,-N at entry; outgoing arguments at the bottom (0(r1) up), locals above, then the callee-saved
// registers with the link register at N-4 and the others descending, restored in reverse; no frame pointer, no alloca.
// A function that asks for an alignment above that of the ABI rounds r1 down after the subtraction and keeps the stack
// pointer of the caller in a callee-saved register: its incoming stack arguments are reached from there.
// A leaf with no locals and no saved registers does not touch r1.
class AeonFrameLowering : public TargetFrameLowering {
  const AeonAbi &Abi;

public:
  explicit AeonFrameLowering(const AeonAbi &Abi)
      : TargetFrameLowering(StackGrowsDown, Align(Abi.StackAlign), /*LocalAreaOffset=*/0, Align(Abi.StackAlign)),
        Abi(Abi) {}


  void emitPrologue(MachineFunction &MF, MachineBasicBlock &MBB) const override;
  void emitEpilogue(MachineFunction &MF, MachineBasicBlock &MBB) const override;
  bool hasReservedCallFrame(const MachineFunction &MF) const override { return true; }
  bool hasFPImpl(const MachineFunction &MF) const override;
  StackOffset getFrameIndexReference(const MachineFunction &MF, int FI, Register &FrameReg) const override;
  bool spillCalleeSavedRegisters(MachineBasicBlock &MBB, MachineBasicBlock::iterator MI, ArrayRef<CalleeSavedInfo> CSI,
                                 const TargetRegisterInfo *TRI) const override;
  bool restoreCalleeSavedRegisters(MachineBasicBlock &MBB, MachineBasicBlock::iterator MI,
                                   MutableArrayRef<CalleeSavedInfo> CSI, const TargetRegisterInfo *TRI) const override;
  MachineBasicBlock::iterator eliminateCallFramePseudoInstr(MachineFunction &MF, MachineBasicBlock &MBB,
                                                            MachineBasicBlock::iterator I) const override;
  void determineCalleeSaves(MachineFunction &MF, BitVector &SavedRegs, RegScavenger *RS) const override;
};
} // namespace llvm

#endif
