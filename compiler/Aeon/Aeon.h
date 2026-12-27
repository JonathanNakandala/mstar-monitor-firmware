//===----------------------------------------------------------------------===//
//
// Part of the LLVM Project, under the Apache License v2.0 with LLVM Exceptions.
// See https://llvm.org/LICENSE.txt for license information.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// AEON R2 code generator: declarations shared by the target machine, the selector, the lowering and the printer.
#ifndef AEON_CODEGEN_H
#define AEON_CODEGEN_H

#include "AeonMC.h" // register and opcode enums of the generated tables
#include "llvm/CodeGen/ISDOpcodes.h"
#include "llvm/Support/CodeGen.h"

namespace llvm {
class AeonTargetMachine;
class FunctionPass;
class PassRegistry;

namespace AeonII {
// Target flags of symbolic machine operands.
enum TOF : unsigned {
  MO_NO_FLAG = 0,
  MO_HI = 1, // _hi(sym+off): high half with the linker's carry (pairs with a signed low half)
  MO_LO = 2, // lo(sym+off): low 16 bits, used as a signed addi or load/store displacement
};
} // namespace AeonII

FunctionPass *createAeonISelDag(AeonTargetMachine &TM, CodeGenOptLevel OptLevel);
void initializeAeonDAGToDAGISelLegacyPass(PassRegistry &);
void initializeAeonAsmPrinterPass(PassRegistry &);
} // namespace llvm


#include "llvm/Support/ErrorHandling.h"
#include "llvm/ADT/Twine.h"
namespace llvm {
// A user-facing refusal: exit status 1 with the message, no crash report (report_fatal_error would abort).
// Function attribute: a local variable asks for more alignment than the ABI gives the stack. Set by clang (only an explicit
// request counts, not the natural alignment of long long or double), kept when the function is inlined.
inline constexpr char AeonAlignStackAttr[] = "aeon-align-stack";
[[noreturn]] inline void aeonFatal(const Twine &Msg) { report_fatal_error(Msg, /*GenCrashDiag=*/false); }
} // namespace llvm

#endif
