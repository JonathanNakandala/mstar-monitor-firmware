//===----------------------------------------------------------------------===//
//
// Part of the LLVM Project, under the Apache License v2.0 with LLVM Exceptions.
// See https://llvm.org/LICENSE.txt for license information.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

#ifndef AEON_MCINSTLOWER_H
#define AEON_MCINSTLOWER_H

#include "llvm/MC/MCExpr.h"
#include "llvm/MC/MCInst.h"

namespace llvm {
class AsmPrinter;
class MCContext;
class MachineInstr;
class MachineOperand;

class AeonMCInstLower {
  MCContext &Ctx;
  AsmPrinter &Printer;

public:
  AeonMCInstLower(MCContext &C, AsmPrinter &P) : Ctx(C), Printer(P) {}
  // Operands of the machine instruction (implicit register operands and the call regmask dropped).
  MCOperand lowerOperand(const MachineOperand &MO) const;
  void lower(const MachineInstr *MI, MCInst &Out) const;
};
} // namespace llvm

#endif
