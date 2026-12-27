//===----------------------------------------------------------------------===//
//
// Part of the LLVM Project, under the Apache License v2.0 with LLVM Exceptions.
// See https://llvm.org/LICENSE.txt for license information.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// Registers the AEON disassembler with the TargetRegistry (the decoder is aeon-llvm/src/AeonDisassembler.cpp).
#include "AeonMC.h"
#include "../MCTargetDesc/AeonOptions.h"
#include "../TargetInfo/AeonTargetInfo.h"
#include "llvm/MC/TargetRegistry.h"
#include "llvm/Support/Compiler.h"

using namespace llvm;

namespace {
// llvm-mc passes the offset inside the byte array as the address; -aeon-addr moves it to the section base.
class AeonLLVMDisassembler : public AeonDisassembler {
public:
  using AeonDisassembler::AeonDisassembler;
  DecodeStatus getInstruction(MCInst &MI, uint64_t &Size, ArrayRef<uint8_t> Bytes, uint64_t Address,
                              raw_ostream &CS) const override {
    aeonLastDecodeAddr = Address + aeonSectionBase();
    return AeonDisassembler::getInstruction(MI, Size, Bytes, aeonLastDecodeAddr, CS);
  }
};
} // namespace

static MCDisassembler *createDisassembler(const Target &, const MCSubtargetInfo &STI, MCContext &Ctx) {
  aeonApplyOptions(/*Assembling=*/false);
  aeonUseDecodeAddr = true;
  return new AeonLLVMDisassembler(STI, Ctx);
}

extern "C" LLVM_ABI LLVM_EXTERNAL_VISIBILITY void LLVMInitializeAeonDisassembler() {
  TargetRegistry::RegisterMCDisassembler(getTheAeonTarget(), createDisassembler);
}
