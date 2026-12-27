//===----------------------------------------------------------------------===//
//
// Part of the LLVM Project, under the Apache License v2.0 with LLVM Exceptions.
// See https://llvm.org/LICENSE.txt for license information.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
// Parts follow LLVM's MSP430 target.
//
//===----------------------------------------------------------------------===//

#include "AeonInstrInfo.h"
#include "Aeon.h"
#include "AeonSubtarget.h"
#include "llvm/MC/MCAsmInfo.h"
#include "llvm/Target/TargetMachine.h"
#include "llvm/CodeGen/MachineFrameInfo.h"
#include "llvm/CodeGen/MachineInstrBuilder.h"
#include "llvm/CodeGen/ISDOpcodes.h"
#include "llvm/Support/CommandLine.h"
#include "llvm/Support/ErrorHandling.h"

using namespace llvm;

#define GET_INSTRINFO_CTOR_DTOR
#include "AeonGenInstrInfo.inc"

void AeonInstrInfo::anchor() {}

AeonInstrInfo::AeonInstrInfo(const AeonSubtarget &STI, const AeonAbi &Abi)
    : AeonGenInstrInfo(STI, RI, Aeon::ADJCALLSTACKDOWN, Aeon::ADJCALLSTACKUP), RI(Abi) {}

// Conditions: only bn.sfeq/sfne/sfles/sfleu/sfgtu exist as register-register T0 forms, so lt, ge, ult and uge swap the
// operands and use the opposite polarity. Immediate forms exist for eq, ne, les, gts, leu, gtu; the lowering turns the
// other four into those (lt c is le c-1), so an immediate plan for them is refused.
bool llvm::aeonCmpPlan(unsigned CC, AeonCmpPlan &P) {
  switch (CC) {
  case ISD::SETEQ:  P = {Aeon::BN_SFEQ, Aeon::BN_SFEQI, Aeon::BG_SFEQI, false, true}; return true;
  case ISD::SETNE:  P = {Aeon::BN_SFNE, Aeon::BN_SFNEI, Aeon::BG_SFNEI, false, true}; return true;
  case ISD::SETLE:  P = {Aeon::BN_SFLES, Aeon::BN_SFLESI, Aeon::BG_SFLESI, false, true}; return true;
  case ISD::SETGT:  P = {Aeon::BN_SFLES, Aeon::BN_SFGTSI, Aeon::BG_SFGTSI, false, false}; return true; // reg: !(a<=b); imm: sfgtsi, set
  case ISD::SETLT:  P = {Aeon::BN_SFLES, 0, 0, true, false}; return true;                              // !(b<=a)
  case ISD::SETGE:  P = {Aeon::BN_SFLES, 0, 0, true, true}; return true;                               // b<=a
  case ISD::SETULE: P = {Aeon::BN_SFLEU, Aeon::BN_SFLEUI, Aeon::BG_SFLEUI, false, true}; return true;
  case ISD::SETUGT: P = {Aeon::BN_SFGTU, Aeon::BN_SFGTUI, Aeon::BG_SFGTUI, false, true}; return true;
  case ISD::SETULT: P = {Aeon::BN_SFLEU, 0, 0, true, false}; return true;
  case ISD::SETUGE: P = {Aeon::BN_SFLEU, 0, 0, true, true}; return true;
  default: return false;
  }
}

// The shortest T0 forms that build a 32-bit constant; the first step reads r0 (or nothing), the second the result so far.
void llvm::aeonImmSteps(uint32_t V, SmallVectorImpl<AeonImmStep> &Steps) {
  int32_t S = static_cast<int32_t>(V);
  uint32_t Hi = V >> 16, Lo = V & 0xffff;
  if (isInt<5>(S))
    Steps.push_back({Aeon::BT_MOVI, false, S});
  else if (isInt<8>(S))
    Steps.push_back({Aeon::BN_ADDI, true, S});
  else if (isUInt<8>(V))
    Steps.push_back({Aeon::BN_ORI, true, S});
  else if (isInt<16>(S))
    Steps.push_back({Aeon::BG_ADDI, true, S});
  else if (isUInt<16>(V))
    Steps.push_back({Aeon::BG_ORI, true, S});
  else {
    Steps.push_back({isUInt<5>(Hi) ? Aeon::BT_MOVHI : Aeon::BG_MOVHI, false, static_cast<int32_t>(Hi)});
    if (Lo)
      Steps.push_back({Lo < 256 ? Aeon::BN_ORI : Aeon::BG_ORI, true, static_cast<int32_t>(Lo)});
  }
}

static cl::opt<bool> FuseBranches("aeon-fuse-branches", cl::init(true),
                                  cl::desc("AEON: emit fused compare-and-branch forms instead of compare plus bf"));
bool llvm::aeonFuseBranches() { return FuseBranches; }

bool llvm::aeonFusedBranch(unsigned CC, bool IsImm, int64_t Imm, AeonFusedBranch &F) {
  if (IsImm) {
    bool Small = Imm >= -4 && Imm <= 3, Mid = Imm >= -16 && Imm <= 15;
    if (!Mid)
      return false;
    switch (CC) {
    case ISD::SETEQ:  F = {Small ? Aeon::BN_BEQI : Aeon::BG_BEQI, false}; return true;
    case ISD::SETNE:  F = {Small ? Aeon::BN_BNEI : Aeon::BG_BNEI, false}; return true;
    case ISD::SETLE:  F = {Small ? Aeon::BN_BLESI : Aeon::BG_BLESI, false}; return true;
    case ISD::SETGT:  F = {Small ? Aeon::BN_BGTSI : Aeon::BG_BGTSI, false}; return true;
    case ISD::SETULE: F = {Small ? Aeon::BN_BLEUI : Aeon::BG_BLEUI, false}; return true;
    case ISD::SETUGT: F = {Small ? Aeon::BN_BGTUI : Aeon::BG_BGTUI, false}; return true;
    default: return false;
    }
  }
  switch (CC) {
  case ISD::SETEQ:  F = {Aeon::BG_BEQ, false}; return true;
  case ISD::SETNE:  F = {Aeon::BG_BNE, false}; return true;
  case ISD::SETLE:  F = {Aeon::BG_BLES, false}; return true;
  case ISD::SETGE:  F = {Aeon::BG_BLES, true}; return true;
  case ISD::SETGT:  F = {Aeon::BG_BGTS, false}; return true;
  case ISD::SETLT:  F = {Aeon::BG_BGTS, true}; return true;
  case ISD::SETULE: F = {Aeon::BG_BLEU, false}; return true;
  case ISD::SETUGE: F = {Aeon::BG_BLEU, true}; return true;
  case ISD::SETUGT: F = {Aeon::BG_BGTU, false}; return true;
  case ISD::SETULT: F = {Aeon::BG_BGTU, true}; return true;
  default: return false;
  }
}

void AeonInstrInfo::copyPhysReg(MachineBasicBlock &MBB, MachineBasicBlock::iterator I, const DebugLoc &DL,
                                Register DestReg, Register SrcReg, bool KillSrc, bool RenamableDest,
                                bool RenamableSrc) const {
  if (!Aeon::GPRRegClass.contains(DestReg, SrcReg))
    aeonFatal("AEON: unsupported register copy");
  BuildMI(MBB, I, DL, get(Aeon::BT_MOV), DestReg).addReg(SrcReg, getKillRegState(KillSrc));
}

void AeonInstrInfo::storeRegToStackSlot(MachineBasicBlock &MBB, MachineBasicBlock::iterator MI, Register SrcReg,
                                        bool isKill, int FI, const TargetRegisterClass *RC, Register VReg,
                                        MachineInstr::MIFlag Flags) const {
  DebugLoc DL;
  if (MI != MBB.end())
    DL = MI->getDebugLoc();
  MachineFunction &MF = *MBB.getParent();
  MachineFrameInfo &MFI = MF.getFrameInfo();
  MachineMemOperand *MMO = MF.getMachineMemOperand(MachinePointerInfo::getFixedStack(MF, FI), MachineMemOperand::MOStore,
                                                   MFI.getObjectSize(FI), MFI.getObjectAlign(FI));
  // bn.sw off(base),src; the frame index elimination widens it to bg.sw when the offset needs it.
  BuildMI(MBB, MI, DL, get(Aeon::BN_SW)).addImm(0).addFrameIndex(FI).addReg(SrcReg, getKillRegState(isKill)).addMemOperand(MMO);
}

void AeonInstrInfo::loadRegFromStackSlot(MachineBasicBlock &MBB, MachineBasicBlock::iterator MI, Register DestReg,
                                         int FI, const TargetRegisterClass *RC, Register VReg, unsigned SubReg,
                                         MachineInstr::MIFlag Flags) const {
  DebugLoc DL;
  if (MI != MBB.end())
    DL = MI->getDebugLoc();
  MachineFunction &MF = *MBB.getParent();
  MachineFrameInfo &MFI = MF.getFrameInfo();
  MachineMemOperand *MMO = MF.getMachineMemOperand(MachinePointerInfo::getFixedStack(MF, FI), MachineMemOperand::MOLoad,
                                                   MFI.getObjectSize(FI), MFI.getObjectAlign(FI));
  BuildMI(MBB, MI, DL, get(Aeon::BN_LWZ), DestReg).addImm(0).addFrameIndex(FI).addMemOperand(MMO);
}

// Size in bytes of the machine instruction as emitted (pseudos: the expansion of AeonAsmPrinter).
unsigned AeonInstrInfo::getInstSizeInBytes(const MachineInstr &MI) const {
  switch (MI.getOpcode()) {
  case TargetOpcode::CFI_INSTRUCTION:
  case TargetOpcode::EH_LABEL:
  case TargetOpcode::IMPLICIT_DEF:
  case TargetOpcode::KILL:
  case TargetOpcode::DBG_VALUE:
  case TargetOpcode::DBG_VALUE_LIST:
  case TargetOpcode::DBG_LABEL:
  case TargetOpcode::PSEUDO_PROBE:
  case TargetOpcode::LIFETIME_START:
  case TargetOpcode::LIFETIME_END:
  case Aeon::ADJCALLSTACKDOWN:
  case Aeon::ADJCALLSTACKUP:
    return 0;
  case TargetOpcode::INLINEASM:
  case TargetOpcode::INLINEASM_BR: {
    const MachineFunction *MF = MI.getParent()->getParent();
    return getInlineAsmLength(MI.getOperand(0).getSymbolName(), MF->getTarget().getMCAsmInfo());
  }
  case TargetOpcode::BUNDLE:
    return getInstBundleSize(MI);
  case Aeon::LI: {
    SmallVector<AeonImmStep, 2> Steps;
    aeonImmSteps(static_cast<uint32_t>(MI.getOperand(1).getImm()), Steps);
    unsigned Bytes = 0;
    for (const AeonImmStep &S : Steps)
      Bytes += get(S.Opc).getSize();
    return Bytes;
  }
  case Aeon::JMP:
    return 3;
  case Aeon::CALL:
    return 4;
  case Aeon::CALLR:
  case Aeon::RET:
    return 2;
  case Aeon::BRCC_RR:
  case Aeon::BRCC_RI: {
    AeonFusedBranch F;
    bool Imm = MI.getOpcode() == Aeon::BRCC_RI;
    if (aeonFuseBranches() &&
        aeonFusedBranch(MI.getOperand(0).getImm(), Imm, Imm ? MI.getOperand(2).getImm() : 0, F))
      return get(F.Opc).getSize(); // before relaxation; the assembler widens a far one
    if (!Imm)
      return 6;
    return (isInt<8>(MI.getOperand(2).getImm()) ? 3 : 4) + 3;
  }
  case Aeon::SELECT_RR:
  case Aeon::SETCC_RR:
    return 6; // sf (3) + bn.bf (3) or bn.cmov / bn.cmovii (3)
  case Aeon::SELECT_RI:
  case Aeon::SETCC_RI: {
    int64_t Imm = MI.getOperand(3).getImm();
    return (isInt<8>(Imm) ? 3 : 4) + 3;
  }
  default:
    return MI.getDesc().getSize();
  }
}

bool AeonInstrInfo::reverseBranchCondition(SmallVectorImpl<MachineOperand> &Cond) const {
  assert(Cond.size() == 3 && "AEON branch conditions have three components (cc, a, b)");
  Cond[0].setImm(ISD::getSetCCInverse(static_cast<ISD::CondCode>(Cond[0].getImm()), MVT::i32));
  return false;
}

static bool isCondBranch(unsigned Opc) { return Opc == Aeon::BRCC_RR || Opc == Aeon::BRCC_RI; }

bool AeonInstrInfo::analyzeBranch(MachineBasicBlock &MBB, MachineBasicBlock *&TBB, MachineBasicBlock *&FBB,
                                  SmallVectorImpl<MachineOperand> &Cond, bool AllowModify) const {
  MachineBasicBlock::iterator I = MBB.end();
  while (I != MBB.begin()) {
    --I;
    if (I->isDebugInstr())
      continue;
    if (!isUnpredicatedTerminator(*I))
      break;
    if (!I->isBranch())
      return true;
    unsigned Opc = I->getOpcode();
    if (Opc == Aeon::JMP) {
      if (!AllowModify) {
        TBB = I->getOperand(0).getMBB();
        continue;
      }
      MBB.erase(std::next(I), MBB.end());
      Cond.clear();
      FBB = nullptr;
      if (MBB.isLayoutSuccessor(I->getOperand(0).getMBB())) {
        TBB = nullptr;
        I->eraseFromParent();
        I = MBB.end();
        continue;
      }
      TBB = I->getOperand(0).getMBB();
      continue;
    }
    if (!isCondBranch(Opc))
      return true;
    if (!Cond.empty())
      return true; // two conditional branches in a row: not analysable
    FBB = TBB;
    TBB = I->getOperand(3).getMBB();
    Cond.push_back(MachineOperand::CreateImm(I->getOperand(0).getImm()));
    Cond.push_back(I->getOperand(1));
    Cond.push_back(I->getOperand(2));
  }
  return false;
}

unsigned AeonInstrInfo::removeBranch(MachineBasicBlock &MBB, int *BytesRemoved) const {
  assert(!BytesRemoved && "code size not handled");
  MachineBasicBlock::iterator I = MBB.end();
  unsigned Count = 0;
  while (I != MBB.begin()) {
    --I;
    if (I->isDebugInstr())
      continue;
    if (I->getOpcode() != Aeon::JMP && !isCondBranch(I->getOpcode()))
      break;
    I->eraseFromParent();
    I = MBB.end();
    ++Count;
  }
  return Count;
}

unsigned AeonInstrInfo::insertBranch(MachineBasicBlock &MBB, MachineBasicBlock *TBB, MachineBasicBlock *FBB,
                                     ArrayRef<MachineOperand> Cond, const DebugLoc &DL, int *BytesAdded) const {
  assert(TBB && "insertBranch must not be told to insert a fallthrough");
  assert((Cond.size() == 3 || Cond.empty()) && "AEON branch conditions have three components");
  assert(!BytesAdded && "code size not handled");
  if (Cond.empty()) {
    assert(!FBB && "Unconditional branch with multiple successors!");
    BuildMI(&MBB, DL, get(Aeon::JMP)).addMBB(TBB);
    return 1;
  }
  const MachineOperand &B = Cond[2];
  MachineInstrBuilder MIB = BuildMI(&MBB, DL, get(B.isReg() ? Aeon::BRCC_RR : Aeon::BRCC_RI)).addImm(Cond[0].getImm());
  MIB.addReg(Cond[1].getReg());
  if (B.isReg())
    MIB.addReg(B.getReg());
  else
    MIB.addImm(B.getImm());
  MIB.addMBB(TBB);
  unsigned Count = 1;
  if (FBB) {
    BuildMI(&MBB, DL, get(Aeon::JMP)).addMBB(FBB);
    ++Count;
  }
  return Count;
}
