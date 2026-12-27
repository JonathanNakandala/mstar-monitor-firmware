//===----------------------------------------------------------------------===//
//
// Part of the LLVM Project, under the Apache License v2.0 with LLVM Exceptions.
// See https://llvm.org/LICENSE.txt for license information.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// Fixups, relaxation hooks and nop padding of the AEON backend, plus the ELF relocation mapping.
//
// Behaviour of the original assembler, reproduced here:
//  * a pc-relative field holds `target - instruction start` and the fixup offset is the first byte the field touches;
//    the encoder adds that byte index to the expression, so the relocation addend is `symbol + byte index` and the
//    assembler's own value `S + A - P` (P = relocation offset) equals `target - instruction start`;
//  * a branch to a symbol keeps its relocation even when the symbol is defined in the same section (the linker may
//    relax), with the in-place value filled; undefined or other-section symbols leave 0 in place;
//  * a number as a pc-relative target is an offset from the start of the section and is resolved here. A symbol with an
//    absolute value (`.set x, 0x2bb96d`) is an address: only the linker knows where the instruction lands, so it gets a
//    relocation with no symbol and the address in the addend;
//  * a weak symbol, or a global one in a COMDAT group, is treated as if it were undefined, whatever its section: the linker
//    may take another file's definition. The relocation names the symbol, the branch has its wide form;
//  * a symbolic immediate leaves 0 in place and a relocation, except the plain absolute relocation types (kInPlaceTypes,
//    measured on every form with `sym+5`, `lab+3`): there the constant addend is also encoded in the field, masked
//    to the field width and shifted like a value (no range check).
#include "AeonMC.h"
#include "llvm/BinaryFormat/ELF.h"
#include "llvm/MC/MCAssembler.h"
#include "llvm/MC/MCContext.h"
#include "llvm/MC/MCExpr.h"
#include "llvm/MC/MCELFObjectWriter.h"
#include "llvm/MC/MCSectionELF.h"
#include "llvm/MC/MCSymbol.h"
#include "llvm/MC/MCSymbolELF.h"
#include "llvm/MC/MCValue.h"

using namespace llvm;

namespace {
constexpr uint16_t kEMachineAeon = 0x8466; // measured on the original objects (e_machine 33894)
// In-place addends the original assembler writes (hi/lo types and pc-relative types
// write none):
//  * type 47 / 48: the addend overwrites a 16 / 8 bit window at the relocation offset, whatever the operand layout (this is
//    also why those words have a zeroed register field; we keep the register bits as written);
//  * types 128, 133, 138, 143: the addend, scaled like a value, goes into the operand field, but only against a defined
//    symbol (a label); an undefined symbol leaves 0.
bool windowType(unsigned T) { return T == 47 || T == 48; }
bool fieldType(unsigned T) { return T == 128 || T == 133 || T == 138 || T == 143; }

// Whether the expression is written with a symbol, not with numbers alone (an absolute symbol folds to a constant).
bool namesSymbol(const MCExpr &E) {
  if (auto *B = dyn_cast<MCBinaryExpr>(&E))
    return namesSymbol(*B->getLHS()) || namesSymbol(*B->getRHS());
  if (auto *U = dyn_cast<MCUnaryExpr>(&E))
    return namesSymbol(*U->getSubExpr());
  if (auto *S = dyn_cast<MCSpecifierExpr>(&E))
    return S->getSpecifier() == AEON_ABSOLUTE || namesSymbol(*S->getSubExpr());
  return isa<MCSymbolRefExpr>(E);
}

// Whether the linker may use another file's definition in place of this one: a weak symbol, or a global one in a COMDAT group
// (the whole group may be dropped). An alias counts by its own binding, not by that of the symbol it stands for.
bool replaceable(const MCSymbol &S) {
  unsigned Binding = static_cast<const MCSymbolELF &>(S).getBinding();
  if (Binding == ELF::STB_GLOBAL)
    return S.isInSection() && static_cast<const MCSectionELF &>(S.getSection()).getGroup();
  return Binding != ELF::STB_LOCAL;
}

class AeonAsmBackend : public MCAsmBackend {
public:
  AeonAsmBackend() : MCAsmBackend(aeonByteOrder().DataLE ? endianness::little : endianness::big) {}

  std::unique_ptr<MCObjectTargetWriter> createObjectTargetWriter() const override {
    return createAeonELFObjectWriter();
  }

  MCFixupKindInfo getFixupKindInfo(MCFixupKind Kind) const override {
    if (Kind < FirstTargetFixupKind)
      return MCAsmBackend::getFixupKindInfo(Kind);
    static std::vector<std::string> Names;
    if (Names.empty())
      for (unsigned I = 0; I != aeonNumFixups(); ++I)
        Names.push_back("fixup_aeon_" + std::to_string(I));
    // No size: only -show-encoding asks for it, and it counts bits from the wrong end for instructions that are stored
    // most significant byte first in a little endian object. It then prints the bytes and lists the fixups below them.
    return {Names[Kind - FirstTargetFixupKind].c_str(), 0, 0, 0u};
  }

  std::optional<bool> evaluateFixup(const MCFragment &F, MCFixup &Fixup, MCValue &Target, uint64_t &Value) override {
    if (Fixup.getKind() < FirstTargetFixupKind)
      return std::nullopt;
    const FixupDesc &D = aeonFixupDesc(Fixup.getKind() - FirstTargetFixupKind);
    if (!Fixup.getValue()->evaluateAsRelocatable(Target, Asm))
      return std::nullopt;
    Value = static_cast<uint64_t>(Target.getConstant());
    const MCSymbol *S = Target.getAddSym();
    if (!D.PCRel) {
      if (Target.getSpecifier() == AEON_LO && !S)
        Value &= 0xffff;
      return S ? false : true; // symbolic immediates always stay relocations with 0 in place
    }
    uint64_t P = Asm->getFragmentOffset(F) + Fixup.getOffset();
    if (!S) {
      if (namesSymbol(*Fixup.getValue()))
        return false; // an absolute address: relocation, no symbol
      Value -= P + aeonSectionBase();
      return true;
    }
    if (Target.getSubSym())
      return std::nullopt;
    if (sameSection(F, Target))
      Value += Asm->getSymbolOffset(*S) - P; // in-place value, the relocation stays
    return false;
  }

  bool mayNeedRelaxation(unsigned Opcode, ArrayRef<MCOperand> Ops, const MCSubtargetInfo &) const override {
    if (Opcode == aeonMacroOpcode())
      return Ops.size() > 1 && Ops[1].getImm() == 0; // compare + bn.bf: bg.bf when out of reach
    return !Ops.empty() && Ops.back().isImm() &&
           (Ops.back().getImm() == AEON_RELAXABLE_MARK || Ops.back().getImm() == AEON_RELAXABLE_MARK_B) &&
           aeonRelaxedOpcode(Opcode) &&
           (Ops.back().getImm() == AEON_RELAXABLE_MARK || aeonRelaxedOpcode(Opcode) != aeonMacroOpcode());
  }

  bool fixupNeedsRelaxationAdvanced(const MCFragment &F, const MCFixup &Fixup, const MCValue &Target, uint64_t Value,
                                    bool) const override {
    if (Fixup.getKind() < FirstTargetFixupKind)
      return false;
    const FixupDesc &D = aeonFixupDesc(Fixup.getKind() - FirstTargetFixupKind);
    unsigned Op = F.getInst().getOpcode();
    if (!D.PCRel || !(aeonRelaxedOpcode(Op) || (Op == aeonMacroOpcode() && F.getInst().getOperand(1).getImm() == 0)))
      return false;
    if (Target.getAddSym() ? !sameSection(F, Target) : namesSymbol(*Fixup.getValue()))
      return true; // undefined, another section or an absolute symbol: the wide form
    int64_t V = static_cast<int64_t>(Value);
    // the original assembler widens a forward branch when the displacement plus the growth of this step would leave the
    // field: bt to bn, bn to bg and bn.bf to bg.bf grow by 1 byte, a bg compare-and-branch to the macro by 2
    int64_t Growth = Op != aeonMacroOpcode() && aeonRelaxedOpcode(Op) == aeonMacroOpcode() ? 2 : 1;
    return V < -(int64_t(1) << (D.Width - 1)) || V + Growth > (int64_t(1) << (D.Width - 1)) - 1;
  }

  void relaxInstruction(MCInst &Inst, const MCSubtargetInfo &) const override {
    unsigned Op = Inst.getOpcode(), To = aeonRelaxedOpcode(Op);
    if (Op == aeonMacroOpcode()) { // bn.bf to bg.bf inside the macro
      Inst.getOperand(1).setImm(1);
    } else if (To == aeonMacroOpcode()) { // bg compare-and-branch: out of reach, the macro (compare, then bf)
      MCInst M;
      M.setOpcode(To);
      M.setLoc(Inst.getLoc());
      unsigned N = Inst.getNumOperands(); // operands..., target, relax marker
      M.addOperand(MCOperand::createImm(aeonMacroSf(Op)));
      M.addOperand(MCOperand::createImm(0));
      M.addOperand(Inst.getOperand(N - 2));
      for (unsigned I = 0; I + 2 < N; ++I)
        M.addOperand(Inst.getOperand(I));
      Inst = M;
    } else {
      Inst.setOpcode(To);
    }
  }

  bool sameSection(const MCFragment &F, const MCValue &T) const {
    const MCSymbol *S = T.getAddSym();
    return S && !T.getSubSym() && S->isDefined() && !S->isAbsolute() && &S->getSection() == F.getParent() && !replaceable(*S);
  }

  void applyFixup(const MCFragment &F, const MCFixup &Fixup, const MCValue &Target, uint8_t *Data, uint64_t Value,
                  bool IsResolved) override {
    uint64_t Computed = Value; // evaluateFixup's value: kept for the in-place field, the relocation code may zero Value
    // The original object never relocates against a defined symbol, global ones included: section symbol plus offset.
    // Except a replaceable one: with the section in its place the linker could only use this file's definition.
    // Except `symbol + addend` in a mergeable section, which keeps the symbol (as GNU as does): the linker looks up the
    // piece a section offset points into, and an addend that leaves the symbol's piece names other data or none at all.
    MCValue Rel = Target;
    if (const MCSymbol *S = Target.getAddSym(); S && S->isDefined() && !S->isAbsolute() && !Target.getSubSym() &&
                                                 !replaceable(*S) && S->getSection().getBeginSymbol() &&
                                                 !(Target.getConstant() &&
                                                   static_cast<const MCSectionELF &>(S->getSection()).getFlags() & ELF::SHF_MERGE))
      Rel = MCValue::get(S->getSection().getBeginSymbol(), nullptr, Target.getConstant() + Asm->getSymbolOffset(*S),
                         Target.getSpecifier());
    maybeAddReloc(F, Fixup, Rel, Value, IsResolved);
    if (Fixup.getKind() == FK_Data_4 && Rel.getAddSym()) { // measured: a data word keeps its relocation addend in place too
      uint32_t A = static_cast<uint32_t>(Rel.getConstant());
      for (unsigned I = 0; I != 4; ++I)
        Data[I] = (A >> (8 * (aeonByteOrder().DataLE ? I : 3 - I))) & 0xff;
      return;
    }
    if (Fixup.getKind() < FirstTargetFixupKind) {
      // a data value resolved here: a difference of labels, as the DWARF unit lengths are
      if (IsResolved) {
        unsigned N = getFixupKindInfo(Fixup.getKind()).TargetSize / 8;
        for (unsigned I = 0; I != N; ++I)
          Data[I] = (Computed >> (8 * (aeonByteOrder().DataLE ? I : N - 1 - I))) & 0xff;
      }
      return;
    }
    const FixupDesc &D = aeonFixupDesc(Fixup.getKind() - FirstTargetFixupKind);
    bool Symbolic = Target.getAddSym() != nullptr;
    unsigned Spec = Target.getSpecifier() == AEON_HI ? 1 : Target.getSpecifier() == AEON_LO ? 2 : Target.getSpecifier() == AEON_UHI ? 3 : 0;
    unsigned Site = Fixup.getKind() - FirstTargetFixupKind, Ty = aeonRelocType(Site, Spec);
    bool LEi = aeonByteOrder().InsnLE;
    if (!D.PCRel && Symbolic && windowType(Ty)) {
      uint8_t *Insn = Data - aeonFixupByte(D);
      unsigned N = Ty == 47 ? 2 : 1, Off = aeonFixupByte(D);
      auto word = [&] {
        uint32_t W = 0;
        for (unsigned I = 0; I != D.Len; ++I)
          W |= uint32_t(Insn[I]) << (8 * (LEi ? I : D.Len - 1 - I));
        return W;
      };
      uint32_t Old = word(), Keep = 0;
      int64_t A = Rel.getConstant();
      for (unsigned I = 0; I != N; ++I) {
        unsigned Sh = 8 * (N - 1 - I); // the window is big endian
        Insn[Off + I] = (A >> (LEi ? 8 * I : Sh)) & 0xff;
        Keep |= 0xffu << (8 * (LEi ? Off + I : D.Len - 1 - (Off + I)));
      }
      Keep &= aeonFixupRegMask(Site); // register bits stay as written
      uint32_t W = (word() & ~Keep) | (Old & Keep);
      for (unsigned I = 0; I != D.Len; ++I)
        Insn[I] = (W >> (8 * (LEi ? I : D.Len - 1 - I))) & 0xff;
      return;
    }
    bool InPlace = !D.PCRel && Symbolic && fieldType(Ty) && Target.getAddSym()->isDefined() && !replaceable(*Target.getAddSym());
    if (!IsResolved && !InPlace && !(D.PCRel && sameSection(F, Target)))
      return; // 0 in place, the relocation carries the value
    int64_t V = static_cast<int64_t>(Computed);
    if (InPlace) {
      V = (Rel.getConstant() >> D.Shift) & ((int64_t(1) << D.Width) - 1);
    } else {
      if (!D.PCRel && !Symbolic && (Target.getSpecifier() == AEON_HI || Target.getSpecifier() == AEON_UHI))
        V = (V >> 16) & 0xffff;
      if (!D.PCRel && D.Shift) { // a word or halfword offset, known only now (a `.equ` further down): the field holds units
        if (V & ((int64_t(1) << D.Shift) - 1)) {
          getContext().reportError(aeonFixupLoc(Fixup.getValue()), "offset " + Twine(V) + " is not a multiple of " + Twine(1 << D.Shift));
          return;
        }
        V >>= D.Shift;
      }
      int64_t Lo = D.Signed ? -(int64_t(1) << (D.Width - 1)) : 0;
      int64_t Hi = D.Signed ? (int64_t(1) << (D.Width - 1)) - 1 : (int64_t(1) << D.Width) - 1;
      if (!D.PCRel && !D.Signed && V < 0)
        V &= (int64_t(1) << D.Width) - 1;
      if (V < Lo || V > Hi) {
        getContext().reportError(aeonFixupLoc(Fixup.getValue()), "fixup value " + Twine(V) + " does not fit a " + Twine(D.Width) + "-bit field");
        return;
      }
    }
    uint8_t *Insn = Data - aeonFixupByte(D); // Fixup.getOffset() is relative to the fragment, not the instruction
    bool LE = aeonByteOrder().InsnLE;
    uint32_t W = 0;
    for (unsigned I = 0; I != D.Len; ++I)
      W |= uint32_t(Insn[I]) << (8 * (LE ? I : D.Len - 1 - I));
    uint64_t Mask = ((uint64_t(1) << D.Width) - 1) << D.LowBit;
    W = (W & ~uint32_t(Mask)) | ((uint64_t(V) << D.LowBit) & Mask);
    for (unsigned I = 0; I != D.Len; ++I)
      Insn[I] = (W >> (8 * (LE ? I : D.Len - 1 - I))) & 0xff;
  }

  bool writeNopData(raw_ostream &OS, uint64_t Count, const MCSubtargetInfo *) const override {
    // bt.nop is the 2 byte form 0x8000 (pattern 10000000000GGGG1 is bt.nop, ...0 is bt.trap): padding is built from
    // bn.nop (3 bytes, 0x000004 as the original assembler encodes `bn.nop 4`... ) only when the original assembler pads so; zero bytes else.
    for (uint64_t I = 0; I != Count; ++I)
      OS << '\0';
    return true;
  }
};

class AeonELFWriter : public MCELFObjectTargetWriter {
public:
  AeonELFWriter() : MCELFObjectTargetWriter(false, ELF::ELFOSABI_NONE, kEMachineAeon, true) {}
  unsigned getRelocType(const MCFixup &Fixup, const MCValue &Target, bool IsPCRel) const override;
};
} // namespace

constexpr unsigned R_AEON_32 = 1; // data word relocation, measured on original objects

unsigned AeonELFWriter::getRelocType(const MCFixup &Fixup, const MCValue &Target, bool IsPCRel) const {
  if (Fixup.getKind() == FK_Data_4)
    return R_AEON_32;
  unsigned Spec = Target.getSpecifier() == AEON_HI ? 1 : Target.getSpecifier() == AEON_LO ? 2 : Target.getSpecifier() == AEON_UHI ? 3 : 0;
  return aeonRelocType(Fixup.getKind() - FirstTargetFixupKind, Spec);
}

std::unique_ptr<MCObjectTargetWriter> llvm::createAeonELFObjectWriter() { return std::make_unique<AeonELFWriter>(); }

MCAsmBackend *llvm::createAeonAsmBackend(const MCSubtargetInfo &, const MCRegisterInfo &, const MCTargetOptions &) {
  return new AeonAsmBackend();
}
