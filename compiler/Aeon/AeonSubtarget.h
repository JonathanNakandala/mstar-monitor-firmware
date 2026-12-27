//===----------------------------------------------------------------------===//
//
// Part of the LLVM Project, under the Apache License v2.0 with LLVM Exceptions.
// See https://llvm.org/LICENSE.txt for license information.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

#ifndef AEON_SUBTARGET_H
#define AEON_SUBTARGET_H

#include "AeonAbi.h"
#include "AeonFrameLowering.h"
#include "AeonISelLowering.h"
#include "AeonInstrInfo.h"
#include "llvm/CodeGen/SelectionDAGTargetInfo.h"
#include "llvm/CodeGen/TargetSubtargetInfo.h"

#define GET_SUBTARGETINFO_HEADER
#include "AeonGenSubtargetInfo.inc"

namespace llvm {
class AeonSubtarget : public AeonGenSubtargetInfo {
  virtual void anchor();
  const AeonAbi &Abi;
  AeonInstrInfo InstrInfo;
  AeonFrameLowering FrameLowering;
  AeonTargetLowering TLInfo;
  SelectionDAGTargetInfo TSInfo;

public:
  AeonSubtarget(const Triple &TT, StringRef CPU, StringRef FS, const TargetMachine &TM);

  void ParseSubtargetFeatures(StringRef CPU, StringRef TuneCPU, StringRef FS);
  const AeonAbi &getAbi() const { return Abi; }
  const TargetFrameLowering *getFrameLowering() const override { return &FrameLowering; }
  const AeonInstrInfo *getInstrInfo() const override { return &InstrInfo; }
  const AeonRegisterInfo *getRegisterInfo() const override { return &InstrInfo.getRegisterInfo(); }
  const AeonTargetLowering *getTargetLowering() const override { return &TLInfo; }
  const SelectionDAGTargetInfo *getSelectionDAGInfo() const override { return &TSInfo; }
  void initLibcallLoweringInfo(LibcallLoweringInfo &Info) const override;
};
} // namespace llvm

#endif
