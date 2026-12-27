//===----------------------------------------------------------------------===//
//
// Part of the LLVM Project, under the Apache License v2.0 with LLVM Exceptions.
// See https://llvm.org/LICENSE.txt for license information.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// Pseudo mnemonics b.* and l.* (original assembler size selection), resolved before the generated matcher runs.
#pragma once
#include "AeonOperand.h"
#include "llvm/MC/MCParser/MCTargetAsmParser.h"
#include <functional>

namespace llvm {
bool aeonIsPseudo(StringRef Name);
// Pick the real form: tries the candidates in size order with the generated matcher (`Match`), rewriting operand 0.
bool aeonResolvePseudo(MCTargetAsmParser &P, OperandVector &Ops, MCInst &Inst, SMLoc Loc,
                       std::string &Why,
                       const std::function<bool(OperandVector &, MCInst &, uint64_t &)> &Match);
} // namespace llvm
