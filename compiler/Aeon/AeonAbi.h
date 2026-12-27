//===----------------------------------------------------------------------===//
//
// Part of the LLVM Project, under the Apache License v2.0 with LLVM Exceptions.
// See https://llvm.org/LICENSE.txt for license information.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// The ABI facts the code generator reads, from the targets layer (compiler/targets, generated into
// AeonGenAbi.inc by aeon-llvm/gen_td.py). The board (-aeon-board) selects the variant; nothing board specific is code.
#ifndef AEON_ABI_H
#define AEON_ABI_H

#include "llvm/ADT/SmallVector.h"
#include <string>

namespace llvm {
struct AeonAbi {
  std::string Id;
  SmallVector<unsigned, 8> Args;         // register numbers of the argument registers, in order
  SmallVector<unsigned, 16> CalleeSaved; // in frame order: the first one is saved at the top of the frame
  SmallVector<unsigned, 8> NeverAllocated;
  unsigned Link = 0, Sp = 0, Result = 0, ResultHi = 0, RedZone = 0, StackAlign = 4, MaxFunctionBytes = 0;
  std::string SymbolPrefix;
  bool CallerExtendsNarrowArgs = true, CalleeExtendsNarrowResults = true;
};

// The ABI of the board given with -aeon-board. A missing board or a board without an ABI is a fatal usage error that
// names the available choices.
const AeonAbi &aeonAbi();
// False when the target data records no ABI variant for the board: no code can be generated for it.
bool aeonBoardHasAbi(StringRef Board);
} // namespace llvm

#endif
