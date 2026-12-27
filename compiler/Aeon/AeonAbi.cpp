//===----------------------------------------------------------------------===//
//
// Part of the LLVM Project, under the Apache License v2.0 with LLVM Exceptions.
// See https://llvm.org/LICENSE.txt for license information.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

#include "AeonAbi.h"
#include "AeonMC.h"
#include "MCTargetDesc/AeonOptions.h"
#include "llvm/Support/ErrorHandling.h"

using namespace llvm;

#include "AeonGenAbi.inc"

static AeonAbi fromRow(const AeonAbiRow &R) {
  AeonAbi A;
  A.Id = R.Id;
  A.Args.assign(R.Args, R.Args + R.NumArgs);
  A.CalleeSaved.assign(R.CalleeSaved, R.CalleeSaved + R.NumCalleeSaved);
  A.NeverAllocated.assign(R.Never, R.Never + R.NumNever);
  A.Link = R.Link;
  A.Sp = R.Sp;
  A.Result = R.Result;
  A.ResultHi = R.ResultHi; // high half of a 64-bit result (result_wide r4:r3)
  A.RedZone = R.RedZone;
  A.StackAlign = R.StackAlign;
  A.MaxFunctionBytes = R.MaxFunctionBytes;
  A.SymbolPrefix = R.SymbolPrefix;
  A.CallerExtendsNarrowArgs = R.CallerExtendsNarrowArgs;
  A.CalleeExtendsNarrowResults = R.CalleeExtendsNarrowResults;
  return A;
}

bool llvm::aeonBoardHasAbi(StringRef Board) {
  for (const AeonBoardAbi &B : kBoardAbis)
    if (Board == B.Board)
      return true;
  return false;
}

const AeonAbi &llvm::aeonAbi() {
  static const AeonAbi Abi = [] {
    aeonApplyOptions(/*Assembling=*/true); // the board is mandatory here too
    const std::string &Board = aeonPolicy().Board;
    if (Board.empty())
      reportFatalUsageError("-aeon-board=ID is required to generate code (the ABI and the instruction tiers depend on the board)");
    for (const AeonBoardAbi &B : kBoardAbis)
      if (Board == B.Board)
        for (const AeonAbiRow &R : kAbis)
          if (StringRef(R.Id) == B.Abi)
            return fromRow(R);
    reportFatalUsageError(Twine("board '") + Board + "' has no ABI variant recorded in compiler/targets (add `abi` to its file)");
  }();
  return Abi;
}
