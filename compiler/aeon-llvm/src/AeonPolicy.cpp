//===----------------------------------------------------------------------===//
//
// Part of the LLVM Project, under the Apache License v2.0 with LLVM Exceptions.
// See https://llvm.org/LICENSE.txt for license information.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// Instruction policy: tier (-aeon-allow-unconfirmed), ban (-aeon-allow-banned), original option gate (-aeon-gate=-m...), and the
// `nonzero_field` decoder rule. Default T0 only and not banned; =T1..T3 raise the limit; T4 is
// never admitted; a banned form needs -aeon-allow-banned=<mnemonic>; a refusal names the mnemonic, tier, ban reason and
// the flag value that would admit it. A board of kCommonBoards may also use the forms found in every firmware image of
// the census: that is an admission rule, not a tier, so such a form is still reported as unconfirmed.
#include "AeonMC.h"
#include "llvm/ADT/DenseMap.h"

using namespace llvm;

#include "AeonGenPolicy.inc"

AeonPolicy &llvm::aeonPolicy() {
  static AeonPolicy P;
  return P;
}

static bool ClangOptionNames = false;
void llvm::aeonUseClangOptionNames() { ClangOptionNames = true; }

static bool usesCommonForms(StringRef Board) {
  for (const char *B : kCommonBoards)
    if (Board == B)
      return true;
  return false;
}

const AeonPolicyRow *llvm::aeonPolicyRow(unsigned Opcode) {
  static DenseMap<unsigned, const AeonPolicyRow *> Map = [] {
    DenseMap<unsigned, const AeonPolicyRow *> M;
    for (const AeonPolicyRow &R : kPolicy)
      M[R.Opcode] = &R;
    return M;
  }();
  auto It = Map.find(Opcode);
  return It == Map.end() ? nullptr : It->second;
}

bool llvm::aeonBoardKnown(StringRef Id) {
  for (unsigned I = 0; I != kNumAllBoards; ++I)
    if (Id == kAllBoards[I])
      return true;
  return false;
}

std::string llvm::aeonBoardList() {
  std::string L;
  for (unsigned I = 0; I != kNumAllBoards; ++I)
    L += std::string(I ? ", " : "") + kAllBoards[I];
  return L;
}

unsigned llvm::aeonTierOf(const AeonPolicyRow &R, const AeonPolicy &P) {
  for (unsigned I = 0; I != kNumBoards; ++I)
    if (P.Board == kBoards[I] && R.BoardTier[I] < 5)
      return R.BoardTier[I];
  return R.CoreTier;
}

std::string llvm::aeonPolicyCheck(unsigned Opcode, AeonPolicy &P) {
  const AeonPolicyRow *R = aeonPolicyRow(Opcode);
  if (!R)
    return "no policy row for this instruction";
  if (P.NoPolicy)
    return "";
  unsigned Tier = aeonTierOf(*R, P);
  std::string Name = R->Mnemonic;
  std::string Gate = R->Gate;
  std::string Status = R->GateStatus;
  if (Status == "none")
    return Name + ": the original assembler has no such instruction (placeholder row, tier T4); never admitted";
  if (!Gate.empty() && !P.Gates.count(Gate))
    return Name + ": the original assembler needs the option " + Gate + " for this instruction (give it with -aeon-gate=" + Gate + ")";
  if (P.GatesOnly)
    return "";
  if (*R->Ban && !P.AllowBanned.count(Name))
    return Name + ": banned (" + R->Ban + "), tier T" + std::to_string(Tier) + "; only " +
           (ClangOptionNames ? "-mllvm -aeon-allow-banned=" : "-aeon-allow-banned=") + Name +
           " admits it";
  if (R->Common && usesCommonForms(P.Board)) {
    if (Tier > 0)
      P.Admitted.push_back(Name + " common");
    return "";
  }
  const std::string Option = ClangOptionNames ? "-maeon-allow-unconfirmed" : "-aeon-allow-unconfirmed";
  if (Tier == 4)
    return Name + ": tier T4 (unknown or disagreeing encoding); no " + Option + " value admits it";
  if (Tier > P.Limit) {
    return Name + ": tier T" + std::to_string(Tier) + " not admitted " +
           (P.Limit ? "with " + Option + "=T" + std::to_string(P.Limit) : std::string("at the default (T0 only)")) + "; " +
           Option + "=T" + std::to_string(Tier) + " would admit it";
  }
  if (Tier > 0)
    P.Admitted.push_back(Name + " T" + std::to_string(Tier));
  return "";
}

namespace {
struct DecodeRule {
  unsigned Opcode, LowBit, Width;
};
#include "AeonGenDecodeRules.inc"
} // namespace

bool llvm::aeonRejectedByRule(unsigned Opcode, uint64_t Word) {
  for (const DecodeRule &R : kDecodeRules)
    if (R.Opcode == Opcode)
      return ((Word >> R.LowBit) & ((1ull << R.Width) - 1)) == 0;
  return false;
}
