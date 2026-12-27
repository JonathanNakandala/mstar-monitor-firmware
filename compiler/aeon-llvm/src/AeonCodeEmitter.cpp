//===----------------------------------------------------------------------===//
//
// Part of the LLVM Project, under the Apache License v2.0 with LLVM Exceptions.
// See https://llvm.org/LICENSE.txt for license information.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// Encoder: the generated getBinaryCodeForInstr gives the instruction word with bit n = Inst{n}; encodeInstruction
// writes it as `getSize()` bytes, most significant first (original -EB / -EBinst) or reversed (original -EL alone).
// Symbolic operands are encoded as 0 plus a fixup whose kind is the generated field descriptor of that operand; the
// fixup offset is the first byte the field touches (the original relocation offset).
#include "AeonMC.h"
#include "llvm/MC/MCContext.h"
#include "llvm/MC/MCExpr.h"
#include "llvm/MC/MCInstrDesc.h"
#include "llvm/Support/Casting.h"

using namespace llvm;

uint64_t AeonMCCodeEmitter::getMachineOpValue(const MCInst &MI, const MCOperand &MO,
                                              SmallVectorImpl<MCFixup> &Fixups,
                                              const MCSubtargetInfo &STI) const {
  if (MO.isReg())
    return MRI.getEncodingValue(MO.getReg());
  if (MO.isImm())
    return static_cast<uint64_t>(MO.getImm());
  llvm_unreachable("expression operands are handled by getImmOpValue / getTargetOpValue");
}

static uint64_t symbolic(const MCInst &MI, unsigned OpNo, const MCExpr *E, SmallVectorImpl<MCFixup> &Fixups,
                         MCContext &Ctx) {
  int Idx = aeonFixupIndex(MI.getOpcode(), OpNo);
  if (Idx < 0) {
    Ctx.reportError(MI.getLoc(), "this operand cannot hold a symbolic value");
    return 0;
  }
  const FixupDesc &D = aeonFixupDesc(Idx);
  unsigned Spec = 0; // the original relocation depends on the operator: none, hi(), lo()
  if (auto *SE = dyn_cast<MCSpecifierExpr>(E)) {
    if (D.PCRel && SE->getSpecifier() != AEON_ABSOLUTE)
      E = SE->getSubExpr(); // a branch target ignores hi()/lo()/_hi()/_lo(), the relocation is the plain one
    else if (!D.PCRel)
      Spec = SE->getSpecifier() == AEON_HI ? 1 : SE->getSpecifier() == AEON_LO ? 2 : 3;
  }
  if (!isa<MCConstantExpr>(E) && !aeonRelocType(Idx, Spec)) {
    Ctx.reportError(MI.getLoc(), "this operand cannot hold a symbolic value (no relocation type)");
    return 0;
  }
  // original: the relocation addend is `symbol + byte index` for a pc-relative field (relative to the instruction start);
  // always a fresh node, so the source location can be keyed on it.
  E = MCBinaryExpr::createAdd(E, MCConstantExpr::create(D.PCRel ? aeonFixupByte(D) : 0, Ctx), Ctx);
  aeonNoteFixupLoc(E, MI.getLoc());
  Fixups.push_back(MCFixup::create(aeonFixupByte(D), E, MCFixupKind(FirstTargetFixupKind + Idx), D.PCRel));
  return 0;
}

uint64_t AeonMCCodeEmitter::scaled(const MCInst &MI, unsigned OpNo, SmallVectorImpl<MCFixup> &F,
                                   const MCSubtargetInfo &S, unsigned Shift) const {
  const MCOperand &MO = MI.getOperand(OpNo);
  if (MO.isExpr())
    return symbolic(MI, OpNo, MO.getExpr(), F, Ctx);
  return getMachineOpValue(MI, MO, F, S) >> Shift;
}

uint64_t AeonMCCodeEmitter::getImmOpValue(const MCInst &MI, unsigned OpNo, SmallVectorImpl<MCFixup> &F,
                                          const MCSubtargetInfo &S) const { return scaled(MI, OpNo, F, S, 0); }
uint64_t AeonMCCodeEmitter::getImmOpValueS0(const MCInst &MI, unsigned OpNo, SmallVectorImpl<MCFixup> &F,
                                            const MCSubtargetInfo &S) const { return scaled(MI, OpNo, F, S, 0); }
uint64_t AeonMCCodeEmitter::getImmOpValueS1(const MCInst &MI, unsigned OpNo, SmallVectorImpl<MCFixup> &F,
                                            const MCSubtargetInfo &S) const { return scaled(MI, OpNo, F, S, 1); }
uint64_t AeonMCCodeEmitter::getImmOpValueS2(const MCInst &MI, unsigned OpNo, SmallVectorImpl<MCFixup> &F,
                                            const MCSubtargetInfo &S) const { return scaled(MI, OpNo, F, S, 2); }
uint64_t AeonMCCodeEmitter::getImmOpValueS3(const MCInst &MI, unsigned OpNo, SmallVectorImpl<MCFixup> &F,
                                            const MCSubtargetInfo &S) const { return scaled(MI, OpNo, F, S, 3); }

uint64_t AeonMCCodeEmitter::getTargetOpValue(const MCInst &MI, unsigned OpNo, SmallVectorImpl<MCFixup> &Fixups,
                                             const MCSubtargetInfo &STI) const {
  const MCOperand &MO = MI.getOperand(OpNo);
  if (MO.isImm()) // a decoded instruction: the operand is the pc-relative offset already
    return static_cast<uint64_t>(MO.getImm());
  return symbolic(MI, OpNo, MO.getExpr(), Fixups, Ctx);
}

void AeonMCCodeEmitter::encodeInstruction(const MCInst &MI, SmallVectorImpl<char> &CB,
                                          SmallVectorImpl<MCFixup> &Fixups, const MCSubtargetInfo &STI) const {
  if (MI.getOpcode() == aeonMacroOpcode()) { // compare, then bf: two instructions in one fragment
    MCInst Sf;
    Sf.setOpcode(static_cast<unsigned>(MI.getOperand(0).getImm()));
    Sf.setLoc(MI.getLoc());
    for (unsigned I = 3; I < MI.getNumOperands(); ++I)
      Sf.addOperand(MI.getOperand(I));
    MCInst Bf;
    Bf.setOpcode(MI.getOperand(1).getImm() ? aeonBgBf() : aeonBnBf());
    Bf.setLoc(MI.getLoc());
    Bf.addOperand(MI.getOperand(2));
    encodeInstruction(Sf, CB, Fixups, STI);
    unsigned At = CB.size();
    SmallVector<MCFixup, 2> Own;
    encodeInstruction(Bf, CB, Own, STI);
    for (const MCFixup &F : Own) // the bf fixup is relative to the bf word
      Fixups.push_back(MCFixup::create(F.getOffset() + At, F.getValue(), F.getKind(), F.isPCRel()));
    return;
  }
  unsigned Size = MCII.get(MI.getOpcode()).getSize(); // 2, 3 or 4, from `let Size` of the instruction class
  uint64_t Bits = getBinaryCodeForInstr(MI, Fixups, STI);
  bool LE = aeonByteOrder().InsnLE;
  for (unsigned I = 0; I != Size; ++I) {
    unsigned Sh = LE ? I : Size - 1 - I;
    CB.push_back(static_cast<char>((Bits >> (8 * Sh)) & 0xff));
  }
}

#include "AeonGenMCCodeEmitter.inc"
