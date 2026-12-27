//===----------------------------------------------------------------------===//
//
// Part of the LLVM Project, under the Apache License v2.0 with LLVM Exceptions.
// See https://llvm.org/LICENSE.txt for license information.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

#ifndef AEON_ISELLOWERING_H
#define AEON_ISELLOWERING_H

#include "Aeon.h"
#include "llvm/CodeGen/SelectionDAG.h"
#include "llvm/CodeGen/TargetLowering.h"

namespace llvm {
class AeonSubtarget;

namespace AeonISD {
enum NodeType : unsigned {
  FIRST_NUMBER = ISD::BUILTIN_OP_END,
  CALL,     // chain, callee, argument registers..., regmask, glue
  RET_GLUE, // chain, result registers..., glue
  HI,       // _hi(sym)  -> bg.movhi
  LO,       // lo(sym)   -> signed low half of an addi or a displacement
  BR_CC,    // chain, cc, lhs, rhs (register or small immediate), target
  SELECT_CC // cc, lhs, rhs, true value, false value
};
} // namespace AeonISD

class AeonTargetLowering : public TargetLowering {
public:
  AeonTargetLowering(const TargetMachine &TM, const AeonSubtarget &STI);

  const char *getTargetNodeName(unsigned Opcode) const override;
  EVT getSetCCResultType(const DataLayout &DL, LLVMContext &Context, EVT VT) const override { return MVT::i32; }
  SDValue LowerOperation(SDValue Op, SelectionDAG &DAG) const override;
  void ReplaceNodeResults(SDNode *N, SmallVectorImpl<SDValue> &Results, SelectionDAG &DAG) const override;

  SDValue LowerFormalArguments(SDValue Chain, CallingConv::ID CallConv, bool IsVarArg,
                               const SmallVectorImpl<ISD::InputArg> &Ins, const SDLoc &DL, SelectionDAG &DAG,
                               SmallVectorImpl<SDValue> &InVals) const override;
  SDValue LowerCall(CallLoweringInfo &CLI, SmallVectorImpl<SDValue> &InVals) const override;
  bool CanLowerReturn(CallingConv::ID CallConv, MachineFunction &MF, bool IsVarArg,
                      const SmallVectorImpl<ISD::OutputArg> &Outs, LLVMContext &Context, const Type *RetTy) const override;
  SDValue LowerReturn(SDValue Chain, CallingConv::ID CallConv, bool IsVarArg, const SmallVectorImpl<ISD::OutputArg> &Outs,
                      const SmallVectorImpl<SDValue> &OutVals, const SDLoc &DL, SelectionDAG &DAG) const override;

  bool isLegalICmpImmediate(int64_t Imm) const override { return isInt<16>(Imm); }
  bool isLegalAddImmediate(int64_t Imm) const override { return isInt<16>(Imm); }
  // loads and stores take one base register plus a displacement, nothing else. The generic default also allows
  // register plus register, so loop strength reduction left `base + index` loops that need an add per access.
  bool isLegalAddressingMode(const DataLayout &DL, const AddrMode &AM, Type *Ty, unsigned AS,
                             Instruction *I = nullptr) const override {
    return !AM.BaseGV && !AM.ScalableOffset && isInt<14>(AM.BaseOffs) &&
           (AM.Scale == 0 || (AM.Scale == 1 && !AM.HasBaseReg));
  }
  // there are shifts with an immediate but a wide mask costs a movhi/ori pair first.
  bool shouldFoldConstantShiftPairToMask(const SDNode *N) const override { return false; }
  bool isTruncateFree(Type *Ty1, Type *Ty2) const override;
  bool isTruncateFree(EVT VT1, EVT VT2) const override;
  // bn.div/bn.divu exist and stock never turns a constant divisor into a reciprocal multiply (which would need the
  // multiply high word, a helper call here): keep the divide.
  bool isIntDivCheap(EVT VT, AttributeList Attr) const override { return true; }
  bool shouldFormOverflowOp(unsigned Opcode, EVT VT, bool MathUsed) const override { return false; }

private:
  SDValue lowerGlobalAddress(SDValue Op, SelectionDAG &DAG) const;
  SDValue lowerExternalSymbol(SDValue Op, SelectionDAG &DAG) const;
  SDValue lowerBR_CC(SDValue Op, SelectionDAG &DAG) const;
  SDValue lowerSETCC(SDValue Op, SelectionDAG &DAG) const;
  SDValue lowerSELECT_CC(SDValue Op, SelectionDAG &DAG) const;
  SDValue lowerMulHigh(SDValue Op, SelectionDAG &DAG) const;
  SDValue lowerVASTART(SDValue Op, SelectionDAG &DAG) const;
  SDValue lowerVAARG(SDValue Op, SelectionDAG &DAG) const;
  SDValue lowerVolatileStore64(SDValue Op, SelectionDAG &DAG) const;
};
} // namespace llvm

#endif
