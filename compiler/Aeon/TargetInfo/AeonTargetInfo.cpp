//===----------------------------------------------------------------------===//
//
// Part of the LLVM Project, under the Apache License v2.0 with LLVM Exceptions.
// See https://llvm.org/LICENSE.txt for license information.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// AEON R2: the Target object registered for Triple::aeon (arch name "aeon").
#include "AeonTargetInfo.h"
#include "llvm/MC/TargetRegistry.h"
#include "llvm/Support/Compiler.h"

using namespace llvm;

Target &llvm::getTheAeonTarget() {
  static Target TheAeonTarget;
  return TheAeonTarget;
}

extern "C" LLVM_ABI LLVM_EXTERNAL_VISIBILITY void LLVMInitializeAeonTargetInfo() {
  RegisterTarget<Triple::aeon> X(getTheAeonTarget(), "aeon", "AEON R2 (MStar/MediaTek 32-bit core)", "Aeon");
}
