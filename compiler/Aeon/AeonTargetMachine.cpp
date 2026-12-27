//===----------------------------------------------------------------------===//
//
// Part of the LLVM Project, under the Apache License v2.0 with LLVM Exceptions.
// See https://llvm.org/LICENSE.txt for license information.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

#include "llvm/MC/MCAsmInfo.h"
#include "AeonTargetMachine.h"
#include "Aeon.h"
#include "AeonMachineFunctionInfo.h"
#include "MCTargetDesc/AeonOptions.h"
#include "TargetInfo/AeonTargetInfo.h"
#include "llvm/Analysis/TargetTransformInfo.h"
#include "llvm/CodeGen/BasicTTIImpl.h"
#include "llvm/CodeGen/Passes.h"
#include "llvm/IR/Function.h"
#include "llvm/IR/Instructions.h"
#include "llvm/Pass.h"
#include "llvm/CodeGen/TargetLoweringObjectFileImpl.h"
#include "llvm/CodeGen/TargetPassConfig.h"
#include "llvm/MC/TargetRegistry.h"
#include "llvm/Support/Compiler.h"

using namespace llvm;

extern "C" LLVM_ABI LLVM_EXTERNAL_VISIBILITY void LLVMInitializeAeonTarget() {
  RegisterTargetMachine<AeonTargetMachine> X(getTheAeonTarget());
  PassRegistry &PR = *PassRegistry::getPassRegistry();
  initializeAeonAsmPrinterPass(PR);
  initializeAeonDAGToDAGISelLegacyPass(PR);
}

AeonTargetMachine::AeonTargetMachine(const Target &T, const Triple &TT, StringRef CPU, StringRef FS,
                                     const TargetOptions &Options, std::optional<Reloc::Model> RM,
                                     std::optional<CodeModel::Model> CM, CodeGenOptLevel OL, bool JIT)
    : CodeGenTargetMachineImpl(T, TT.computeDataLayout(), TT, CPU, FS, Options, RM.value_or(Reloc::Static),
                               getEffectiveCodeModel(CM, CodeModel::Small), OL),
      TLOF(std::make_unique<TargetLoweringObjectFileELF>()), Subtarget(TT, CPU, FS, *this) {
  initAsmInfo();
  // The triple and the MC layer say DwarfCFI (initAsmInfo asserts they agree), but T0 code has no unwind tables and the
  // original assembler has no .cfi directives: the code generator prints none.
  const_cast<MCAsmInfo *>(AsmInfo.get())->setExceptionsType(ExceptionHandling::None);
}

AeonTargetMachine::~AeonTargetMachine() = default;

namespace {
// loop strength reduction ranks solutions by register count first by default, which keeps `base + index` loops
// with an add per access (there is no register plus register address). Rank by instructions first, as RISC-V does.
class AeonTTIImpl final : public BasicTTIImplBase<AeonTTIImpl> {
  using BaseT = BasicTTIImplBase<AeonTTIImpl>;
  friend BaseT;
  const AeonSubtarget *ST;
  const TargetLoweringBase *TLI;
  const AeonSubtarget *getST() const { return ST; }
  const TargetLoweringBase *getTLI() const { return TLI; }

public:
  AeonTTIImpl(const AeonTargetMachine *TM, const Function &F)
      : BaseT(TM, F.getDataLayout()), ST(static_cast<const AeonSubtarget *>(TM->getSubtargetImpl(F))),
        TLI(ST->getTargetLowering()) {}
  bool isLSRCostLess(const TargetTransformInfo::LSRCost &A, const TargetTransformInfo::LSRCost &B) const override {
    unsigned RegsA = A.NumRegs + (A.NumBaseAdds != 0), RegsB = B.NumRegs + (B.NumBaseAdds != 0);
    return std::tie(A.Insns, RegsA, A.AddRecCost, A.NumIVMuls, A.NumBaseAdds, A.ScaleCost, A.ImmCost, A.SetupCost) <
           std::tie(B.Insns, RegsB, B.AddRecCost, B.NumIVMuls, B.NumBaseAdds, B.ScaleCost, B.ImmCost, B.SetupCost);
  }
  bool isNumRegsMajorCostOfLSR() const override { return false; }
};
} // namespace

TargetTransformInfo AeonTargetMachine::getTargetTransformInfo(const Function &F) const {
  return TargetTransformInfo(std::make_unique<AeonTTIImpl>(this, F));
}

MachineFunctionInfo *AeonTargetMachine::createMachineFunctionInfo(BumpPtrAllocator &Allocator, const Function &F,
                                                                  const TargetSubtargetInfo *STI) const {
  return AeonMachineFunctionInfo::create<AeonMachineFunctionInfo>(Allocator, F, STI);
}

namespace {
// The ABI only keeps r1 4-aligned, and rounding r1 costs instructions and a
// register, so the natural alignment of 8 of a long long or double is not honoured on the stack: SelectionDAG would otherwise treat the object as 8-aligned
// (known low bits of the frame address, `r1 | 4` for the high word of a 64-bit object) or refuse it as a dynamic allocation.
// Static allocas are capped at the stack alignment before selection. The original compiler keeps r1 8-aligned and gets away with it;
// code that runs at r1 = 4 modulo 8 (stock callers) must stay correct.
// A function with an explicit request (AeonAlignStackAttr, or an alignment above 8, which no type has by itself) is left
// alone: its frame is realigned (AeonFrameLowering).
class AeonCapAllocaAlign : public FunctionPass {
public:
  static char ID;
  AeonCapAllocaAlign() : FunctionPass(ID) {}
  StringRef getPassName() const override { return "AEON cap stack object alignment at the ABI stack alignment"; }
  bool runOnFunction(Function &F) override {
    bool Changed = false;
    if (F.hasFnAttribute(AeonAlignStackAttr))
      return false;
    for (Instruction &I : F.getEntryBlock())
      if (auto *A = dyn_cast<AllocaInst>(&I); A && A->getAlign() > Align(8)) {
        F.addFnAttr(AeonAlignStackAttr);
        return true;
      }
    for (Instruction &I : F.getEntryBlock())
      if (auto *A = dyn_cast<AllocaInst>(&I))
        if (A->getAlign() > Align(4)) {
          A->setAlignment(Align(4));
          Changed = true;
        }
    return Changed;
  }
};
char AeonCapAllocaAlign::ID = 0;

class AeonPassConfig : public TargetPassConfig {
public:
  AeonPassConfig(AeonTargetMachine &TM, PassManagerBase &PM) : TargetPassConfig(TM, PM) {}
  AeonTargetMachine &getAeonTargetMachine() const { return getTM<AeonTargetMachine>(); }
  void addIRPasses() override {
    addPass(new AeonCapAllocaAlign());
    addPass(createAtomicExpandLegacyPass());
    TargetPassConfig::addIRPasses();
  }
  bool addInstSelector() override {
    addPass(createAeonISelDag(getAeonTargetMachine(), getOptLevel()));
    return false;
  }
};
} // namespace

TargetPassConfig *AeonTargetMachine::createPassConfig(PassManagerBase &PM) { return new AeonPassConfig(*this, PM); }
