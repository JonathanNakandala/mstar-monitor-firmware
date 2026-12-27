//===----------------------------------------------------------------------===//
//
// Part of the LLVM Project, under the Apache License v2.0 with LLVM Exceptions.
// See https://llvm.org/LICENSE.txt for license information.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// AEON R2 MC layer: declarations shared by the encoder, backend, printer, disassembler and parser.
#pragma once
#include "llvm/ADT/StringSet.h"
#include <functional>
#include "llvm/MC/MCAsmBackend.h"
#include "llvm/MC/MCAsmInfo.h"
#include "llvm/MC/MCAsmInfoELF.h"
#include "llvm/MC/MCCodeEmitter.h"
#include "llvm/MC/MCDisassembler/MCDisassembler.h"
#include "llvm/MC/MCExpr.h"
#include "llvm/MC/MCFixup.h"
#include "llvm/MC/MCInst.h"
#include "llvm/MC/MCInstPrinter.h"
#include "llvm/MC/MCInstrInfo.h"
#include "llvm/MC/MCRegisterInfo.h"
#include "llvm/MC/MCSubtargetInfo.h"
#include "llvm/MC/MCTargetOptions.h"

#define GET_REGINFO_ENUM
#include "AeonGenRegisterInfo.inc"
#define GET_INSTRINFO_ENUM
#include "AeonGenInstrInfo.inc"

namespace llvm {

// Byte order, the three modes of the original assembler: -EB = instructions and data big endian; -EL -EBinst = the
// stock convention (instruction words most significant byte first, data little endian), the default; -EL = both
// little endian (instruction bytes reversed).
struct AeonByteOrder {
  bool InsnLE = false;
  bool DataLE = true;
};
AeonByteOrder &aeonByteOrder();
// Address of the start of the (single) section: constant branch targets are absolute addresses (-aeon-addr).
uint64_t &aeonSectionBase();

// Instruction length from the first byte, from the generated table (0 = not an instruction start).
unsigned aeonInsnLength(uint8_t FirstByte);

// Fixup descriptors, one per distinct operand field shape (generated); the fixup kind is FirstTargetFixupKind + index.
struct FixupDesc {
  unsigned Len, LowBit, Width, Signed, PCRel, Shift;
};
const FixupDesc &aeonFixupDesc(unsigned Kind);
unsigned aeonNumFixups();
int aeonFixupIndex(unsigned Opcode, unsigned OpNo); // the fixup kind index (site); -1: no (contiguous) field
// Relaxation: a pseudo branch (l.X, b.bf) resolved to its bn form carries this marker as an extra last operand; the backend
// widens it to the bg form when the target is out of range, as the original assembler does.
constexpr int64_t AEON_RELAXABLE_MARK = 0x5e1a;   // l.X: bt, bn, bg, then the compare + bf macro
constexpr int64_t AEON_RELAXABLE_MARK_B = 0x5e1b; // b.X: bt, bn, bg only (no macro behind a b.X compare-and-branch)
unsigned aeonRelaxedOpcode(unsigned Opcode); // the wide form of a narrow branch, 0 = none
// The macro (compare + bf) a bg compare-and-branch becomes beyond its reach. MCInst operands: 0 opcode of the bn.sf form,
// 1 wide flag (0: bn.bf, 1: bg.bf), 2 target expression, 3.. operands of the sf form.
unsigned aeonMacroOpcode();
unsigned aeonMacroSf(unsigned BgOpcode); // the bn.sf form of a bg compare-and-branch, 0 = none
unsigned aeonBnBf();
unsigned aeonBgBf();
uint32_t aeonFixupRegMask(unsigned Site);
unsigned aeonRelocType(unsigned Site, unsigned Spec); // ELF relocation type; Spec 0 none, 1 hi, 2 lo, 3 _hi; 0 = refused
// Byte index inside the instruction of the first byte the field touches (the relocation offset).
inline unsigned aeonFixupByte(const FixupDesc &D) { return D.Len - 1 - (D.LowBit + D.Width - 1) / 8; }

// hi(x) / lo(x) operators (also spelled _hi/_lo by the compiler): an MCSpecifierExpr around the operand expression,
// folded by AeonMCAsmInfo::evaluateAsRelocatableImpl when the operand is absolute, else carried to the relocation.
// AEON_ABSOLUTE has no spelling: the parser puts it around a constant that was written with an absolute symbol, so that a
// branch target written that way stays an address (a relocation) and is not read as a number.
enum AeonSpecifier : uint16_t { AEON_HI = MCSymbolRefExpr::FirstTargetSpecifier, AEON_LO, AEON_UHI, AEON_ABSOLUTE }; // AEON_UHI: _hi()

// Whether the source text of an expression names a symbol with an absolute value (`.set`, `.equ`, `=`).
bool aeonNamesAbsoluteSymbol(const MCContext &Ctx, StringRef Text);

// Source location of an instruction's fixup expression (MCFixup carries none in LLVM 23): set by the encoder, read by
// the backend to report range errors on the right line.
void aeonNoteFixupLoc(const MCExpr *E, SMLoc L);
SMLoc aeonFixupLoc(const MCExpr *E);

// Instruction policy (tier, ban, original option gate), from the generated table and the command line.
struct AeonPolicyRow {
  unsigned Opcode;
  const char *Mnemonic;
  unsigned Length;
  const char *Group;
  unsigned CoreTier;
  unsigned BoardTier[4];
  const char *Ban;
  const char *Gate;
  const char *GateStatus;
  const char *NonZeroField;
  bool Common; // found in every firmware image of the census
};
struct AeonPolicy {
  unsigned Limit = 0;              // 0 = T0 only (default); 1..3 = T1..T3
  std::string Board;               // -aeon-board (required for assembling; its tier column is used when it has one, else the core tier)
  StringSet<> Gates;               // original -m options given (the base -maeonR2 is implied)
  StringSet<> AllowBanned;         // -aeon-allow-banned=<mnemonic>
  bool NoPolicy = false;           // test harness only: admit every form (original differential sweeps)
  bool GatesOnly = false;          // test harness only: apply the original option gate, not tier or ban
  std::vector<std::string> Admitted; // unconfirmed forms that were admitted ("mnemonic Tn")
};
AeonPolicy &aeonPolicy();
// The refusals name the options of llc and llvm-mc unless clang asks for its own spelling (-maeon-allow-unconfirmed=).
void aeonUseClangOptionNames();
const AeonPolicyRow *aeonPolicyRow(unsigned Opcode);
// Board ids accepted by -aeon-board (compiler/targets/boards), and the sentence naming them for error messages.
bool aeonBoardKnown(StringRef Id);
std::string aeonBoardList();
unsigned aeonTierOf(const AeonPolicyRow &R, const AeonPolicy &P);
// Empty when admitted, else the error text (mnemonic, tier, ban reason, the flag value that would admit it).
std::string aeonPolicyCheck(unsigned Opcode, AeonPolicy &P);
// Decoder rule: the form is rejected when the named field is zero (bg.lbs).
bool aeonRejectedByRule(unsigned Opcode, uint64_t Word);

class AeonMCAsmInfo : public MCAsmInfoELF {
public:
  explicit AeonMCAsmInfo(const MCTargetOptions &O);
  void printSpecifierExpr(raw_ostream &OS, const MCSpecifierExpr &E) const override;
  bool evaluateAsRelocatableImpl(const MCSpecifierExpr &E, MCValue &Res, const MCAssembler *Asm) const override;
};

MCInstrInfo *createAeonMCInstrInfo();
MCRegisterInfo *createAeonMCRegisterInfo();
MCSubtargetInfo *createAeonMCSubtargetInfo(const Triple &TT);

class AeonMCCodeEmitter : public MCCodeEmitter {
  const MCInstrInfo &MCII;
  const MCRegisterInfo &MRI;
  MCContext &Ctx;

public:
  AeonMCCodeEmitter(const MCInstrInfo &II, const MCRegisterInfo &RI, MCContext &C) : MCII(II), MRI(RI), Ctx(C) {}
  void encodeInstruction(const MCInst &MI, SmallVectorImpl<char> &CB, SmallVectorImpl<MCFixup> &Fixups,
                         const MCSubtargetInfo &STI) const override;
  uint64_t getBinaryCodeForInstr(const MCInst &MI, SmallVectorImpl<MCFixup> &Fixups,
                                 const MCSubtargetInfo &STI) const;
  uint32_t getOperandBitOffset(const MCInst &MI, unsigned OpNum, const MCSubtargetInfo &STI) const;
  uint64_t getMachineOpValue(const MCInst &MI, const MCOperand &MO, SmallVectorImpl<MCFixup> &Fixups,
                             const MCSubtargetInfo &STI) const;
  uint64_t getImmOpValue(const MCInst &MI, unsigned OpNo, SmallVectorImpl<MCFixup> &Fixups,
                         const MCSubtargetInfo &STI) const;
  uint64_t getImmOpValueS0(const MCInst &MI, unsigned OpNo, SmallVectorImpl<MCFixup> &F, const MCSubtargetInfo &S) const;
  uint64_t getImmOpValueS1(const MCInst &MI, unsigned OpNo, SmallVectorImpl<MCFixup> &F, const MCSubtargetInfo &S) const;
  uint64_t getImmOpValueS2(const MCInst &MI, unsigned OpNo, SmallVectorImpl<MCFixup> &F, const MCSubtargetInfo &S) const;
  uint64_t getImmOpValueS3(const MCInst &MI, unsigned OpNo, SmallVectorImpl<MCFixup> &F, const MCSubtargetInfo &S) const;
  uint64_t getTargetOpValue(const MCInst &MI, unsigned OpNo, SmallVectorImpl<MCFixup> &Fixups,
                            const MCSubtargetInfo &STI) const;
private:
  uint64_t scaled(const MCInst &MI, unsigned OpNo, SmallVectorImpl<MCFixup> &F, const MCSubtargetInfo &S,
                  unsigned Shift) const;
};

class AeonInstPrinter : public MCInstPrinter {
  uint64_t CurAddress = 0;

public:
  using MCInstPrinter::MCInstPrinter;
  void printInst(const MCInst *MI, uint64_t Address, StringRef Annot, const MCSubtargetInfo &STI,
                 raw_ostream &O) override;
  void printRegName(raw_ostream &OS, MCRegister Reg) override;
  void printInstruction(const MCInst *MI, uint64_t Address, const MCSubtargetInfo &STI, raw_ostream &O);
  bool printAliasInstr(const MCInst *MI, uint64_t Address, const MCSubtargetInfo &STI, raw_ostream &OS);
  std::pair<const char *, uint64_t> getMnemonic(const MCInst &MI) const override;
  static const char *getRegisterName(MCRegister Reg);
  void printOperand(const MCInst *MI, unsigned OpNo, const MCSubtargetInfo &STI, raw_ostream &O);
  void printImm(const MCInst *MI, unsigned OpNo, const MCSubtargetInfo &STI, raw_ostream &O);
  void printTarget(const MCInst *MI, unsigned OpNo, const MCSubtargetInfo &STI, raw_ostream &O);
  void printAcc(const MCInst *MI, unsigned OpNo, const MCSubtargetInfo &STI, raw_ostream &O);
  void printQueue(const MCInst *MI, unsigned OpNo, const MCSubtargetInfo &STI, raw_ostream &O);
};

class AeonDisassembler : public MCDisassembler {
public:
  AeonDisassembler(const MCSubtargetInfo &STI, MCContext &Ctx) : MCDisassembler(STI, Ctx) {}
  DecodeStatus getInstruction(MCInst &MI, uint64_t &Size, ArrayRef<uint8_t> Bytes, uint64_t Address,
                              raw_ostream &CS) const override;
};

class MCAsmParser;
class MCTargetAsmParser;
MCTargetAsmParser *createAeonAsmParser(const MCSubtargetInfo &STI, MCAsmParser &P, const MCInstrInfo &MII);
// `.abi N` sets the ELF header ABI version; the driver installs the hook that reaches the object writer.
std::function<void(unsigned)> &aeonAbiHook();
MCAsmBackend *createAeonAsmBackend(const MCSubtargetInfo &STI, const MCRegisterInfo &MRI, const MCTargetOptions &O);
std::unique_ptr<MCObjectTargetWriter> createAeonELFObjectWriter();

} // namespace llvm
