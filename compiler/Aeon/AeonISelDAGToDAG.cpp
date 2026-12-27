//===----------------------------------------------------------------------===//
//
// Part of the LLVM Project, under the Apache License v2.0 with LLVM Exceptions.
// See https://llvm.org/LICENSE.txt for license information.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// AEON R2 instruction selection: tablegen patterns (AeonCodeGen.td) plus the address matcher and frame index nodes.
#include "Aeon.h"
#include "AeonSubtarget.h"
#include "AeonTargetMachine.h"
#include "llvm/CodeGen/MachineFrameInfo.h"
#include "llvm/CodeGen/SelectionDAGISel.h"
#include "llvm/IR/GlobalValue.h"
#include "llvm/Support/ErrorHandling.h"

using namespace llvm;

#define DEBUG_TYPE "aeon-isel"
#define PASS_NAME "AEON DAG->DAG Pattern Instruction Selection"

namespace {
class AeonDAGToDAGISel : public SelectionDAGISel {
public:
  AeonDAGToDAGISel() = delete;
  AeonDAGToDAGISel(AeonTargetMachine &TM, CodeGenOptLevel OptLevel) : SelectionDAGISel(TM, OptLevel) {}

private:
#include "AeonGenDAGISel.inc"

  void Select(SDNode *N) override;
  bool SelectInlineAsmMemoryOperand(const SDValue &Op, InlineAsm::ConstraintCode, std::vector<SDValue> &) override {
    return true; // no inline assembly memory operands yet
  }

  // Address kinds: the displacement field of the instruction (signed bits, scale shift) and whether it is a bg form.
  bool selectAddr(SDValue Addr, SDValue &Off, SDValue &Base, unsigned Bits, unsigned Shift, bool Wide);
  bool trySelectMem(SDNode *N);
  bool trySelectMaskByShifts(SDNode *N);
};

class AeonDAGToDAGISelLegacy : public SelectionDAGISelLegacy {
public:
  static char ID;
  AeonDAGToDAGISelLegacy(AeonTargetMachine &TM, CodeGenOptLevel OptLevel)
      : SelectionDAGISelLegacy(ID, std::make_unique<AeonDAGToDAGISel>(TM, OptLevel)) {}
};
} // namespace

char AeonDAGToDAGISelLegacy::ID;
INITIALIZE_PASS(AeonDAGToDAGISelLegacy, DEBUG_TYPE, PASS_NAME, false, false)

FunctionPass *llvm::createAeonISelDag(AeonTargetMachine &TM, CodeGenOptLevel OptLevel) {
  return new AeonDAGToDAGISelLegacy(TM, OptLevel);
}

bool AeonDAGToDAGISel::selectAddr(SDValue Addr, SDValue &Off, SDValue &Base, unsigned Bits, unsigned Shift, bool Wide) {
  SDLoc DL(Addr);
  auto Fits = [&](int64_t V) { return (V & ((int64_t(1) << Shift) - 1)) == 0 && isIntN(Bits, V >> Shift); };
  auto TC = [&](int64_t V) { return CurDAG->getSignedTargetConstant(V, DL, MVT::i32); };
  auto TFI = [&](SDValue V) { return CurDAG->getTargetFrameIndex(cast<FrameIndexSDNode>(V)->getIndex(), MVT::i32); };

  if (isa<FrameIndexSDNode>(Addr)) { // widened later by frame index elimination when the final offset needs it
    Base = TFI(Addr);
    Off = TC(0);
    return true;
  }
  // _hi(sym) + lo(sym): the base is the movhi, the displacement carries the symbol (bg forms only)
  if (Addr.getOpcode() == ISD::ADD && Addr.getOperand(0).getOpcode() == AeonISD::HI &&
      Addr.getOperand(1).getOpcode() == AeonISD::LO) {
    if (!Wide)
      return false;
    Base = Addr.getOperand(0);
    Off = Addr.getOperand(1).getOperand(0);
    return true;
  }
  if (CurDAG->isBaseWithConstantOffset(Addr)) { // add, or an `or` that cannot carry (frame object plus field offset)
    if (auto *C = dyn_cast<ConstantSDNode>(Addr.getOperand(1))) {
      int64_t V = C->getSExtValue();
      if (Fits(V)) {
        Base = isa<FrameIndexSDNode>(Addr.getOperand(0)) ? TFI(Addr.getOperand(0)) : Addr.getOperand(0);
        Off = TC(V);
        return true;
      }
      if (!Wide)
        return false;
    }
  }
  if (auto *C = dyn_cast<ConstantSDNode>(Addr)) { // an absolute address (an MMIO register, a fixed buffer)
    int64_t V = static_cast<int32_t>(C->getZExtValue());
    if (isInt<16>(V) && Fits(V)) {
      Base = CurDAG->getRegister(Aeon::R0, MVT::i32);
      Off = TC(V);
      return true;
    }
    if (!Wide)
      return false;
    int64_t Lo = static_cast<int16_t>(V & 0xffff);
    int64_t Hi = ((V - Lo) >> 16) & 0xffff; // carry adjusted so that Hi << 16 + Lo is the address
    if (Fits(Lo)) {
      Base = SDValue(CurDAG->getMachineNode(Aeon::BG_MOVHI, DL, MVT::i32, TC(Hi)), 0);
      Off = TC(Lo);
      return true;
    }
  }
  Base = Addr;
  Off = TC(0);
  return true;
}

void AeonDAGToDAGISel::Select(SDNode *N) {
  if (N->isMachineOpcode()) {
    N->setNodeId(-1);
    return;
  }
  if (N->getOpcode() == ISD::FrameIndex) {
    SDLoc DL(N);
    SDValue FI = CurDAG->getTargetFrameIndex(cast<FrameIndexSDNode>(N)->getIndex(), MVT::i32);
    CurDAG->SelectNodeTo(N, Aeon::BN_ADDI, MVT::i32, FI, CurDAG->getTargetConstant(0, DL, MVT::i32));
    return;
  }
  if ((N->getOpcode() == ISD::LOAD || N->getOpcode() == ISD::STORE) && trySelectMem(N))
    return;
  if (N->getOpcode() == ISD::AND && trySelectMaskByShifts(N))
    return;
  SelectCode(N);
}

// `and` with a run of ones that no immediate form holds is two immediate shifts (6 bytes) instead of a built
// constant and an `and` (7 or 11). Covered: ones up to bit 31 (clears the low n bits), ones from bit 0 (clears the high
// bits), and the scaled index forms: `(x >> a) & (run from bit n to bit 31 - a)` and `(x << a) & (run that starts at bit a)`.
bool AeonDAGToDAGISel::trySelectMaskByShifts(SDNode *N) {
  auto *C = dyn_cast<ConstantSDNode>(N->getOperand(1));
  if (!C || N->getValueType(0) != MVT::i32)
    return false;
  uint32_t M = static_cast<uint32_t>(C->getZExtValue());
  int32_t S = static_cast<int32_t>(M);
  if (isInt<8>(S) || isUInt<8>(M) || M == 0xffff || !isShiftedMask_32(M))
    return false;
  unsigned Low = llvm::countr_zero(M), High = llvm::countl_zero(M);
  SDValue X = N->getOperand(0);
  SDLoc DL(N);
  auto Shift = [&](unsigned Opc, SDValue V, unsigned By) {
    return SDValue(CurDAG->getMachineNode(Opc, DL, MVT::i32, V, CurDAG->getTargetConstant(By, DL, MVT::i32)), 0);
  };
  SDValue Res;
  if (High == 0) {
    Res = Shift(Aeon::BN_SLLI, Shift(Aeon::BN_SRLI, X, Low), Low);
  } else if (Low == 0) {
    Res = Shift(Aeon::BN_SRLI, Shift(Aeon::BN_SLLI, X, High), High);
  } else {
    bool Right = X.getOpcode() == ISD::SRL, Left = X.getOpcode() == ISD::SHL;
    auto *A = Right || Left ? dyn_cast<ConstantSDNode>(X.getOperand(1)) : nullptr;
    if (!A || High + Low > 31 || !X.hasOneUse())
      return false;
    if (Right && A->getZExtValue() == High) // the run starts at bit Low of an already shifted value
      Res = Shift(Aeon::BN_SLLI, Shift(Aeon::BN_SRLI, X.getOperand(0), High + Low), Low);
    else if (Left && A->getZExtValue() == Low) // (x << low) with the top bits cleared
      Res = Shift(Aeon::BN_SRLI, Shift(Aeon::BN_SLLI, X.getOperand(0), High + Low), High);
    else
      return false;
  }
  ReplaceNode(N, Res.getNode());
  return true;
}

// Loads and stores: pick the narrow (bn) form when the address fits its displacement field, else the wide (bg) form.
bool AeonDAGToDAGISel::trySelectMem(SDNode *N) {
  SDLoc DL(N);
  auto *MN = cast<MemSDNode>(N);
  EVT MemVT = MN->getMemoryVT();
  unsigned Size = MemVT.getStoreSize();
  if (!MemVT.isInteger() || (Size != 1 && Size != 2 && Size != 4))
    return false;
  if (auto *L = dyn_cast<LoadSDNode>(N)) {
    if (L->getAddressingMode() != ISD::UNINDEXED)
      return false;
  } else if (cast<StoreSDNode>(N)->getAddressingMode() != ISD::UNINDEXED) {
    return false;
  }
  // per size: field bits and scale of the narrow and wide forms
  unsigned NBits = Size == 4 ? 6 : Size == 2 ? 7 : 8, WBits = Size == 4 ? 14 : Size == 2 ? 15 : 16;
  unsigned Shift = Size == 4 ? 2 : Size == 2 ? 1 : 0;
  SDValue Off, Base;
  bool Wide = false;
  if (!selectAddr(MN->getBasePtr(), Off, Base, NBits, Shift, false)) {
    Wide = true;
    selectAddr(MN->getBasePtr(), Off, Base, WBits, Shift, true);
  }

  if (auto *LD = dyn_cast<LoadSDNode>(N)) {
    bool Sext = LD->getExtensionType() == ISD::SEXTLOAD;
    bool ExtHalf = false; // bg.lhs is not T0: bg.lhz then bn.exths
    unsigned Opc;
    switch (Size) {
    case 4: Opc = Wide ? Aeon::BG_LWZ : Aeon::BN_LWZ; break;
    case 2:
      if (Sext && !Wide) Opc = Aeon::BN_LHS;
      else { Opc = Wide ? Aeon::BG_LHZ : Aeon::BN_LHZ; ExtHalf = Sext; }
      break;
    default: Opc = Sext ? (Wide ? Aeon::BG_LBS : Aeon::BN_LBS) : (Wide ? Aeon::BG_LBZ : Aeon::BN_LBZ); break;
    }
    MachineSDNode *M = CurDAG->getMachineNode(Opc, DL, MVT::i32, MVT::Other, Off, Base, LD->getChain());
    CurDAG->setNodeMemRefs(M, {LD->getMemOperand()});
    SDValue Res(M, 0);
    if (ExtHalf)
      Res = SDValue(CurDAG->getMachineNode(Aeon::BN_EXTHS, DL, MVT::i32, Res), 0);
    ReplaceUses(SDValue(N, 0), Res);
    ReplaceUses(SDValue(N, 1), SDValue(M, 1));
    CurDAG->RemoveDeadNode(N);
    return true;
  }
  auto *ST = cast<StoreSDNode>(N);
  unsigned Opc = Size == 4 ? (Wide ? Aeon::BG_SW : Aeon::BN_SW)
                           : Size == 2 ? (Wide ? Aeon::BG_SH : Aeon::BN_SH) : (Wide ? Aeon::BG_SB : Aeon::BN_SB);
  SDValue Val = ST->getValue();
  if (isNullConstant(Val))
    Val = CurDAG->getRegister(Aeon::R0, MVT::i32);
  MachineSDNode *M = CurDAG->getMachineNode(Opc, DL, MVT::Other, {Off, Base, Val, ST->getChain()});
  CurDAG->setNodeMemRefs(M, {ST->getMemOperand()});
  ReplaceNode(N, M);
  return true;
}
