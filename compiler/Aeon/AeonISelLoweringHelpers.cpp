//===----------------------------------------------------------------------===//
//
// Part of the LLVM Project, under the Apache License v2.0 with LLVM Exceptions.
// See https://llvm.org/LICENSE.txt for license information.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// AEON R2 lowering, part two: helper calls (32x32 multiply high word, 64-bit multiply) and va_start.
//
// Helper names are ours (runtime in compiler/runtime): __muldi3 is the stock-compatible 64-bit multiply
// (low 64 bits of the product), __umulhisi3 returns the high 32 bits of an unsigned 32x32 product. bn.mulu, bg.muli and
// bg.mfspr1 stay banned, so the multiply high word is never an instruction.
#include "AeonAbi.h"
#include "AeonISelLowering.h"
#include "AeonMachineFunctionInfo.h"
#include "llvm/CodeGen/MachineFunction.h"

using namespace llvm;

static SDValue helperCall(SelectionDAG &DAG, const TargetLowering &TLI, const SDLoc &DL, const char *Name, EVT RetVT,
                          ArrayRef<SDValue> Ops) {
  LLVMContext &Ctx = *DAG.getContext();
  TargetLowering::ArgListTy Args;
  for (SDValue Op : Ops) {
    Args.emplace_back(Op, Op.getValueType().getTypeForEVT(Ctx));
  }
  TargetLowering::CallLoweringInfo CLI(DAG);
  CLI.setDebugLoc(DL)
      .setChain(DAG.getEntryNode())
      .setLibCallee(CallingConv::C, RetVT.getTypeForEVT(Ctx), DAG.getExternalSymbol(Name, TLI.getPointerTy(DAG.getDataLayout())),
                    std::move(Args))
      .setDiscardResult(false);
  return TLI.LowerCallTo(CLI).first;
}

// MULHU, MULHS, UMUL_LOHI and SMUL_LOHI on i32. The signed high word is the unsigned one minus a*(b<0) and b*(a<0).
SDValue AeonTargetLowering::lowerMulHigh(SDValue Op, SelectionDAG &DAG) const {
  SDLoc DL(Op);
  SDValue A = Op.getOperand(0), B = Op.getOperand(1);
  bool Signed = Op.getOpcode() == ISD::MULHS || Op.getOpcode() == ISD::SMUL_LOHI;
  SDValue Hi = helperCall(DAG, *this, DL, "__umulhisi3", MVT::i32, {A, B});
  if (Signed) {
    SDValue Sh = DAG.getConstant(31, DL, MVT::i32);
    SDValue FixA = DAG.getNode(ISD::AND, DL, MVT::i32, DAG.getNode(ISD::SRA, DL, MVT::i32, A, Sh), B);
    SDValue FixB = DAG.getNode(ISD::AND, DL, MVT::i32, DAG.getNode(ISD::SRA, DL, MVT::i32, B, Sh), A);
    Hi = DAG.getNode(ISD::SUB, DL, MVT::i32, DAG.getNode(ISD::SUB, DL, MVT::i32, Hi, FixA), FixB);
  }
  if (Op.getOpcode() == ISD::MULHU || Op.getOpcode() == ISD::MULHS)
    return Hi;
  return DAG.getMergeValues({DAG.getNode(ISD::MUL, DL, MVT::i32, A, B), Hi}, DL);
}

void AeonTargetLowering::ReplaceNodeResults(SDNode *N, SmallVectorImpl<SDValue> &Results, SelectionDAG &DAG) const {
  if (auto *L = dyn_cast<LoadSDNode>(N)) {
    // The generic split gives both halves the same input chain, and the scheduler then read the high word
    // first. Chain the second word to the first for a volatile load: low word first, as the original compiler and -O0 do.
    // Anything else is left to the generic expansion (nothing pushed).
    if (!L->isVolatile() || L->getMemoryVT() != MVT::i64 || L->getAddressingMode() != ISD::UNINDEXED)
      return;
    SDLoc DL(N);
    SDValue Lo = DAG.getLoad(MVT::i32, DL, L->getChain(), L->getBasePtr(), L->getPointerInfo(), L->getBaseAlign(),
                             L->getMemOperand()->getFlags(), L->getAAInfo());
    SDValue Ptr = DAG.getObjectPtrOffset(DL, L->getBasePtr(), TypeSize::getFixed(4));
    SDValue Hi = DAG.getLoad(MVT::i32, DL, Lo.getValue(1), Ptr, L->getPointerInfo().getWithOffset(4),
                             commonAlignment(L->getBaseAlign(), 4), L->getMemOperand()->getFlags(), L->getAAInfo());
    Results.push_back(DAG.getNode(ISD::BUILD_PAIR, DL, MVT::i64, Lo, Hi));
    Results.push_back(Hi.getValue(1));
    return;
  }
  assert(N->getOpcode() == ISD::MUL && N->getValueType(0) == MVT::i64 && "only the 64-bit multiply is custom here");
  Results.push_back(helperCall(DAG, *this, SDLoc(N), "__muldi3", MVT::i64, {N->getOperand(0), N->getOperand(1)}));
}

// the store side of the volatile 64-bit rule (low word first). An empty result keeps the generic expansion.
SDValue AeonTargetLowering::lowerVolatileStore64(SDValue Op, SelectionDAG &DAG) const {
  auto *S = cast<StoreSDNode>(Op);
  if (!S->isVolatile() || S->isTruncatingStore() || S->getValue().getValueType() != MVT::i64 ||
      S->getAddressingMode() != ISD::UNINDEXED)
    return SDValue();
  SDLoc DL(Op);
  auto Word = [&](unsigned I) {
    return DAG.getNode(ISD::EXTRACT_ELEMENT, DL, MVT::i32, S->getValue(), DAG.getIntPtrConstant(I, DL));
  };
  SDValue Lo = DAG.getStore(S->getChain(), DL, Word(0), S->getBasePtr(), S->getPointerInfo(), S->getBaseAlign(),
                            S->getMemOperand()->getFlags(), S->getAAInfo());
  SDValue Ptr = DAG.getObjectPtrOffset(DL, S->getBasePtr(), TypeSize::getFixed(4));
  return DAG.getStore(Lo, DL, Word(1), Ptr, S->getPointerInfo().getWithOffset(4), commonAlignment(S->getBaseAlign(), 4),
                      S->getMemOperand()->getFlags(), S->getAAInfo());
}

// va_start stores the address of the first unnamed argument (the spilled registers and the stack arguments form one
// contiguous array, see LowerFormalArguments) into the va_list, which is a plain pointer.
SDValue AeonTargetLowering::lowerVASTART(SDValue Op, SelectionDAG &DAG) const {
  MachineFunction &MF = DAG.getMachineFunction();
  auto *FI = MF.getInfo<AeonMachineFunctionInfo>();
  SDLoc DL(Op);
  SDValue Addr = DAG.getFrameIndex(FI->getVarArgsFrameIndex(), MVT::i32);
  const Value *SV = cast<SrcValueSDNode>(Op.getOperand(2))->getValue();
  return DAG.getStore(Op.getOperand(0), DL, Addr, Op.getOperand(1), MachinePointerInfo(SV));
}

// va_arg: every argument takes whole 4-byte slots and is never aligned further (a 64-bit value is two slots, low word
// first, and may start at any slot). The generic expansion rounds the pointer up to the alignment operand, which is the type's ABI
// alignment: 8 for a 64-bit value or double (data layout i64:64), which this ABI must not honour. A 64-bit value reaches
// here as two word-sized VAARGs (the type legalizer splits it), the first still carrying the 8.
SDValue AeonTargetLowering::lowerVAARG(SDValue Op, SelectionDAG &DAG) const {
  SDLoc DL(Op);
  EVT VT = Op.getValueType();
  SDValue Chain = Op.getOperand(0), AP = Op.getOperand(1);
  const Value *SV = cast<SrcValueSDNode>(Op.getOperand(2))->getValue();
  EVT PtrVT = getPointerTy(DAG.getDataLayout());
  SDValue Ptr = DAG.getLoad(PtrVT, DL, Chain, AP, MachinePointerInfo(SV));
  uint64_t Size = alignTo(VT.getStoreSize(), 4);
  SDValue Next = DAG.getNode(ISD::ADD, DL, PtrVT, Ptr, DAG.getConstant(Size, DL, PtrVT));
  SDValue Store = DAG.getStore(Ptr.getValue(1), DL, Next, AP, MachinePointerInfo(SV));
  return DAG.getLoad(VT, DL, Store, Ptr, MachinePointerInfo(), Align(4));
}
