//===--- Aeon.cpp - Implement AEON R2 target feature support --------------===//
//
// Part of the LLVM Project, under the Apache License v2.0 with LLVM Exceptions.
// See https://llvm.org/LICENSE.txt for license information.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

#include "Aeon.h"
#include "clang/Basic/Diagnostic.h"
#include "clang/Basic/MacroBuilder.h"
#include "llvm/Support/CommandLine.h"

using namespace clang;
using namespace clang::targets;

// These names are our own, not those of the original compiler.
void AeonTargetInfo::getTargetDefines(const LangOptions &Opts,
                                      MacroBuilder &Builder) const {
  Builder.defineMacro("__aeon__");
  Builder.defineMacro("__AEON__");
  Builder.defineMacro("__AEON_R2__");
  Builder.defineMacro("__AEON_SOFT_FLOAT__");
  Builder.defineMacro("__ELF__");
  Builder.defineMacro("__ILP32__");
}

// The board list lives in the backend's policy table (aeon-llvm AeonPolicy.cpp, generated from compiler/targets).
namespace llvm {
bool aeonBoardKnown(StringRef Id);
std::string aeonBoardList();
void aeonUseClangOptionNames();
} // namespace llvm

bool AeonTargetInfo::validateTarget(DiagnosticsEngine &Diags) const {
  auto &Opts = llvm::cl::getRegisteredOptions();
  auto Find = [&Opts](llvm::StringRef Name) {
    auto It = Opts.find(Name);
    return It == Opts.end() ? nullptr : static_cast<llvm::cl::opt<std::string> *>(It->second);
  };
  llvm::aeonUseClangOptionNames();
  if (!AllowUnconfirmed.empty()) {
    if (AllowUnconfirmed != "T1" && AllowUnconfirmed != "T2" && AllowUnconfirmed != "T3") {
      Diags.Report(Diags.getCustomDiagID(DiagnosticsEngine::Error, "-maeon-allow-unconfirmed= takes T1, T2 or T3, not '%0'"))
          << AllowUnconfirmed;
      return false;
    }
    if (auto *O = Find("aeon-allow-unconfirmed"))
      O->setValue(AllowUnconfirmed);
  }
  auto *BoardOpt = Find("aeon-board");
  if (!Board.empty() && BoardOpt) // -maeon-board= wins over an earlier -mllvm -aeon-board=
    BoardOpt->setValue(Board);
  std::string Effective = BoardOpt ? BoardOpt->getValue() : Board;
  if (!Effective.empty() && !llvm::aeonBoardKnown(Effective)) {
    Diags.Report(Diags.getCustomDiagID(DiagnosticsEngine::Error, "unknown AEON board '%0'; known boards: %1"))
        << Effective << llvm::aeonBoardList();
    return false;
  }
  return true;
}
