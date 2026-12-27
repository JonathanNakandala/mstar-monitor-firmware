//===- Aeon.cpp - AEON R2 ABI information ---------------------------------===//
//
// Part of the LLVM Project, under the Apache License v2.0 with LLVM Exceptions.
// See https://llvm.org/LICENSE.txt for license information.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//
//
// AEON R2 ABI. The register rules live in the backend. The front end only decides
// what is a word and what is memory:
//   scalars: by value; narrow integers are extended by the caller (signext/zeroext) and in results by the callee;
//   float is one word, double two words (the backend splits them; no pair alignment);
//   aggregates of 1..8 bytes: the memory image as one word or two words (coerced to i32 or {i32, i32});
//   larger aggregates: a pointer to a caller-made copy (not byval: the backend rejects byval); results the same through a
//   hidden pointer;
//   empty aggregates are dropped; va_list is a char pointer, every argument takes whole 4-byte slots (no alignment above 4).
//
//===----------------------------------------------------------------------===//

#include "ABIInfoImpl.h"
#include "TargetInfo.h"
#include "clang/AST/RecursiveASTVisitor.h"

using namespace clang;
using namespace clang::CodeGen;

// In the backend (AeonAbi.cpp).
namespace llvm {
bool aeonBoardHasAbi(StringRef Board);
} // namespace llvm

namespace {
class AeonABIInfo : public DefaultABIInfo {
public:
  AeonABIInfo(CodeGen::CodeGenTypes &CGT) : DefaultABIInfo(CGT) {}

  ABIArgInfo classifyAggregate(QualType Ty) const {
    uint64_t Size = getContext().getTypeSize(Ty);
    if (Size == 0 || isEmptyRecord(getContext(), Ty, true))
      return ABIArgInfo::getIgnore();
    if (Size > 64)
      return getNaturalAlignIndirect(
          Ty, getDataLayout().getAllocaAddrSpace(), /*ByVal=*/false);
    llvm::Type *I32 = llvm::Type::getInt32Ty(getVMContext());
    if (Size <= 32)
      return ABIArgInfo::getDirect(I32);
    return ABIArgInfo::getDirect(llvm::StructType::get(I32, I32));
  }

  ABIArgInfo classify(QualType Ty, bool IsReturn) const {
    Ty = useFirstFieldIfTransparentUnion(Ty);
    if (Ty->isVoidType())
      return ABIArgInfo::getIgnore();
    if (const RecordType *RT = Ty->getAsCanonical<RecordType>()) {
      if (!IsReturn) {
        CGCXXABI::RecordArgABI RAA = getRecordArgABI(RT, getCXXABI());
        if (RAA == CGCXXABI::RAA_Indirect)
          return getNaturalAlignIndirect(
              Ty, getDataLayout().getAllocaAddrSpace(), /*ByVal=*/false);
      }
      if (RT->getDecl()->getDefinitionOrSelf()->hasFlexibleArrayMember())
        return getNaturalAlignIndirect(
            Ty, getDataLayout().getAllocaAddrSpace(), /*ByVal=*/false);
    }
    if (isAggregateTypeForABI(Ty))
      return classifyAggregate(Ty);
    if (const auto *ED = Ty->getAsEnumDecl())
      Ty = ED->getIntegerType();
    // wider than 64 bits (_BitInt): through memory
    if (const auto *EIT = Ty->getAs<BitIntType>())
      if (EIT->getNumBits() > 64)
        return getNaturalAlignIndirect(
            Ty, getDataLayout().getAllocaAddrSpace(), /*ByVal=*/false);
    if (isPromotableIntegerTypeForABI(Ty))
      return ABIArgInfo::getExtend(Ty);
    return ABIArgInfo::getDirect();
  }

  void computeInfo(CGFunctionInfo &FI) const override {
    if (!getCXXABI().classifyReturnType(FI))
      FI.getReturnInfo() = classify(FI.getReturnType(), /*IsReturn=*/true);
    for (auto &I : FI.arguments())
      I.info = classify(I.type, /*IsReturn=*/false);
  }

  RValue EmitVAArg(CodeGenFunction &CGF, Address VAListAddr, QualType Ty,
                   AggValueSlot Slot) const override {
    auto TInfo = getContext().getTypeInfoInChars(Ty);
    // Anything over two words travels as a pointer to a copy, as in an argument list.
    bool Indirect = TInfo.Width > CharUnits::fromQuantity(8);
    return emitVoidPtrVAArg(CGF, VAListAddr, Ty, Indirect, TInfo,
                            CharUnits::fromQuantity(4),
                            /*AllowHigherAlign=*/false, Slot);
  }
};

// Does a type, or a member of it, ask for more than the 4 bytes that the ABI gives the stack? The natural alignment of
// long long and double is not a request.
static bool asksForAlignment(const ASTContext &Ctx, QualType Ty) {
  Ty = Ctx.getBaseElementType(Ty);
  const unsigned Stack = 32;
  if (Ty->isIncompleteType() || Ty->isDependentType() || Ctx.getTypeAlign(Ty) <= Stack)
    return false;
  if (Ctx.isAlignmentRequired(Ty))
    return true;
  if (const auto *RD = Ty->getAsRecordDecl())
    for (const FieldDecl *F : RD->getDefinitionOrSelf()->fields())
      if (F->getMaxAlignment() > Stack || asksForAlignment(Ctx, F->getType()))
        return true;
  return false;
}

// Finds a local variable, parameter or temporary value that asks for alignment.
class AlignmentFinder : public RecursiveASTVisitor<AlignmentFinder> {
  const ASTContext &Ctx;

public:
  bool Found = false;
  explicit AlignmentFinder(const ASTContext &Ctx) : Ctx(Ctx) {}
  bool VisitVarDecl(VarDecl *D) {
    Found |= !D->hasGlobalStorage() && (D->getMaxAlignment() > 32 || asksForAlignment(Ctx, D->getType()));
    return !Found;
  }
  bool VisitExpr(Expr *E) {
    Found |= E->getType()->isRecordType() && asksForAlignment(Ctx, E->getType());
    return !Found;
  }
};

class AeonTargetCodeGenInfo : public TargetCodeGenInfo {
public:
  AeonTargetCodeGenInfo(CodeGen::CodeGenTypes &CGT)
      : TargetCodeGenInfo(std::make_unique<AeonABIInfo>(CGT)) {}

  // The backend realigns the frame of a function with this attribute (AeonFrameLowering.cpp). It is set here because only
  // the source tells a request from the natural alignment of a type.
  void setTargetAttributes(const Decl *D, llvm::GlobalValue *GV,
                           CodeGen::CodeGenModule &CGM) const override {
    const auto *FD = dyn_cast_or_null<FunctionDecl>(D);
    auto *Fn = dyn_cast<llvm::Function>(GV);
    if (!FD || !Fn || Fn->isDeclaration() || !FD->hasBody())
      return;
    AlignmentFinder Finder(CGM.getContext());
    Finder.TraverseDecl(const_cast<FunctionDecl *>(FD->getDefinition()));
    if (Finder.Found)
      Fn->addFnAttr("aeon-align-stack");
  }
};
} // end anonymous namespace

std::unique_ptr<TargetCodeGenInfo>
CodeGen::createAeonTargetCodeGenInfo(CodeGenModule &CGM) {
  // Checked here, not in validateTarget: preprocessing and assembling do not need the calling convention.
  const std::string &Board = CGM.getTarget().getTargetOpts().AeonBoard;
  if (!Board.empty() && !llvm::aeonBoardHasAbi(Board)) {
    DiagnosticsEngine &Diags = CGM.getDiags();
    Diags.Report(Diags.getCustomDiagID(DiagnosticsEngine::Error,
        "-maeon-board=%0: no code can be generated for this board, its calling convention (ABI) is not known"))
        << Board;
  }
  return std::make_unique<AeonTargetCodeGenInfo>(CGM.getTypes());
}
