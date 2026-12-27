//===----------------------------------------------------------------------===//
//
// Part of the LLVM Project, under the Apache License v2.0 with LLVM Exceptions.
// See https://llvm.org/LICENSE.txt for license information.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

#ifndef AEON_INSTRINFO_H
#define AEON_INSTRINFO_H

#include "AeonRegisterInfo.h"
#include "llvm/CodeGen/TargetInstrInfo.h"

#define GET_INSTRINFO_HEADER
#include "AeonGenInstrInfo.inc"

namespace llvm {
class AeonSubtarget;

/// One instruction of a constant build: opcode, whether it reads a register (r0 first, then the result), immediate.
struct AeonImmStep {
  unsigned Opc;
  bool ReadsReg;
  int32_t Imm;
};
void aeonImmSteps(uint32_t V, SmallVectorImpl<AeonImmStep> &Steps);

class AeonInstrInfo : public AeonGenInstrInfo {
  const AeonRegisterInfo RI;
  virtual void anchor();

public:
  explicit AeonInstrInfo(const AeonSubtarget &STI, const AeonAbi &Abi);

  const AeonRegisterInfo &getRegisterInfo() const { return RI; }

  void copyPhysReg(MachineBasicBlock &MBB, MachineBasicBlock::iterator I, const DebugLoc &DL, Register DestReg,
                   Register SrcReg, bool KillSrc, bool RenamableDest = false, bool RenamableSrc = false) const override;
  void storeRegToStackSlot(MachineBasicBlock &MBB, MachineBasicBlock::iterator MI, Register SrcReg, bool isKill,
                           int FrameIndex, const TargetRegisterClass *RC, Register VReg,
                           MachineInstr::MIFlag Flags = MachineInstr::NoFlags) const override;
  void loadRegFromStackSlot(MachineBasicBlock &MBB, MachineBasicBlock::iterator MI, Register DestReg, int FrameIdx,
                            const TargetRegisterClass *RC, Register VReg, unsigned SubReg = 0,
                            MachineInstr::MIFlag Flags = MachineInstr::NoFlags) const override;

  unsigned getInstSizeInBytes(const MachineInstr &MI) const override;
  bool isAsCheapAsAMove(const MachineInstr &MI) const override {
    if (MI.getOpcode() != Aeon::LI)
      return AeonGenInstrInfo::isAsCheapAsAMove(MI);
    SmallVector<AeonImmStep, 2> Steps;
    aeonImmSteps(static_cast<uint32_t>(MI.getOperand(1).getImm()), Steps);
    return Steps.size() == 1;
  }

  bool reverseBranchCondition(SmallVectorImpl<MachineOperand> &Cond) const override;
  bool analyzeBranch(MachineBasicBlock &MBB, MachineBasicBlock *&TBB, MachineBasicBlock *&FBB,
                     SmallVectorImpl<MachineOperand> &Cond, bool AllowModify) const override;
  unsigned removeBranch(MachineBasicBlock &MBB, int *BytesRemoved = nullptr) const override;
  unsigned insertBranch(MachineBasicBlock &MBB, MachineBasicBlock *TBB, MachineBasicBlock *FBB,
                        ArrayRef<MachineOperand> Cond, const DebugLoc &DL, int *BytesAdded = nullptr) const override;
};

// The condition codes of the compare pseudos are ISD::CondCode values. These helpers describe what the AsmPrinter
// emits for a code: the sf form, whether its operands are swapped and whether bf (true) or bnf (false) consumes it.
struct AeonCmpPlan {
  unsigned SfRR, SfBn, SfBg; // register form, bn immediate form, bg immediate form (0: none)
  bool Swap;                 // register form compares (b, a)
  bool BranchIfSet;          // register form: true = bn.bf / first select operand when F is set (immediate forms: always)
};
bool aeonCmpPlan(unsigned CondCode, AeonCmpPlan &P);

// fused compare-and-branch. Every ISD condition has a register form (bg.beq/bne/bles/bleu/bgts/bgtu, 4 bytes; lt,
// ge, ult, uge swap the operands) and eq, ne, le, gt, leu, gtu have an immediate form: bn.* (3 bytes, immediate -4..3) or
// bg.* (4 bytes, -16..15). The branch is an MCInst with the relax marker, so the assembler widens bn to bg and bg to the
// compare plus bf macro by distance, as it does for the original assembler's `l.X`. `-aeon-fuse-branches=0` returns to compare + bf.
struct AeonFusedBranch {
  unsigned Opc;
  bool Swap; // register form: operands (b, a)
};
bool aeonFuseBranches();
bool aeonFusedBranch(unsigned CondCode, bool IsImm, int64_t Imm, AeonFusedBranch &F);
} // namespace llvm

#endif
