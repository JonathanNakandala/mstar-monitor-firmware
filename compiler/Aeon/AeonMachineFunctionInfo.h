//===----------------------------------------------------------------------===//
//
// Part of the LLVM Project, under the Apache License v2.0 with LLVM Exceptions.
// See https://llvm.org/LICENSE.txt for license information.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// Per-function state of the AEON code generator: where the unnamed arguments of a variadic function start.
#ifndef AEON_MACHINEFUNCTIONINFO_H
#define AEON_MACHINEFUNCTIONINFO_H

#include "llvm/CodeGen/MachineFunction.h"

namespace llvm {
class AeonMachineFunctionInfo : public MachineFunctionInfo {
  int VarArgsFrameIndex = 0;
  Register SRetReg; // the virtual register holding the incoming hidden result pointer, returned in r3

public:
  AeonMachineFunctionInfo(const Function &, const TargetSubtargetInfo *) {}
  MachineFunctionInfo *clone(BumpPtrAllocator &Allocator, MachineFunction &DestMF,
                             const DenseMap<MachineBasicBlock *, MachineBasicBlock *> &Src2DstMBB) const override {
    return DestMF.cloneInfo<AeonMachineFunctionInfo>(*this);
  }
  int getVarArgsFrameIndex() const { return VarArgsFrameIndex; }
  void setVarArgsFrameIndex(int FI) { VarArgsFrameIndex = FI; }
  Register getSRetReg() const { return SRetReg; }
  void setSRetReg(Register R) { SRetReg = R; }
};
} // namespace llvm

#endif
