//===----------------------------------------------------------------------===//
//
// Part of the LLVM Project, under the Apache License v2.0 with LLVM Exceptions.
// See https://llvm.org/LICENSE.txt for license information.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

#include "AeonMCInstLower.h"
#include "Aeon.h"
#include "llvm/CodeGen/AsmPrinter.h"
#include "llvm/CodeGen/MachineBasicBlock.h"
#include "llvm/CodeGen/MachineInstr.h"
#include "llvm/MC/MCContext.h"
#include "llvm/Support/ErrorHandling.h"

using namespace llvm;

MCOperand AeonMCInstLower::lowerOperand(const MachineOperand &MO) const {
  const MCExpr *E = nullptr;
  switch (MO.getType()) {
  case MachineOperand::MO_Register:
    return MCOperand::createReg(MO.getReg());
  case MachineOperand::MO_Immediate:
    return MCOperand::createImm(MO.getImm());
  case MachineOperand::MO_MachineBasicBlock:
    return MCOperand::createExpr(MCSymbolRefExpr::create(MO.getMBB()->getSymbol(), Ctx));
  case MachineOperand::MO_GlobalAddress:
    E = MCSymbolRefExpr::create(Printer.getSymbol(MO.getGlobal()), Ctx);
    break;
  case MachineOperand::MO_ExternalSymbol:
    E = MCSymbolRefExpr::create(Printer.GetExternalSymbolSymbol(MO.getSymbolName()), Ctx);
    break;
  default:
    aeonFatal("AEON: unsupported operand kind in machine instruction (jump table, constant pool or block address)");
  }
  if (MO.getOffset())
    E = MCBinaryExpr::createAdd(E, MCConstantExpr::create(MO.getOffset(), Ctx), Ctx);
  switch (MO.getTargetFlags()) {
  case AeonII::MO_NO_FLAG: break;
  case AeonII::MO_HI: E = MCSpecifierExpr::create(E, AEON_UHI, Ctx); break; // _hi(): carry adjusted (reloc 149)
  case AeonII::MO_LO: E = MCSpecifierExpr::create(E, AEON_LO, Ctx); break;
  default: llvm_unreachable("AEON: unknown target flag");
  }
  return MCOperand::createExpr(E);
}

void AeonMCInstLower::lower(const MachineInstr *MI, MCInst &Out) const {
  Out.setOpcode(MI->getOpcode());
  for (const MachineOperand &MO : MI->operands()) {
    if (MO.isReg() && MO.isImplicit())
      continue;
    if (MO.isRegMask())
      continue;
    Out.addOperand(lowerOperand(MO));
  }
}
