//===----------------------------------------------------------------------===//
//
// Part of the LLVM Project, under the Apache License v2.0 with LLVM Exceptions.
// See https://llvm.org/LICENSE.txt for license information.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// Pseudo mnemonics of the original assembler: `b.X` (smallest of bt/bn/bg that takes the operands), `l.X` (bn or bg) and
// the alias names of aeon_r2_confidence.json (`bg.bges` is `bg.bles` with the first two operands swapped).
// Rules of the original assembler:
//   - the first candidate whose operand classes accept the operands is taken, in size order bt, bn, bg;
//   - b.add / b.addi style forms: `b.add rD,rD,rB` is the two operand bt.add when the destination equals the first source;
//   - a symbolic (non constant) data operand needs a relocation: only the largest form is considered;
//   - branch targets given as labels do not take part in the choice: l.beqi picks bn or bg by the immediate alone;
//   - `l.X` is `b.X` (bt is a candidate too: `l.nop`, `l.jr`, `l.movi` are 2 byte forms), except that the original assembler has no
//     l.blts / l.bles / l.bltu / l.bleu; a bt or bn form chosen for a branch relaxes bt, bn, bg by distance; with a symbolic
//     operand the largest form that EXISTS is used (b.srli takes bn.srli); `b.nop` is `b.nop 0`.
#include "AeonPseudo.h"
#include <algorithm>
#include <list>
#include <string>
using namespace llvm;

namespace {
struct Alias { const char *From, *To; };
// aeon_r2_confidence.json "aliases": the target form takes the first two operands in the other order.
const Alias Aliases[] = {{"bg.bges", "bg.bles"}, {"bg.bgeu", "bg.bleu"}, {"bg.blts", "bg.bgts"}, {"bg.bltu", "bg.bgtu"},
                         {"bn.sflts", "bn.sfgts"}, {"bn.sfltu", "bn.sfgtu"}, {"bn.sfges", "bn.sfles"},
                         {"bn.sfgeu", "bn.sfleu"}};

std::list<std::string> &store() {
  static std::list<std::string> S; // operand tokens refer to their text
  return S;
}

const Alias *aliasOf(StringRef N) {
  for (const Alias &A : Aliases)
    if (N == A.From)
      return &A;
  return nullptr;
}

bool isBranchBase(StringRef B) { return B.starts_with("b") || B == "j" || B == "jal"; }

// A bn branch chosen by the pseudo is relaxable: wide form (bg) when the label is out of range.
bool finish(bool IsL, MCInst &Inst) {
  if (aeonRelaxedOpcode(Inst.getOpcode()) && (IsL || aeonRelaxedOpcode(Inst.getOpcode()) != aeonMacroOpcode()))
    Inst.addOperand(MCOperand::createImm(IsL ? AEON_RELAXABLE_MARK : AEON_RELAXABLE_MARK_B));
  return true;
}

AeonOperand &op(OperandVector &Ops, unsigned I) { return static_cast<AeonOperand &>(*Ops[I]); }

// The original macro: a compare-and-branch whose immediate does not fit (or is symbolic) is `bn.sf<cond>` plus a bf branch
// (bn.bf, bg.bf when far). Ops: mnemonic, operands of the compare..., target. `Base` is the resolved form without prefix.
bool tryMacro(OperandVector &Ops, StringRef Base, MCInst &Inst,
              const std::function<bool(OperandVector &, MCInst &, uint64_t &)> &Match) {
  if (Ops.size() < 4 || !Base.starts_with("b") ||
      (op(Ops, Ops.size() - 1).K != AeonOperand::Imm && op(Ops, Ops.size() - 1).K != AeonOperand::Expr))
    return false;
  std::string Sf = "bn.sf" + Base.drop_front().str();
  store().push_back(Sf);
  SmallVector<std::unique_ptr<MCParsedAsmOperand>, 4> Tmp;
  Tmp.push_back(AeonOperand::token(store().back(), op(Ops, 0).getStartLoc()));
  for (unsigned I = 1; I + 1 < Ops.size(); ++I) {
    auto &S = op(Ops, I);
    Tmp.push_back(S.K == AeonOperand::Imm ? AeonOperand::imm(S.getImm(), S.getExpr(), S.getStartLoc(), S.getEndLoc())
                  : S.K == AeonOperand::Expr ? AeonOperand::expr(S.getExpr(), S.getStartLoc(), S.getEndLoc())
                                              : AeonOperand::regLike(S.getImm(), S.getStartLoc(), S.getEndLoc(), S.getToken()));
  }
  MCInst S;
  uint64_t E = 0;
  if (!Match(Tmp, S, E))
    return false;
  bool Symbolic = false;
  for (unsigned I = 1; I < S.getNumOperands(); ++I)
    Symbolic |= S.getOperand(I).isExpr();
  MCInst M;
  M.setOpcode(aeonMacroOpcode());
  M.addOperand(MCOperand::createImm(S.getOpcode()));
  M.addOperand(MCOperand::createImm(Symbolic ? 1 : 0)); // a symbolic compare: the original assembler uses the largest bf form
  const AeonOperand &T = op(Ops, Ops.size() - 1);
  M.addOperand(MCOperand::createExpr(T.getExpr()));
  for (unsigned I = 0; I < S.getNumOperands(); ++I)
    M.addOperand(S.getOperand(I));
  Inst = M;
  return true;
}
} // namespace

bool llvm::aeonIsPseudo(StringRef Name) {
  // bn.sfges / bn.sfgeu are refused by the original assembler as explicit names (they exist only behind b.sfges / l.sfges)
  if (Name == "bn.sfges" || Name == "bn.sfgeu")
    return false;
  return Name.starts_with("b.") || Name.starts_with("l.") || aliasOf(Name);
}

bool llvm::aeonResolvePseudo(MCTargetAsmParser &P, OperandVector &Ops, MCInst &Inst, SMLoc Loc, std::string &Why,
                             const std::function<bool(OperandVector &, MCInst &, uint64_t &)> &Match) {
  AeonOperand &Mn = op(Ops, 0);
  StringRef Name = Mn.getToken();
  std::vector<std::string> Cands;
  bool Swap = false;
  if (const Alias *A = aliasOf(Name)) {
    Cands.push_back(A->To);
    Swap = true;
  } else {
    std::string Base = Name.drop_front(2).str();
    // the original assembler spells the spr forms with an immediate mfspri/mtspri (bg.mfspr1 / bg.mtspr1 here)
    if (Name[0] == 'b' && StringRef(Base).ends_with("spri"))
      Base = Base.substr(0, Base.size() - 1) + "1";
    if (Name[0] == 'l' && (Base == "blts" || Base == "bles" || Base == "bltu" || Base == "bleu")) {
      Why = "the original assembler has no " + Name.str();
      return false;
    }
    if (Base == "nop" && Ops.size() == 1) // `b.nop` is `b.nop 0`
      Ops.push_back(AeonOperand::imm(0, nullptr, Loc, Loc));
    Cands.push_back("bt." + Base);
    Cands.push_back("bn." + Base);
    Cands.push_back("bg." + Base);
    bool Symbolic = false;
    if (!isBranchBase(Base))
      for (unsigned I = 1; I < Ops.size(); ++I)
        Symbolic |= op(Ops, I).K == AeonOperand::Expr;
    if (Symbolic) // a relocation exists only for the largest form that exists: try the large forms first
      std::reverse(Cands.begin(), Cands.end());
    // l.bges and friends: the alias of the sized form
    for (std::string &C : Cands)
      if (const Alias *A = aliasOf(C)) {
        C = A->To;
        Swap = true;
      }
  }
  if (Swap && Ops.size() >= 3)
    std::swap(Ops[1], Ops[2]);
  uint64_t E = 0;
  // a symbolic immediate of a compare-and-branch: always the macro, with the large bf
  if (Name[0] == 'l' && Ops.size() == 4 && op(Ops, 2).K == AeonOperand::Expr)
    for (const std::string &C : Cands)
      if (StringRef(C).starts_with("bg.") && StringRef(C).ends_with("i") && tryMacro(Ops, StringRef(C).drop_front(3), Inst, Match))
        return true;
  for (const std::string &C : Cands) {
    store().push_back(C);
    Mn.setToken(store().back());
    if (Match(Ops, Inst, E))
      return finish(Name[0] == 'l', Inst);
    // `b.op rD,rD,rB` / `b.op rD,rD,imm` collapse to the two operand bt form.
    if (Name[0] == 'b' && StringRef(C).starts_with("bt.") && Ops.size() == 4 && op(Ops, 1).K == AeonOperand::RegLike &&
        op(Ops, 2).K == AeonOperand::RegLike && op(Ops, 1).getImm() == op(Ops, 2).getImm()) {
      std::unique_ptr<MCParsedAsmOperand> Dup = std::move(Ops[2]);
      Ops.erase(Ops.begin() + 2);
      bool Ok = Match(Ops, Inst, E);
      Ops.insert(Ops.begin() + 2, std::move(Dup));
      if (Ok)
        return finish(Name[0] == 'l', Inst);
    }
  }
  for (const std::string &C : Cands) // the immediate does not fit bn or bg: the macro (l.X only; b.X is refused)
    if (Name[0] == 'l' && StringRef(C).starts_with("bg.") && tryMacro(Ops, StringRef(C).drop_front(3), Inst, Match))
      return true;
  if (Swap && Ops.size() >= 3)
    std::swap(Ops[1], Ops[2]);
  Mn.setToken(Name);
  Why = "no " + std::string(Name.substr(0, 2) == "b." ? "bt/bn/bg" : "bn/bg") + " form of " + Name.str() +
        " takes these operands";
  return false;
}
