//===----------------------------------------------------------------------===//
//
// Part of the LLVM Project, under the Apache License v2.0 with LLVM Exceptions.
// See https://llvm.org/LICENSE.txt for license information.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// Parsed assembly operands of the AEON assembler front end.
#pragma once
#include "AeonMC.h"
#include "llvm/MC/MCParser/MCParsedAsmOperand.h"

namespace llvm {

class AeonOperand : public MCParsedAsmOperand {
public:
  enum Kind { Token, RegLike, Imm, Expr } K = Token;

private:
  StringRef Tok;
  int64_t V = 0;
  const MCExpr *E = nullptr;
  SMLoc S, End;

public:
  static std::unique_ptr<AeonOperand> make(Kind K, SMLoc A, SMLoc B) {
    auto O = std::make_unique<AeonOperand>();
    O->K = K, O->S = A, O->End = B;
    return O;
  }
  static std::unique_ptr<AeonOperand> token(StringRef T, SMLoc L) {
    auto O = make(Token, L, L);
    O->Tok = T;
    return O;
  }
  // rN, vN, aN or qN: the original assembler takes any of the four in any register slot; the number is what counts.
  static std::unique_ptr<AeonOperand> regLike(int64_t N, SMLoc A, SMLoc B, StringRef Name = {}) {
    auto O = make(RegLike, A, B);
    O->V = N;
    O->Tok = Name; // kept so that the token can be read as a symbol of that name (the original assembler does so in an immediate slot)
    return O;
  }
  // `E` is the constant as an expression: a branch target given as a constant is an address, resolved by a fixup.
  static std::unique_ptr<AeonOperand> imm(int64_t V, const MCExpr *E, SMLoc A, SMLoc B) {
    auto O = make(Imm, A, B);
    O->E = E;
    O->V = V;
    return O;
  }
  static std::unique_ptr<AeonOperand> expr(const MCExpr *E, SMLoc A, SMLoc B) {
    auto O = make(Expr, A, B);
    O->E = E;
    return O;
  }

  bool isToken() const override { return K == Token; }
  bool isImm() const override { return K == Imm; }
  bool isReg() const override { return K == RegLike; }
  bool isMem() const override { return false; }
  MCRegister getReg() const override { return MCRegister(); }
  StringRef getToken() const { return Tok; }
  void setToken(StringRef T) { Tok = T; }
  int64_t getImm() const { return V; }
  const MCExpr *getExpr() const { return E; }
  SMLoc getStartLoc() const override { return S; }
  SMLoc getEndLoc() const override { return End; }

  // Range predicates used by the generated matcher. A symbolic expression passes (the fixup checks the value).
  template <unsigned W> bool isSImm() const { return (K == Imm && isInt<W>(V)) || K == Expr; }
  template <unsigned W> bool isUImm() const { return (K == Imm && isUInt<W>(V)) || K == Expr; }
  template <unsigned Signed, unsigned W, unsigned Shift> bool isMemOff() const {
    if (K == Expr)
      return true;
    if (K != Imm || (V & ((int64_t(1) << Shift) - 1)))
      return false;
    return Signed ? isInt<W + Shift>(V) : (V >= 0 && isUInt<W + Shift>(V));
  }
  bool isTarget() const { return K == Imm || K == Expr; }
  template <unsigned N> bool isRegLike() const { return K == RegLike && V < N; }
  template <unsigned N> bool isRegLikeNZ() const { return K == RegLike && V > 0 && V < N; }
  template <unsigned W> bool isAcc() const { return K == RegLike && isUInt<W>(V); }
  template <unsigned W> bool isQueue() const { return K == RegLike && isUInt<W>(V); }

  void addRegOperands(MCInst &I, unsigned) const { addGPROperands(I, 1); } // referenced by the generated converter
  void addGPROperands(MCInst &I, unsigned) const { I.addOperand(MCOperand::createReg(Aeon::R0 + V)); }
  void addVPROperands(MCInst &I, unsigned) const { I.addOperand(MCOperand::createReg(Aeon::V0 + V)); }
  void addImmOperands(MCInst &I, unsigned) const {
    if (K == Imm)
      I.addOperand(MCOperand::createImm(V));
    else if (K == Expr)
      I.addOperand(MCOperand::createExpr(E));
    else
      I.addOperand(MCOperand::createImm(V)); // an accumulator or queue index
  }
  void addExprOperands(MCInst &I, unsigned) const { I.addOperand(MCOperand::createExpr(E)); }
  void print(raw_ostream &OS, const MCAsmInfo &) const override {
    switch (K) {
    case Token: OS << Tok; break;
    case RegLike: OS << "<reg-like " << V << ">"; break;
    case Expr: OS << "<expr>"; break;
    default: OS << V; break;
    }
  }
};

} // namespace llvm
