//===----------------------------------------------------------------------===//
//
// Part of the LLVM Project, under the Apache License v2.0 with LLVM Exceptions.
// See https://llvm.org/LICENSE.txt for license information.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

#ifndef AEON_REGISTERINFO_H
#define AEON_REGISTERINFO_H

#include "Aeon.h"
#include "AeonAbi.h"
#include "llvm/CodeGen/TargetRegisterInfo.h"
#include <vector>

#define GET_REGINFO_HEADER
#include "AeonGenRegisterInfo.inc"

namespace llvm {
// Register numbers (r0..r31) to the generated enum: the MC layer relies on the enum being consecutive (Aeon::R0 + n).
inline MCRegister aeonGpr(unsigned N) { return MCRegister(Aeon::R0 + N); }

class AeonRegisterInfo : public AeonGenRegisterInfo {
  const AeonAbi &Abi;
  std::vector<MCPhysReg> CalleeSaved;  // zero terminated
  std::vector<uint32_t> PreservedMask; // regmask of a call: callee-saved registers and sp
public:
  explicit AeonRegisterInfo(const AeonAbi &Abi);

  const MCPhysReg *getCalleeSavedRegs(const MachineFunction *MF) const override { return CalleeSaved.data(); }
  const uint32_t *getCallPreservedMask(const MachineFunction &MF, CallingConv::ID) const override {
    return PreservedMask.data();
  }
  BitVector getReservedRegs(const MachineFunction &MF) const override;
  const TargetRegisterClass *getPointerRegClass(unsigned Kind = 0) const override { return &Aeon::GPRRegClass; }
  bool eliminateFrameIndex(MachineBasicBlock::iterator II, int SPAdj, unsigned FIOperandNum,
                           RegScavenger *RS = nullptr) const override;
  // Only a function that asks for more than the stack alignment of the ABI realigns its frame (aeonRealignsStack).
  bool shouldRealignStack(const MachineFunction &MF) const override;
  // The register that holds the stack pointer of the caller in such a function.
  MCRegister callerSpRegister() const { return aeonGpr(Abi.CalleeSaved.back()); }
  Register getFrameRegister(const MachineFunction &MF) const override { return aeonGpr(Abi.Sp); }
  bool requiresRegisterScavenging(const MachineFunction &MF) const override { return false; }
};
} // namespace llvm

#endif
