//===----------------------------------------------------------------------===//
//
// Part of the LLVM Project, under the Apache License v2.0 with LLVM Exceptions.
// See https://llvm.org/LICENSE.txt for license information.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// Registers the AEON assembler front end with the TargetRegistry (the parser itself is aeon-llvm/src/AeonAsmParser.cpp).
#include "AeonMC.h"
#include "../MCTargetDesc/AeonOptions.h"
#include "../TargetInfo/AeonTargetInfo.h"
#include "llvm/MC/TargetRegistry.h"
#include "llvm/Support/Compiler.h"

using namespace llvm;

static MCTargetAsmParser *createParser(const MCSubtargetInfo &STI, MCAsmParser &P, const MCInstrInfo &MII) {
  aeonApplyOptions(/*Assembling=*/true);
  return createAeonAsmParser(STI, P, MII);
}

extern "C" LLVM_ABI LLVM_EXTERNAL_VISIBILITY void LLVMInitializeAeonAsmParser() {
  TargetRegistry::RegisterMCAsmParser(getTheAeonTarget(), createParser);
}
