//===----------------------------------------------------------------------===//
//
// Part of the LLVM Project, under the Apache License v2.0 with LLVM Exceptions.
// See https://llvm.org/LICENSE.txt for license information.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

#include "AeonSubtarget.h"
#include "llvm/CodeGen/LibcallLoweringInfo.h"
#include "llvm/MC/TargetRegistry.h"

using namespace llvm;

#define DEBUG_TYPE "aeon-subtarget"

#define GET_SUBTARGETINFO_TARGET_DESC
#define GET_SUBTARGETINFO_CTOR
#include "AeonGenSubtargetInfo.inc"

void AeonSubtarget::anchor() {}

AeonSubtarget::AeonSubtarget(const Triple &TT, StringRef CPU, StringRef FS, const TargetMachine &TM)
    : AeonGenSubtargetInfo(TT, CPU.empty() ? "generic" : CPU, /*TuneCPU=*/CPU.empty() ? "generic" : CPU, FS),
      Abi(aeonAbi()), InstrInfo(*this, Abi), FrameLowering(Abi), TLInfo(TM, *this) {}

// The SelectionDAG's own libcall table (used by the memcpy/memmove/memset expansion) is separate from the one the
// target lowering fills; the triple names no OS so it starts empty and a call past the inline limit had no callee name.
void AeonSubtarget::initLibcallLoweringInfo(LibcallLoweringInfo &Info) const {
  Info.setLibcallImpl(RTLIB::MEMCPY, RTLIB::impl_memcpy);
  Info.setLibcallImpl(RTLIB::MEMMOVE, RTLIB::impl_memmove);
  Info.setLibcallImpl(RTLIB::MEMSET, RTLIB::impl_memset);
}
