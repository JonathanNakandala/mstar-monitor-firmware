//===----------------------------------------------------------------------===//
//
// Part of the LLVM Project, under the Apache License v2.0 with LLVM Exceptions.
// See https://llvm.org/LICENSE.txt for license information.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// Disassembler: the length comes from the first byte (generated table), the bytes are read most significant first
// into the instruction word, and the generated per-width decoder tables (DecoderTableAeon16/24/32) match it, the same
// multi-table shape that the in-tree Xtensa target uses for its 2 and 3 byte instructions. The one rule TableGen
// cannot express (`nonzero_field`, bg.lbs) is a post check from the generated rule table.
#include "AeonMC.h"
#include "llvm/MC/MCContext.h"
#include "llvm/MC/MCDecoder.h"
#include "llvm/MC/MCDecoderOps.h"
#include "llvm/MC/MCInst.h"
#include "llvm/Support/Debug.h" // the generated decoder uses LLVM_DEBUG: active in an assertions build

#define DEBUG_TYPE "aeon-disassembler"

using namespace llvm;
using DecodeStatus = MCDisassembler::DecodeStatus;
using namespace llvm::MCD;

static DecodeStatus DecodeGPRRegisterClass(MCInst &Inst, uint64_t N, uint64_t, const MCDisassembler *) {
  if (N > 31)
    return MCDisassembler::Fail;
  Inst.addOperand(MCOperand::createReg(Aeon::R0 + N));
  return MCDisassembler::Success;
}

static DecodeStatus DecodeVPRRegisterClass(MCInst &Inst, uint64_t N, uint64_t, const MCDisassembler *) {
  if (N > 31)
    return MCDisassembler::Fail;
  Inst.addOperand(MCOperand::createReg(Aeon::V0 + N));
  return MCDisassembler::Success;
}

template <unsigned W>
static DecodeStatus decodeSImm(MCInst &Inst, uint64_t V, uint64_t, const MCDisassembler *) {
  Inst.addOperand(MCOperand::createImm(SignExtend64<W>(V)));
  return MCDisassembler::Success;
}

template <unsigned W>
static DecodeStatus decodeUImm(MCInst &Inst, uint64_t V, uint64_t, const MCDisassembler *) {
  Inst.addOperand(MCOperand::createImm(V));
  return MCDisassembler::Success;
}

template <unsigned Signed, unsigned W, unsigned Shift>
static DecodeStatus decodeMemOff(MCInst &Inst, uint64_t V, uint64_t, const MCDisassembler *) {
  int64_t X = Signed ? SignExtend64<W>(V) : static_cast<int64_t>(V);
  Inst.addOperand(MCOperand::createImm(X * (int64_t(1) << Shift)));
  return MCDisassembler::Success;
}

template <unsigned Signed, unsigned W>
static DecodeStatus decodeTarget(MCInst &Inst, uint64_t V, uint64_t, const MCDisassembler *) {
  Inst.addOperand(MCOperand::createImm(Signed ? SignExtend64<W>(V) : static_cast<int64_t>(V)));
  return MCDisassembler::Success;
}

#include "AeonGenDisassembler.inc"

DecodeStatus AeonDisassembler::getInstruction(MCInst &MI, uint64_t &Size, ArrayRef<uint8_t> Bytes,
                                              uint64_t Address, raw_ostream &) const {
  Size = 0;
  if (Bytes.empty())
    return MCDisassembler::Fail;
  unsigned Len = aeonInsnLength(Bytes[0]);
  if (Len == 0) { // not an instruction start: one byte is skipped (the original objdump prints it as data)
    Size = 1;
    return MCDisassembler::Fail;
  }
  if (Bytes.size() < Len)
    return MCDisassembler::Fail;
  uint32_t Word = 0;
  for (unsigned I = 0; I != Len; ++I) // first byte is the most significant
    Word = (Word << 8) | Bytes[I];
  DecodeStatus S;
  switch (Len) {
  case 2: S = decodeInstruction(DecoderTableAeon16, MI, static_cast<uint16_t>(Word), Address, this, STI); break;
  case 3: S = decodeInstruction(DecoderTableAeon24, MI, Word, Address, this, STI); break;
  default: S = decodeInstruction(DecoderTableAeon32, MI, Word, Address, this, STI); break;
  }
  if (S != MCDisassembler::Fail && aeonRejectedByRule(MI.getOpcode(), Word))
    S = MCDisassembler::Fail;
  Size = S == MCDisassembler::Fail ? 1 : Len;
  return S;
}
