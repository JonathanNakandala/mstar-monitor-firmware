//===----------------------------------------------------------------------===//
//
// Part of the LLVM Project, under the Apache License v2.0 with LLVM Exceptions.
// See https://llvm.org/LICENSE.txt for license information.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// Descriptor tables, factories and the generated data tables (length, fixup descriptors) of the AEON MC layer.
#include "AeonMC.h"
#include "llvm/ADT/DenseMap.h"
#include "llvm/ADT/StringExtras.h"
#include "llvm/MC/MCContext.h"
#include "llvm/MC/MCSymbol.h"
#include "llvm/MC/MCValue.h"
#include "llvm/TargetParser/Triple.h"

using namespace llvm;

#define GET_INSTRINFO_MC_DESC
#include "AeonGenInstrInfo.inc"
#define GET_REGINFO_MC_DESC
#include "AeonGenRegisterInfo.inc"
#define GET_SUBTARGETINFO_MC_DESC
#include "AeonGenSubtargetInfo.inc"

uint64_t &llvm::aeonSectionBase() {
  static uint64_t B = 0;
  return B;
}

AeonByteOrder &llvm::aeonByteOrder() {
  static AeonByteOrder B;
  return B;
}

AeonMCAsmInfo::AeonMCAsmInfo(const MCTargetOptions &O) : MCAsmInfoELF(O) {
  CommentString = "#";
  HasIdentDirective = false; // the original assembler has no .ident; sections print as .text/.data/.section like any ELF target
  MaxInstLength = 4;
  MinInstAlignment = 1; // instructions are 2, 3 or 4 bytes at any byte address
  IsLittleEndian = aeonByteOrder().DataLE; // data directives; the instruction bytes are the emitter's business
  SupportsDebugInformation = true; // line tables (-gline-tables-only); without -g nothing is emitted
  ExceptionsType = ExceptionHandling::DwarfCFI; // the triple says DwarfCFI (patch 0001); the code generator asserts they agree
  InternalSymbolPrefix = ".L"; // .L labels leave no symbol: relocations refer to the section plus an addend
}

MCInstrInfo *llvm::createAeonMCInstrInfo() {
  auto *X = new MCInstrInfo();
  InitAeonMCInstrInfo(X);
  return X;
}

MCRegisterInfo *llvm::createAeonMCRegisterInfo() {
  auto *X = new MCRegisterInfo();
  InitAeonMCRegisterInfo(X, Aeon::R0); // the return-address register is an ABI fact, not an MC fact
  return X;
}

MCSubtargetInfo *llvm::createAeonMCSubtargetInfo(const Triple &TT) {
  return createAeonMCSubtargetInfoImpl(TT, "generic", /*TuneCPU=*/"generic", /*FS=*/"");
}

static const uint8_t LengthTable[256] = {
#include "AeonGenLength.inc"
};

unsigned llvm::aeonInsnLength(uint8_t FirstByte) { return LengthTable[FirstByte]; }

namespace {
struct FixupMap {
  unsigned Opcode, OpNo, Desc, Reloc[4];
  uint32_t RegMask; // bits of the instruction word that hold register fields (the original assembler's in-place window may overwrite them)
};
#include "AeonGenFixups.inc"
} // namespace

// The fixup kind is the index of the site (opcode, operand index) in kFixupMap.
const FixupDesc &llvm::aeonFixupDesc(unsigned Site) { return kFixupDescs[kFixupMap[Site].Desc]; }
unsigned llvm::aeonNumFixups() { return sizeof(kFixupMap) / sizeof(kFixupMap[0]); }
#include "AeonGenRelax.inc"
unsigned llvm::aeonMacroOpcode() { return Aeon::AEON_LMACRO; }
unsigned llvm::aeonBnBf() { return Aeon::BN_BF; }
unsigned llvm::aeonBgBf() { return Aeon::BG_BF; }
unsigned llvm::aeonMacroSf(unsigned Opcode) {
  for (const auto &R : kMacroSf)
    if (R[0] == Opcode)
      return R[1];
  return 0;
}
unsigned llvm::aeonRelaxedOpcode(unsigned Opcode) {
  for (const auto &R : kRelax)
    if (R[0] == Opcode)
      return R[1];
  return 0;
}

uint32_t llvm::aeonFixupRegMask(unsigned Site) { return kFixupMap[Site].RegMask; }
unsigned llvm::aeonRelocType(unsigned Site, unsigned Spec) { return kFixupMap[Site].Reloc[Spec]; }

int llvm::aeonFixupIndex(unsigned Opcode, unsigned OpNo) {
  for (unsigned I = 0; I != aeonNumFixups(); ++I)
    if (kFixupMap[I].Opcode == Opcode && kFixupMap[I].OpNo == OpNo)
      return static_cast<int>(I);
  return -1;
}

std::function<void(unsigned)> &llvm::aeonAbiHook() {
  static std::function<void(unsigned)> H;
  return H;
}

// The generic parser puts the value of an earlier `.set x, 0x2bb96d` in the place of `x`, so the expression alone looks like
// a number: the names have to be read from the source text.
bool llvm::aeonNamesAbsoluteSymbol(const MCContext &Ctx, StringRef Text) {
  auto InName = [](char C) { return isAlnum(C) || C == '_' || C == '.' || C == '$'; };
  while (!Text.empty()) {
    StringRef Word = Text.take_while(InName);
    Text = Text.drop_front(std::max<size_t>(Word.size(), 1));
    if (Word.empty() || isDigit(Word[0]))
      continue;
    if (MCSymbol *S = Ctx.lookupSymbol(Word); S && S->isVariable())
      return true;
  }
  return false;
}

void AeonMCAsmInfo::printSpecifierExpr(raw_ostream &OS, const MCSpecifierExpr &E) const {
  if (E.getSpecifier() == AEON_ABSOLUTE)
    return printExpr(OS, *E.getSubExpr());
  OS << (E.getSpecifier() == AEON_HI ? "hi(" : E.getSpecifier() == AEON_UHI ? "_hi(" : "lo(");
  printExpr(OS, *E.getSubExpr());
  OS << ")";
}

bool AeonMCAsmInfo::evaluateAsRelocatableImpl(const MCSpecifierExpr &E, MCValue &Res, const MCAssembler *Asm) const {
  if (!E.getSubExpr()->evaluateAsRelocatable(Res, Asm))
    return false;
  if (E.getSpecifier() == AEON_ABSOLUTE)
    return true; // a mark only, the value stays
  if (!Res.getAddSym() && !Res.getSubSym()) { // absolute: fold now (hi = bits 31..16, lo = bits 15..0)
    uint32_t V = static_cast<uint32_t>(Res.getConstant());
    Res = MCValue::get(E.getSpecifier() == AEON_LO ? (V & 0xffff) : (V >> 16));
    return true;
  }
  Res.setSpecifier(E.getSpecifier());
  return true;
}

static DenseMap<const MCExpr *, SMLoc> &fixupLocs() {
  static DenseMap<const MCExpr *, SMLoc> M;
  return M;
}
void llvm::aeonNoteFixupLoc(const MCExpr *E, SMLoc L) { fixupLocs()[E] = L; }
SMLoc llvm::aeonFixupLoc(const MCExpr *E) {
  auto It = fixupLocs().find(E);
  return It == fixupLocs().end() ? SMLoc() : It->second;
}
