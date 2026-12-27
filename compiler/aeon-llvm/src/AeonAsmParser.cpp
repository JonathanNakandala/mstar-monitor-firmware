//===----------------------------------------------------------------------===//
//
// Part of the LLVM Project, under the Apache License v2.0 with LLVM Exceptions.
// See https://llvm.org/LICENSE.txt for license information.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// Assembler front end: operands are registers (rN, vN), accumulator and queue indices (aN, qN), constants, symbolic
// expressions (with hi/lo, also spelled _hi/_lo) and `off(rA)` memory references. The generated matcher
// (MatchInstructionImpl) picks the instruction; the operand classes of the generated .td reject out-of-range values.
// The pseudo mnemonics b.* and l.* are resolved in AeonPseudo.cpp before matching.
#include "AeonOperand.h"
#include "AeonPseudo.h"
#include "llvm/BinaryFormat/ELF.h"
#include "llvm/MC/MCSectionELF.h"
#include "llvm/MC/MCContext.h"
#include "llvm/MC/MCParser/AsmLexer.h"
#include "llvm/MC/MCParser/MCAsmParser.h"
#include "llvm/MC/MCParser/MCTargetAsmParser.h"
#include "llvm/MC/MCStreamer.h"
#include "llvm/MC/MCExpr.h"
#include "llvm/ADT/bit.h"
#include <algorithm>
#include "llvm/MC/TargetRegistry.h"

using namespace llvm;

namespace {
class AeonAsmParser : public MCTargetAsmParser {
  MCAsmParser &Parser;

public:
  enum { Match_Dummy = FIRST_TARGET_MATCH_RESULT_TY,
#define GET_OPERAND_DIAGNOSTIC_TYPES
#include "AeonGenAsmMatcher.inc"
  };

  // The original object has a section symbol for every section, used or not: mark the one being written to.
  void markSection() {
    if (MCSection *S = Parser.getStreamer().getCurrentSectionOnly())
      if (S->getBeginSymbol())
        S->getBeginSymbol()->setUsedInReloc();
  }
  void onLabelParsed(MCSymbol *) override { markSection(); }

private:
#define GET_ASSEMBLER_HEADER
#include "AeonGenAsmMatcher.inc"

  MCAsmParser &getParser() const { return Parser; }
  bool parseOperand(OperandVector &Ops);
  bool parseValue(OperandVector &Ops);
  bool parseSpecifier(const MCExpr *&E, SMLoc &End);

public:
  AeonAsmParser(const MCSubtargetInfo &STI, MCAsmParser &P, const MCInstrInfo &MII)
      : MCTargetAsmParser(STI, MII), Parser(P) {
    setAvailableFeatures(ComputeAvailableFeatures(STI.getFeatureBits()));
  }
  bool parseRegister(MCRegister &Reg, SMLoc &Start, SMLoc &End) override;
  ParseStatus tryParseRegister(MCRegister &Reg, SMLoc &Start, SMLoc &End) override;
  bool parseInstruction(ParseInstructionInfo &Info, StringRef Name, SMLoc NameLoc, OperandVector &Ops) override;
  bool matchAndEmitInstruction(SMLoc Loc, unsigned &Opcode, OperandVector &Ops, MCStreamer &Out,
                               uint64_t &ErrorInfo, bool MatchingInlineAsm) override;
  ParseStatus parseDirective(AsmToken ID) override;
  bool matchOnce(SMLoc Loc, OperandVector &Ops, MCInst &Inst, uint64_t &ErrorInfo, bool Inline);
};
} // namespace

#define GET_REGISTER_MATCHER
#define GET_MATCHER_IMPLEMENTATION
#include "AeonGenAsmMatcher.inc"

bool AeonAsmParser::parseRegister(MCRegister &Reg, SMLoc &Start, SMLoc &End) {
  return !tryParseRegister(Reg, Start, End).isSuccess();
}

ParseStatus AeonAsmParser::tryParseRegister(MCRegister &Reg, SMLoc &Start, SMLoc &End) {
  const AsmToken &T = getParser().getTok();
  Start = T.getLoc();
  End = T.getEndLoc();
  if (T.isNot(AsmToken::Identifier))
    return ParseStatus::NoMatch;
  return ParseStatus::NoMatch; // registers are operands of their own (RegLike), not MCRegister tokens
}

// hi(x), lo(x), _hi(x), _lo(x)
bool AeonAsmParser::parseSpecifier(const MCExpr *&E, SMLoc &End) {
  StringRef N = getParser().getTok().getString();
  uint16_t Spec = N == "hi" ? AEON_HI : N == "_hi" ? AEON_UHI : AEON_LO;
  bool Under = N == "_lo"; // measured: _lo(constant) is the constant itself, not masked
  getParser().Lex();
  getParser().Lex(); // '('
  const MCExpr *Inner;
  if (getParser().parseExpression(Inner))
    return true;
  if (getLexer().isNot(AsmToken::RParen))
    return Error(getLexer().getLoc(), "expected ')'");
  End = getLexer().getTok().getEndLoc();
  getParser().Lex();
  int64_t V;
  if (Inner->evaluateAsAbsolute(V)) { // fold hi/lo of a constant here, so range errors carry the line
    uint32_t U = static_cast<uint32_t>(V);
    E = MCConstantExpr::create(Spec == AEON_LO ? (Under ? static_cast<int64_t>(static_cast<int32_t>(U)) : (U & 0xffff)) : (U >> 16),
                               getContext());
  } else {
    E = MCSpecifierExpr::create(Inner, Spec, getContext());
  }
  return false;
}

// An immediate, symbol or specifier expression; a constant is folded to an Imm operand (32-bit wrap as the original assembler).
bool AeonAsmParser::parseValue(OperandVector &Ops) {
  SMLoc S = getParser().getTok().getLoc(), E = S;
  const MCExpr *Ex;
  const AsmToken &T = getParser().getTok();
  bool Spec = T.is(AsmToken::Identifier) && (T.getString() == "hi" || T.getString() == "lo" ||
                                              T.getString() == "_hi" || T.getString() == "_lo") &&
              getLexer().peekTok().is(AsmToken::LParen);
  if (Spec ? parseSpecifier(Ex, E) : getParser().parseExpression(Ex, E))
    return true;
  int64_t V;
  if (Ex->evaluateAsAbsolute(V)) {
    // The original assembler checks a 32-bit two's complement value: 0xfffffff0 is -16 .
    if (V >= 0x80000000LL && V <= 0xFFFFFFFFLL)
      V -= 0x100000000LL;
    const MCExpr *Value = MCConstantExpr::create(V, getContext()); // only a branch target reads this; V is the immediate
    if (aeonNamesAbsoluteSymbol(getContext(), StringRef(S.getPointer(), E.getPointer() - S.getPointer())))
      Value = MCSpecifierExpr::create(Value, AEON_ABSOLUTE, getContext());
    Ops.push_back(AeonOperand::imm(V, Value, S, E));
  } else {
    Ops.push_back(AeonOperand::expr(Ex, S, E));
  }
  return false;
}

// rN, vN, aN, qN (lowercase, decimal digits): a register-like token of any of the four kinds.
static bool regLike(StringRef N, int64_t &V) {
  if (N.size() < 2 || (N[0] != 'r' && N[0] != 'v' && N[0] != 'a' && N[0] != 'q'))
    return false;
  StringRef D = N.drop_front();
  if (D.find_first_not_of("0123456789") != StringRef::npos || D.size() > 9)
    return false;
  V = 0;
  for (char C : D)
    V = V * 10 + (C - '0');
  return true;
}

bool AeonAsmParser::parseOperand(OperandVector &Ops) {
  MCRegister Reg;
  SMLoc S, E;
  const AsmToken &T = getParser().getTok();
  int64_t V;
  if (T.is(AsmToken::Identifier) && regLike(T.getString(), V) && !getLexer().peekTok().is(AsmToken::LParen)) {
    Ops.push_back(AeonOperand::regLike(V, T.getLoc(), T.getEndLoc(), T.getString()));
    getParser().Lex();
    return false;
  }
  if (parseValue(Ops))
    return true;
  if (getLexer().is(AsmToken::LParen)) { // off(rA): the matcher sees "(" rA ")" as separate tokens
    SMLoc L = getLexer().getLoc();
    Ops.push_back(AeonOperand::token("(", L));
    getParser().Lex();
    const AsmToken &B = getParser().getTok();
    if (B.isNot(AsmToken::Identifier) || !regLike(B.getString(), V))
      return Error(getLexer().getLoc(), "Register operand expected");
    Ops.push_back(AeonOperand::regLike(V, B.getLoc(), B.getEndLoc()));
    getParser().Lex();
    if (getLexer().isNot(AsmToken::RParen))
      return Error(getLexer().getLoc(), "Missing ')'");
    Ops.push_back(AeonOperand::token(")", getLexer().getLoc()));
    getParser().Lex();
  }
  return false;
}

bool AeonAsmParser::parseInstruction(ParseInstructionInfo &, StringRef Name, SMLoc NameLoc, OperandVector &Ops) {
  Ops.push_back(AeonOperand::token(Name, NameLoc));
  if (getLexer().isNot(AsmToken::EndOfStatement)) {
    while (true) {
      if (parseOperand(Ops))
        return true;
      if (getLexer().isNot(AsmToken::Comma))
        break;
      getParser().Lex();
    }
  }
  if (getLexer().isNot(AsmToken::EndOfStatement))
    return Error(getLexer().getLoc(), "unexpected token at end of instruction");
  getParser().Lex();
  return false;
}

bool AeonAsmParser::matchOnce(SMLoc Loc, OperandVector &Ops, MCInst &Inst, uint64_t &ErrorInfo, bool Inline) {
  FeatureBitset Missing;
  switch (MatchInstructionImpl(Ops, Inst, ErrorInfo, Missing, Inline)) {
  case Match_Success: return true;
  default: return false;
  }
}

bool AeonAsmParser::matchAndEmitInstruction(SMLoc Loc, unsigned &Opcode, OperandVector &Ops, MCStreamer &Out,
                                            uint64_t &ErrorInfo, bool MatchingInlineAsm) {
  markSection();
  MCInst Inst;
  FeatureBitset Missing;
  unsigned R = Match_MnemonicFail;
  std::string Why;
  bool Pseudo = aeonIsPseudo(static_cast<AeonOperand &>(*Ops[0]).getToken());
  auto attempt = [&]() -> unsigned {
    Inst = MCInst();
    if (Pseudo)
      return aeonResolvePseudo(*this, Ops, Inst, Loc, Why, [&](OperandVector &O, MCInst &I, uint64_t &E) {
               return matchOnce(Loc, O, I, E, MatchingInlineAsm);
             }) ? unsigned(Match_Success) : unsigned(Match_MnemonicFail + 100);
    return MatchInstructionImpl(Ops, Inst, ErrorInfo, Missing, MatchingInlineAsm);
  };
  R = attempt();
  if (R != Match_Success) {
    // A register-like token (r3, v3, a3, q3) where the original assembler expects an immediate, a memory offset or a target is
    // a symbol of that name; read the fewest tokens as symbols that make the instruction match.
    std::vector<unsigned> Idx;
    for (unsigned I = 1; I < Ops.size(); ++I) {
      auto &Op = static_cast<AeonOperand &>(*Ops[I]);
      bool Base = Op.K == AeonOperand::RegLike && I > 1 && static_cast<AeonOperand &>(*Ops[I - 1]).K == AeonOperand::Token;
      if (Op.K == AeonOperand::RegLike && !Base && !Op.getToken().empty())
        Idx.push_back(I);
    }
    unsigned N = std::min<size_t>(Idx.size(), 5);
    std::vector<unsigned> Masks;
    for (unsigned M = 1; M < (1u << N); ++M)
      Masks.push_back(M);
    std::stable_sort(Masks.begin(), Masks.end(), [](unsigned A, unsigned B) { return llvm::popcount(A) < llvm::popcount(B); });
    for (unsigned M : Masks) {
      std::vector<std::unique_ptr<MCParsedAsmOperand>> Saved;
      for (unsigned K = 0; K != N; ++K) {
        if (!(M >> K & 1))
          continue;
        auto &Op = static_cast<AeonOperand &>(*Ops[Idx[K]]);
        const MCExpr *E = MCSymbolRefExpr::create(getContext().getOrCreateSymbol(Op.getToken()), getContext());
        Saved.push_back(std::move(Ops[Idx[K]]));
        Ops[Idx[K]] = AeonOperand::expr(E, Saved.back()->getStartLoc(), Saved.back()->getEndLoc());
      }
      unsigned RR = attempt();
      if (RR == Match_Success) {
        R = RR;
        break;
      }
      unsigned S = 0;
      for (unsigned K = 0; K != N; ++K)
        if (M >> K & 1)
          Ops[Idx[K]] = std::move(Saved[S++]);
    }
  }
  if (Pseudo && R != Match_Success)
    return Error(Loc, Why);
  switch (R) {
  case Match_Success: {
    // the macro stands for its compare (the bf forms are T0 core branches)
    std::string Refused = aeonPolicyCheck(Inst.getOpcode() == aeonMacroOpcode() ? unsigned(Inst.getOperand(0).getImm())
                                                                                : Inst.getOpcode(), aeonPolicy());
    if (!Refused.empty())
      return Error(Loc, Refused);
    Inst.setLoc(Loc);
    Out.emitInstruction(Inst, getSTI());
    return false;
  }
  case Match_MnemonicFail:
    return Error(Loc, "unrecognized instruction mnemonic");
  case Match_InvalidOperand: {
    SMLoc L = ErrorInfo < Ops.size() ? Ops[ErrorInfo]->getStartLoc() : Loc;
    return Error(L, "invalid operand for instruction");
  }
  default: { // the operand classes of the generated .td (range, alignment)
    SMLoc L = ErrorInfo < Ops.size() ? Ops[ErrorInfo]->getStartLoc() : Loc;
    return Error(L, "operand out of range or misaligned");
  }
  }
}

// GAS directives of this target that the generic parsers do not know: `.proc name` (ignored) and `.abi N` (the ELF
// header ABI version, read ahead by the driver before the object writer is created).
ParseStatus AeonAsmParser::parseDirective(AsmToken ID) {
  StringRef D = ID.getIdentifier();
  markSection();
  if (D == ".proc" || D == ".abi") {
    int64_t N;
    if (D == ".abi" && !getParser().parseAbsoluteExpression(N) && aeonAbiHook())
      aeonAbiHook()(static_cast<unsigned>(N));
    getParser().eatToEndOfStatement();
    return ParseStatus::Success;
  }
  if (D == ".ident") { // the generic handler writes .comment; the original object also has its section symbol
    MCSectionELF *C = getContext().getELFSection(".comment", ELF::SHT_PROGBITS, ELF::SHF_MERGE | ELF::SHF_STRINGS, 1);
    if (C->getBeginSymbol())
      C->getBeginSymbol()->setUsedInReloc();
  }
  return ParseStatus::NoMatch;
}

MCTargetAsmParser *llvm::createAeonAsmParser(const MCSubtargetInfo &STI, MCAsmParser &P, const MCInstrInfo &MII) {
  return new AeonAsmParser(STI, P, MII);
}
