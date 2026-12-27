//===--- Aeon.h - Declare AEON R2 target feature support --------*- C++ -*-===//
//
// Part of the LLVM Project, under the Apache License v2.0 with LLVM Exceptions.
// See https://llvm.org/LICENSE.txt for license information.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//
//
// AEON R2 (MStar/MediaTek 32-bit core) TargetInfo. ILP32, little endian, plain char signed, 64-bit values
// aligned to 8 (also in structs, like the original compiler), float and double IEEE with soft float, long double is double, no libc, no atomics, no builtins.
// The full table is in compiler/README.md.
// The data layout is not repeated here: resetDataLayout() takes the backend's string (TargetDataLayout.cpp).
//
//===----------------------------------------------------------------------===//

#ifndef LLVM_CLANG_LIB_BASIC_TARGETS_AEON_H
#define LLVM_CLANG_LIB_BASIC_TARGETS_AEON_H

#include "clang/Basic/TargetInfo.h"
#include "clang/Basic/TargetOptions.h"
#include "llvm/Support/Compiler.h"
#include "llvm/TargetParser/Triple.h"

namespace clang {
namespace targets {

class LLVM_LIBRARY_VISIBILITY AeonTargetInfo : public TargetInfo {
public:
  AeonTargetInfo(const llvm::Triple &Triple, const TargetOptions &Opts)
      : TargetInfo(Triple), Board(Opts.AeonBoard),
        AllowUnconfirmed(Opts.AeonAllowUnconfirmed) {
    BigEndian = false;
    NoAsmVariants = true;
    // char, short, int, long, long long, pointer: 8, 16, 32, 32, 64, 32 bits (the TargetInfo defaults for int, long,
    // long long and pointer already are 32, 32, 64, 32).
    // A 64-bit integer, double and long double have alignment 8 everywhere, inside structs too (data layout i64:64, f64:64;
    // _Alignof 8): the original compiler gives sizeof {char; long long; char} 24 and offsetof 8, and a global long long
    // or double is `.align 8`. Arguments and results are unaffected (words, no pair
    // alignment). Stack objects: the ABI keeps r1 only 4-aligned, so the backend caps the alignment of a local at 4.
    LongLongAlign = 64;
    SuitableAlign = 64;
    DoubleAlign = 64;
    // long double is the same format as double (the original compiler: sizeof(long double) == 8).
    LongDoubleWidth = 64;
    LongDoubleAlign = 64;
    LongDoubleFormat = &llvm::APFloat::IEEEdouble();
    SizeType = UnsignedInt;
    PtrDiffType = SignedInt;
    IntPtrType = SignedInt;
    WCharType = UnsignedShort;
    WIntType = UnsignedInt;
    // No atomic instructions: every atomic operation is a library call, nothing is lock free inline.
    MaxAtomicPromoteWidth = MaxAtomicInlineWidth = 0;
    resetDataLayout();
  }

  // -maeon-board=ID. An unknown id (from this option or from the legacy -mllvm -aeon-board=) is a clean error that lists the
  // known ids; a valid id from the option is handed to the backend's -aeon-board (one source of truth for the board list).
  bool validateTarget(DiagnosticsEngine &Diags) const override;

  void getTargetDefines(const LangOptions &Opts,
                        MacroBuilder &Builder) const override;

  llvm::SmallVector<Builtin::InfosShard> getTargetBuiltins() const override {
    return {};
  }

  bool hasFeature(StringRef Feature) const override {
    return Feature == "aeon";
  }

  // va_list is a plain pointer to the argument block.
  BuiltinVaListKind getBuiltinVaListKind() const override {
    return TargetInfo::VoidPtrBuiltinVaList;
  }

  std::string_view getClobbers() const override { return ""; }

  ArrayRef<const char *> getGCCRegNames() const override { return {}; }

  ArrayRef<TargetInfo::GCCRegAlias> getGCCRegAliases() const override {
    return {};
  }

  // No inline assembly constraints: `asm` with operands is refused.
  bool validateAsmConstraint(const char *&Name,
                             TargetInfo::ConstraintInfo &Info) const override {
    return false;
  }

private:
  std::string Board; // -maeon-board=, empty when not given
  std::string AllowUnconfirmed; // -maeon-allow-unconfirmed=, empty when not given
};

} // namespace targets
} // namespace clang
#endif // LLVM_CLANG_LIB_BASIC_TARGETS_AEON_H
