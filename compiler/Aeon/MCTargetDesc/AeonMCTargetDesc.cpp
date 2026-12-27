//===----------------------------------------------------------------------===//
//
// Part of the LLVM Project, under the Apache License v2.0 with LLVM Exceptions.
// See https://llvm.org/LICENSE.txt for license information.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// AEON R2: registers the MC layer (aeon-llvm/src) with the TargetRegistry, the -aeon-* options,
// and the ELF streamer that gives objects the original layout (e_flags 2, .text/.data/.bss, .abi).
#include "AeonMC.h"
#include "AeonOptions.h"
#include "../TargetInfo/AeonTargetInfo.h"
#include "llvm/MC/MCContext.h"
#include "llvm/MC/MCELFObjectWriter.h"
#include "llvm/MC/MCELFStreamer.h"
#include "llvm/MC/MCObjectFileInfo.h"
#include "llvm/MC/MCSection.h"
#include "llvm/MC/MCSymbol.h"
#include "llvm/MC/TargetRegistry.h"
#include "llvm/Support/CommandLine.h"
#include "llvm/Support/Compiler.h"
#include "llvm/Support/ErrorHandling.h"
#include "llvm/Support/raw_ostream.h"
#include <cstdlib>

using namespace llvm;

static cl::OptionCategory AeonCat("AEON options");
static cl::opt<std::string> OptBoard("aeon-board", cl::desc("board id whose instruction tiers apply (mandatory for assembling)"), cl::cat(AeonCat));
static cl::opt<std::string> OptUnconfirmed("aeon-allow-unconfirmed", cl::desc("admit instruction tiers up to T1, T2 or T3"), cl::cat(AeonCat));
static cl::list<std::string> OptBanned("aeon-allow-banned", cl::desc("admit a banned mnemonic"), cl::cat(AeonCat));
static cl::list<std::string> OptGates("aeon-gate", cl::desc("original option gate, spelled -mNAME (repeatable)"), cl::cat(AeonCat));
static cl::opt<std::string> OptByteOrder("aeon-byte-order", cl::desc("eb | el-ebinst (default) | el"), cl::init("el-ebinst"), cl::cat(AeonCat));
static cl::opt<uint64_t> OptAddr("aeon-addr", cl::desc("address of the start of the section (constant branch targets are absolute)"), cl::init(0), cl::cat(AeonCat));
static cl::opt<std::string> OptReport("aeon-confidence-report", cl::desc("write the unconfirmed forms admitted, as JSON, to FILE at exit"), cl::cat(AeonCat));
static cl::opt<bool> OptNoPolicy("aeon-no-policy", cl::desc("test harness only: admit every form"), cl::Hidden, cl::cat(AeonCat));
static cl::opt<bool> OptGatesOnly("aeon-gates-only", cl::desc("test harness only: apply only the original option gate"), cl::Hidden, cl::cat(AeonCat));

uint64_t llvm::aeonLastDecodeAddr = 0;
bool llvm::aeonUseDecodeAddr = false;

static void writeReport() {
  std::error_code EC;
  raw_fd_ostream F(OptReport, EC);
  F << "{\"unconfirmed\": [";
  const auto &A = aeonPolicy().Admitted;
  for (size_t I = 0; I != A.size(); ++I)
    F << (I ? ", " : "") << '"' << A[I] << '"';
  F << "]}\n";
}

void llvm::aeonApplyOptions(bool Assembling) {
  static bool Done = false;
  AeonPolicy &P = aeonPolicy();
  if (!Done) {
    Done = true;
    if (OptByteOrder == "eb") aeonByteOrder() = {false, false};
    else if (OptByteOrder == "el") aeonByteOrder() = {true, true};
    else if (OptByteOrder == "el-ebinst") aeonByteOrder() = {false, true};
    else reportFatalUsageError("-aeon-byte-order takes eb, el-ebinst or el");
    aeonSectionBase() = OptAddr;
    P.Board = OptBoard;
    P.NoPolicy = OptNoPolicy;
    P.GatesOnly = OptGatesOnly;
    if (!OptUnconfirmed.empty()) {
      if (OptUnconfirmed != "T1" && OptUnconfirmed != "T2" && OptUnconfirmed != "T3")
        reportFatalUsageError("-aeon-allow-unconfirmed takes T1, T2 or T3");
      P.Limit = OptUnconfirmed[1] - '0';
    }
    for (const std::string &B : OptBanned) P.AllowBanned.insert(B);
    for (const std::string &G : OptGates) P.Gates.insert(G);
    if (!OptReport.empty())
      std::atexit(writeReport);
  }
  bool Tiered = Assembling && !P.NoPolicy && !P.GatesOnly;
  if (P.Board.empty() ? Tiered : !aeonBoardKnown(P.Board)) {
    if (P.Board.empty())
      reportFatalUsageError(Twine("-aeon-board=ID is required to assemble (instruction tiers depend on the board). Available boards: ") +
                            aeonBoardList());
    reportFatalUsageError(Twine("unknown board '") + P.Board + "' for -aeon-board. Available boards: " + aeonBoardList());
  }
}

namespace {
class AeonLLVMInstPrinter : public AeonInstPrinter {
public:
  using AeonInstPrinter::AeonInstPrinter;
  void printInst(const MCInst *MI, uint64_t Address, StringRef Annot, const MCSubtargetInfo &STI,
                 raw_ostream &O) override {
    AeonInstPrinter::printInst(MI, aeonUseDecodeAddr ? aeonLastDecodeAddr : Address, Annot, STI, O);
  }
};

// Original object layout: e_flags 2 (R2), .text/.data/.bss always present in this order with a section symbol each, and
// the `.abi N` directive reaching the ELF header.
class AeonELFStreamer : public MCELFStreamer {
public:
  AeonELFStreamer(MCContext &C, std::unique_ptr<MCAsmBackend> TAB, std::unique_ptr<MCObjectWriter> OW,
                  std::unique_ptr<MCCodeEmitter> CE)
      : MCELFStreamer(C, std::move(TAB), std::move(OW), std::move(CE)) {
    getWriter().setELFHeaderEFlags(2);
    aeonAbiHook() = [this](unsigned N) { getWriter().setOverrideABIVersion(static_cast<uint8_t>(N)); };
  }
  void initSections(const MCSubtargetInfo &STI) override {
    MCELFStreamer::initSections(STI);
    const MCObjectFileInfo *MOFI = getContext().getObjectFileInfo();
    switchSection(MOFI->getDataSection());
    switchSection(MOFI->getBSSSection());
    switchSection(MOFI->getTextSection());
    for (MCSection *S : {MOFI->getTextSection(), MOFI->getDataSection(), MOFI->getBSSSection()})
      if (S->getBeginSymbol())
        S->getBeginSymbol()->setUsedInReloc();
  }
};
} // namespace

static MCStreamer *createStreamer(const Triple &, MCContext &C, std::unique_ptr<MCAsmBackend> &&TAB,
                                  std::unique_ptr<MCObjectWriter> &&OW, std::unique_ptr<MCCodeEmitter> &&CE) {
  return new AeonELFStreamer(C, std::move(TAB), std::move(OW), std::move(CE));
}

extern "C" LLVM_ABI LLVM_EXTERNAL_VISIBILITY void LLVMInitializeAeonTargetMC() {
  Target &T = getTheAeonTarget();
  TargetRegistry::RegisterMCAsmInfo(T, [](const MCRegisterInfo &, const Triple &, const MCTargetOptions &O) -> MCAsmInfo * {
    aeonApplyOptions(false);
    return new AeonMCAsmInfo(O);
  });
  TargetRegistry::RegisterMCInstrInfo(T, [] { aeonApplyOptions(false); return createAeonMCInstrInfo(); });
  TargetRegistry::RegisterMCRegInfo(T, [](const Triple &) { return createAeonMCRegisterInfo(); });
  TargetRegistry::RegisterMCSubtargetInfo(T, [](const Triple &TT, StringRef, StringRef) {
    return createAeonMCSubtargetInfo(TT);
  });
  TargetRegistry::RegisterMCCodeEmitter(T, [](const MCInstrInfo &II, MCContext &Ctx) -> MCCodeEmitter * {
    return new AeonMCCodeEmitter(II, *Ctx.getRegisterInfo(), Ctx);
  });
  TargetRegistry::RegisterMCAsmBackend(T, [](const Target &, const MCSubtargetInfo &STI, const MCRegisterInfo &MRI,
                                             const MCTargetOptions &O) -> MCAsmBackend * {
    aeonApplyOptions(false);
    return createAeonAsmBackend(STI, MRI, O);
  });
  TargetRegistry::RegisterMCInstPrinter(T, [](const Triple &, unsigned, const MCAsmInfo &MAI, const MCInstrInfo &MII,
                                              const MCRegisterInfo &MRI) -> MCInstPrinter * {
    return new AeonLLVMInstPrinter(MAI, MII, MRI);
  });
  TargetRegistry::RegisterELFStreamer(T, createStreamer);
}
