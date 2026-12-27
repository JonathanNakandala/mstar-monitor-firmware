//===----------------------------------------------------------------------===//
//
// Part of the LLVM Project, under the Apache License v2.0 with LLVM Exceptions.
// See https://llvm.org/LICENSE.txt for license information.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
// Parts follow LLVM's Lanai target.
//
//===----------------------------------------------------------------------===//

// AEON R2 lowering: legal operations, calling convention, compare and branch, addresses. Everything outside the proven
// T0 subset is either expanded into T0 operations or left unlegalised so selection fails with an error.
#include "AeonISelLowering.h"
#include "Aeon.h"
#include "AeonAbi.h"
#include "AeonInstrInfo.h"
#include "AeonMachineFunctionInfo.h"
#include "AeonSubtarget.h"
#include "llvm/CodeGen/CallingConvLower.h"
#include "llvm/CodeGen/MachineFrameInfo.h"
#include "llvm/CodeGen/MachineFunction.h"
#include "llvm/CodeGen/MachineRegisterInfo.h"
#include "llvm/IR/DiagnosticInfo.h"
#include "llvm/IR/Function.h"
#include "llvm/Support/ErrorHandling.h"

using namespace llvm;

#define DEBUG_TYPE "aeon-lower"

AeonTargetLowering::AeonTargetLowering(const TargetMachine &TM, const AeonSubtarget &STI) : TargetLowering(TM, STI) {
  addRegisterClass(MVT::i32, &Aeon::GPRRegClass);
  computeRegisterProperties(STI.getRegisterInfo());
  setStackPointerRegisterToSaveRestore(aeonGpr(STI.getAbi().Sp));
  setBooleanContents(ZeroOrOneBooleanContent);
  setSchedulingPreference(Sched::RegPressure); // source order put loop increments before the access
  setMinFunctionAlignment(Align(2));
  setPrefFunctionAlignment(Align(2));
  setMaxAtomicSizeInBitsSupported(0);
  setMinimumJumpTableEntries(UINT_MAX); // no jump tables: a switch becomes a compare chain

  // Memory: byte, half and word loads and stores; i1 is promoted.
  for (MVT VT : MVT::integer_valuetypes()) {
    setLoadExtAction(ISD::EXTLOAD, VT, MVT::i1, Promote);
    setLoadExtAction(ISD::SEXTLOAD, VT, MVT::i1, Promote);
    setLoadExtAction(ISD::ZEXTLOAD, VT, MVT::i1, Promote);
  }

  // Integer arithmetic of the T0 subset.
  for (unsigned Op : {ISD::SDIVREM, ISD::UDIVREM, ISD::SREM,
                      ISD::UREM, ISD::ROTL, ISD::ROTR, ISD::CTLZ, ISD::CTTZ, ISD::CTPOP, ISD::BSWAP, ISD::BITREVERSE,
                      ISD::SHL_PARTS, ISD::SRL_PARTS, ISD::SRA_PARTS,
                      ISD::ADDC, ISD::ADDE, ISD::SUBC, ISD::SUBE, ISD::SADDO, ISD::UADDO, ISD::SSUBO, ISD::USUBO,
                      ISD::SMULO, ISD::UMULO, ISD::SMIN, ISD::SMAX, ISD::UMIN, ISD::UMAX, ISD::ABS})
    setOperationAction(Op, MVT::i32, Expand);
  // The high word of a 32x32 multiply is a helper call (bn.mulu is banned: the known firmware never executes it). An i64 multiply is one
  // call of __muldi3, chosen through Custom (the type legalizer asks ReplaceNodeResults before it splits the value).
  for (unsigned Op : {ISD::MULHS, ISD::MULHU, ISD::SMUL_LOHI, ISD::UMUL_LOHI})
    setOperationAction(Op, MVT::i32, Custom);
  setOperationAction(ISD::MUL, MVT::i64, Custom);
  // a volatile 64-bit access is two word accesses, low word (lower address) first; see ReplaceNodeResults.
  setOperationAction(ISD::LOAD, MVT::i64, Custom);
  setOperationAction(ISD::STORE, MVT::i64, Custom);
  setMinStackArgumentAlignment(Align(4));
  // 64-bit library calls (the runtime provides them, compiler/runtime). The triple names no OS, so the
  // generic table is empty and each one is declared here.
  setLibcallImpl(RTLIB::MUL_I64, RTLIB::impl___muldi3);
  setLibcallImpl(RTLIB::SHL_I64, RTLIB::impl___ashldi3);
  setLibcallImpl(RTLIB::SRL_I64, RTLIB::impl___lshrdi3);
  setLibcallImpl(RTLIB::SRA_I64, RTLIB::impl___ashrdi3);
  setLibcallImpl(RTLIB::SDIV_I64, RTLIB::impl___divdi3);
  setLibcallImpl(RTLIB::UDIV_I64, RTLIB::impl___udivdi3);
  setLibcallImpl(RTLIB::SREM_I64, RTLIB::impl___moddi3);
  setLibcallImpl(RTLIB::UREM_I64, RTLIB::impl___umoddi3);
  // An expansion of memcpy/memmove/memset past the inline limit (MaxStoresPerMem*, 8 operations, fewer at -Os) is a call to
  // the plain C routines; with no implementation named the selector made a call with no callee name and crashed. The runtime provides
  // them (compiler/runtime).
  setLibcallImpl(RTLIB::MEMCPY, RTLIB::impl_memcpy);
  setLibcallImpl(RTLIB::MEMMOVE, RTLIB::impl_memmove);
  setLibcallImpl(RTLIB::MEMSET, RTLIB::impl_memset);
  // Soft float: no register class holds a float, so the legalizer turns every float operation into integer code or a
  // library call. The names are the libgcc ones and the runtime provides them
  // (compiler/runtime/aeon_rt.ll). Comparison results follow the
  // libgcc convention the generic code expects (eq 0, ne nonzero, lt below 0, le at most 0, gt above 0, ge at least 0, unord nonzero).
  struct SoftFloat { RTLIB::Libcall Call; RTLIB::LibcallImpl Impl; };
  static const SoftFloat SoftFloats[] = {
      {RTLIB::ADD_F32, RTLIB::impl___addsf3}, {RTLIB::SUB_F32, RTLIB::impl___subsf3},
      {RTLIB::MUL_F32, RTLIB::impl___mulsf3}, {RTLIB::DIV_F32, RTLIB::impl___divsf3},
      {RTLIB::ADD_F64, RTLIB::impl___adddf3}, {RTLIB::SUB_F64, RTLIB::impl___subdf3},
      {RTLIB::MUL_F64, RTLIB::impl___muldf3}, {RTLIB::DIV_F64, RTLIB::impl___divdf3},
      {RTLIB::OEQ_F32, RTLIB::impl___eqsf2}, {RTLIB::UNE_F32, RTLIB::impl___nesf2}, {RTLIB::OGE_F32, RTLIB::impl___gesf2},
      {RTLIB::OLT_F32, RTLIB::impl___ltsf2}, {RTLIB::OLE_F32, RTLIB::impl___lesf2}, {RTLIB::OGT_F32, RTLIB::impl___gtsf2},
      {RTLIB::UO_F32, RTLIB::impl___unordsf2},
      {RTLIB::OEQ_F64, RTLIB::impl___eqdf2}, {RTLIB::UNE_F64, RTLIB::impl___nedf2}, {RTLIB::OGE_F64, RTLIB::impl___gedf2},
      {RTLIB::OLT_F64, RTLIB::impl___ltdf2}, {RTLIB::OLE_F64, RTLIB::impl___ledf2}, {RTLIB::OGT_F64, RTLIB::impl___gtdf2},
      {RTLIB::UO_F64, RTLIB::impl___unorddf2},
      {RTLIB::FPEXT_F32_F64, RTLIB::impl___extendsfdf2}, {RTLIB::FPROUND_F64_F32, RTLIB::impl___truncdfsf2},
      {RTLIB::FPTOSINT_F32_I32, RTLIB::impl___fixsfsi}, {RTLIB::FPTOSINT_F32_I64, RTLIB::impl___fixsfdi},
      {RTLIB::FPTOUINT_F32_I32, RTLIB::impl___fixunssfsi}, {RTLIB::FPTOUINT_F32_I64, RTLIB::impl___fixunssfdi},
      {RTLIB::FPTOSINT_F64_I32, RTLIB::impl___fixdfsi}, {RTLIB::FPTOSINT_F64_I64, RTLIB::impl___fixdfdi},
      {RTLIB::FPTOUINT_F64_I32, RTLIB::impl___fixunsdfsi}, {RTLIB::FPTOUINT_F64_I64, RTLIB::impl___fixunsdfdi},
      {RTLIB::SINTTOFP_I32_F32, RTLIB::impl___floatsisf}, {RTLIB::SINTTOFP_I64_F32, RTLIB::impl___floatdisf},
      {RTLIB::UINTTOFP_I32_F32, RTLIB::impl___floatunsisf}, {RTLIB::UINTTOFP_I64_F32, RTLIB::impl___floatundisf},
      {RTLIB::SINTTOFP_I32_F64, RTLIB::impl___floatsidf}, {RTLIB::SINTTOFP_I64_F64, RTLIB::impl___floatdidf},
      {RTLIB::UINTTOFP_I32_F64, RTLIB::impl___floatunsidf}, {RTLIB::UINTTOFP_I64_F64, RTLIB::impl___floatundidf},
  };
  for (const SoftFloat &F : SoftFloats)
    setLibcallImpl(F.Call, F.Impl);
  setOperationAction(ISD::SIGN_EXTEND_INREG, MVT::i1, Expand);
  setOperationAction(ISD::SIGN_EXTEND_INREG, MVT::i8, Legal);
  setOperationAction(ISD::SIGN_EXTEND_INREG, MVT::i16, Legal);

  // Control flow and addresses.
  setOperationAction(ISD::BR_JT, MVT::Other, Expand);
  setOperationAction(ISD::BRCOND, MVT::Other, Expand);
  setOperationAction(ISD::BR_CC, MVT::i32, Custom);
  setOperationAction(ISD::SETCC, MVT::i32, Custom);
  setOperationAction(ISD::SELECT, MVT::i32, Expand);
  setOperationAction(ISD::SELECT_CC, MVT::i32, Custom);
  setOperationAction(ISD::GlobalAddress, MVT::i32, Custom);
  setOperationAction(ISD::ExternalSymbol, MVT::i32, Custom);
  setOperationAction(ISD::BlockAddress, MVT::i32, Expand);
  setOperationAction(ISD::ConstantPool, MVT::i32, Expand);
  setOperationAction(ISD::JumpTable, MVT::i32, Expand);
  setOperationAction(ISD::DYNAMIC_STACKALLOC, MVT::i32, Expand);
  setOperationAction(ISD::STACKSAVE, MVT::Other, Expand);
  setOperationAction(ISD::STACKRESTORE, MVT::Other, Expand);
  setOperationAction(ISD::VASTART, MVT::Other, Custom);
  setOperationAction(ISD::VAARG, MVT::Other, Custom); // slots of 4 bytes whatever the type's alignment (see lowerVAARG)
  setOperationAction(ISD::VACOPY, MVT::Other, Expand);
  setOperationAction(ISD::VAEND, MVT::Other, Expand);
}

const char *AeonTargetLowering::getTargetNodeName(unsigned Opcode) const {
  switch (Opcode) {
  case AeonISD::CALL: return "AeonISD::CALL";
  case AeonISD::RET_GLUE: return "AeonISD::RET_GLUE";
  case AeonISD::HI: return "AeonISD::HI";
  case AeonISD::LO: return "AeonISD::LO";
  case AeonISD::BR_CC: return "AeonISD::BR_CC";
  case AeonISD::SELECT_CC: return "AeonISD::SELECT_CC";
  default: return nullptr;
  }
}

bool AeonTargetLowering::isTruncateFree(Type *Ty1, Type *Ty2) const {
  return Ty1->isIntegerTy() && Ty2->isIntegerTy() && Ty1->getPrimitiveSizeInBits() > Ty2->getPrimitiveSizeInBits();
}
bool AeonTargetLowering::isTruncateFree(EVT VT1, EVT VT2) const {
  return VT1.isInteger() && VT2.isInteger() && VT1.getSizeInBits() > VT2.getSizeInBits();
}

SDValue AeonTargetLowering::LowerOperation(SDValue Op, SelectionDAG &DAG) const {
  switch (Op.getOpcode()) {
  case ISD::GlobalAddress: return lowerGlobalAddress(Op, DAG);
  case ISD::ExternalSymbol: return lowerExternalSymbol(Op, DAG);
  case ISD::BR_CC: return lowerBR_CC(Op, DAG);
  case ISD::SETCC: return lowerSETCC(Op, DAG);
  case ISD::SELECT_CC: return lowerSELECT_CC(Op, DAG);
  case ISD::MULHU: case ISD::MULHS: case ISD::UMUL_LOHI: case ISD::SMUL_LOHI: return lowerMulHigh(Op, DAG);
  case ISD::VASTART: return lowerVASTART(Op, DAG);
  case ISD::VAARG: return lowerVAARG(Op, DAG);
  case ISD::STORE: return lowerVolatileStore64(Op, DAG);
  default: llvm_unreachable("AEON: unexpected custom lowering");
  }
}

// ---------------------------------------------------------------------------------------------------------------------
// Addresses: bg.movhi rd,_hi(sym) then the signed low half in the consuming addi or load/store displacement. The pair is
// chosen here, never in the assembler: a symbol always gets the carry-adjusted high half (_hi) with a signed low half.
SDValue AeonTargetLowering::lowerGlobalAddress(SDValue Op, SelectionDAG &DAG) const {
  auto *N = cast<GlobalAddressSDNode>(Op);
  SDLoc DL(Op);
  EVT VT = Op.getValueType();
  SDValue Hi = DAG.getTargetGlobalAddress(N->getGlobal(), DL, VT, N->getOffset(), AeonII::MO_HI);
  SDValue Lo = DAG.getTargetGlobalAddress(N->getGlobal(), DL, VT, N->getOffset(), AeonII::MO_LO);
  return DAG.getNode(ISD::ADD, DL, VT, DAG.getNode(AeonISD::HI, DL, VT, Hi), DAG.getNode(AeonISD::LO, DL, VT, Lo));
}

SDValue AeonTargetLowering::lowerExternalSymbol(SDValue Op, SelectionDAG &DAG) const {
  auto *N = cast<ExternalSymbolSDNode>(Op);
  SDLoc DL(Op);
  EVT VT = Op.getValueType();
  SDValue Hi = DAG.getTargetExternalSymbol(N->getSymbol(), VT, AeonII::MO_HI);
  SDValue Lo = DAG.getTargetExternalSymbol(N->getSymbol(), VT, AeonII::MO_LO);
  return DAG.getNode(ISD::ADD, DL, VT, DAG.getNode(AeonISD::HI, DL, VT, Hi), DAG.getNode(AeonISD::LO, DL, VT, Lo));
}

// ---------------------------------------------------------------------------------------------------------------------
// Compare. Register-register forms exist for eq, ne, le, leu and gtu (the others swap and invert); immediate forms exist
// for eq, ne, le, gt, leu, gtu with a signed 16 bit immediate (sign extended, so unsigned conditions compare against the
// 32-bit pattern). lt, ge, ult and uge against a constant become le, gt, ule, ugt against the constant minus one.
static void normaliseCompare(SelectionDAG &DAG, const SDLoc &DL, ISD::CondCode &CC, SDValue &LHS, SDValue &RHS) {
  if (isa<ConstantSDNode>(LHS) && !isa<ConstantSDNode>(RHS)) {
    std::swap(LHS, RHS);
    CC = ISD::getSetCCSwappedOperands(CC);
  }
  auto *C = dyn_cast<ConstantSDNode>(RHS);
  if (!C)
    return;
  int64_t V = static_cast<int32_t>(C->getZExtValue());
  switch (CC) {
  case ISD::SETLT:
    if (V != INT32_MIN) { CC = ISD::SETLE; --V; }
    break;
  case ISD::SETGE:
    if (V != INT32_MIN) { CC = ISD::SETGT; --V; }
    break;
  case ISD::SETULT:
    if (static_cast<uint32_t>(V) != 0) { CC = ISD::SETULE; V = static_cast<int32_t>(static_cast<uint32_t>(V) - 1); }
    break;
  case ISD::SETUGE:
    if (static_cast<uint32_t>(V) != 0) { CC = ISD::SETUGT; V = static_cast<int32_t>(static_cast<uint32_t>(V) - 1); }
    break;
  default:
    break;
  }
  RHS = DAG.getConstant(static_cast<uint32_t>(V), DL, MVT::i32);
}

SDValue AeonTargetLowering::lowerBR_CC(SDValue Op, SelectionDAG &DAG) const {
  SDValue Chain = Op.getOperand(0);
  ISD::CondCode CC = cast<CondCodeSDNode>(Op.getOperand(1))->get();
  SDValue LHS = Op.getOperand(2), RHS = Op.getOperand(3), Dest = Op.getOperand(4);
  SDLoc DL(Op);
  normaliseCompare(DAG, DL, CC, LHS, RHS);
  return DAG.getNode(AeonISD::BR_CC, DL, MVT::Other, Chain, DAG.getTargetConstant(CC, DL, MVT::i32), LHS, RHS, Dest);
}

SDValue AeonTargetLowering::lowerSETCC(SDValue Op, SelectionDAG &DAG) const {
  SDValue LHS = Op.getOperand(0), RHS = Op.getOperand(1);
  ISD::CondCode CC = cast<CondCodeSDNode>(Op.getOperand(2))->get();
  SDLoc DL(Op);
  normaliseCompare(DAG, DL, CC, LHS, RHS);
  return DAG.getNode(AeonISD::SELECT_CC, DL, MVT::i32, DAG.getTargetConstant(CC, DL, MVT::i32), LHS, RHS,
                     DAG.getConstant(1, DL, MVT::i32), DAG.getConstant(0, DL, MVT::i32));
}

SDValue AeonTargetLowering::lowerSELECT_CC(SDValue Op, SelectionDAG &DAG) const {
  SDValue LHS = Op.getOperand(0), RHS = Op.getOperand(1), T = Op.getOperand(2), F = Op.getOperand(3);
  ISD::CondCode CC = cast<CondCodeSDNode>(Op.getOperand(4))->get();
  SDLoc DL(Op);
  normaliseCompare(DAG, DL, CC, LHS, RHS);
  return DAG.getNode(AeonISD::SELECT_CC, DL, Op.getValueType(), DAG.getTargetConstant(CC, DL, MVT::i32), LHS, RHS, T, F);
}

// ---------------------------------------------------------------------------------------------------------------------
// Calling convention (aeon-r2 ABI variant from the targets layer): the first words in the argument registers, the rest
// on the stack at 0(sp) upward, one word each; narrow integers occupy a word, extended by the caller (arguments) or the
// callee (results). Floating point (soft float) is an integer of the same size: float one word, double two words (low
// word first, like an i64), and the arithmetic is a runtime call. Struct by value and vectors are rejected with an error.
[[noreturn]] static void unsupported(const char *What) {
  aeonFatal(Twine("AEON code generator: ") + What + " is not supported yet (integers up to 64 bits only)");
}

// The legalizer turns a float into the integer of its size before the calling convention sees it: look at the IR type.
template <typename ArgT> static void rejectFloats(const SmallVectorImpl<ArgT> &Args) {
  for (const ArgT &A : Args)
    if (A.ArgVT.isVector())
      unsupported("vector values");
    else if (A.ArgVT.isFloatingPoint() && A.ArgVT != MVT::f32 && A.ArgVT != MVT::f64)
      unsupported("floating point values other than float and double");
}

static bool assignValue(unsigned ValNo, MVT ValVT, MVT LocVT, CCValAssign::LocInfo LocInfo, ISD::ArgFlagsTy Flags,
                        CCState &State, bool IsArg) {
  // Split pieces are the words of a 64-bit value (low word first): they are assigned like any other word, which gives
  // the recovered ABI (consecutive registers or stack words, no pair alignment, a value may split between r8 and the
  // stack). Varargs need nothing here: unnamed arguments are passed exactly like named ones.
  if (Flags.isByVal() || Flags.isInAlloca() || Flags.isNest())
    unsupported("struct by value (byval): the front end must pass structs of up to 8 bytes as words and larger ones through a pointer");
  if (!LocVT.isInteger() || LocVT.getSizeInBits() > 32)
    unsupported("non-integer or wider than 32 bit pieces");
  if (LocVT != MVT::i32) {
    LocVT = MVT::i32;
    LocInfo = Flags.isSExt() ? CCValAssign::SExt : Flags.isZExt() ? CCValAssign::ZExt : CCValAssign::AExt;
  }
  const AeonAbi &Abi = aeonAbi();
  if (IsArg) {
    for (unsigned N : Abi.Args)
      if (MCRegister R = State.AllocateReg(MCPhysReg(aeonGpr(N)))) {
        State.addLoc(CCValAssign::getReg(ValNo, ValVT, R, LocVT, LocInfo));
        return true;
      }
    unsigned Off = State.AllocateStack(4, Align(4));
    State.addLoc(CCValAssign::getMem(ValNo, ValVT, Off, LocVT, LocInfo));
    return true;
  }
  // Results: r3, and r4 for the second word (a 64-bit result is r4:r3, a two-word struct r3 then r4). Anything larger
  // makes the generic code demote the function to a hidden result pointer in the first argument register.
  for (unsigned N : {Abi.Result, Abi.ResultHi})
    if (MCRegister R = State.AllocateReg(MCPhysReg(aeonGpr(N)))) {
      State.addLoc(CCValAssign::getReg(ValNo, ValVT, R, LocVT, LocInfo));
      return true;
    }
  return false;
}

static bool CC_Aeon(unsigned ValNo, MVT ValVT, MVT LocVT, CCValAssign::LocInfo LocInfo, ISD::ArgFlagsTy Flags, Type *,
                    CCState &State) {
  return !assignValue(ValNo, ValVT, LocVT, LocInfo, Flags, State, true);
}
static bool RetCC_Aeon(unsigned ValNo, MVT ValVT, MVT LocVT, CCValAssign::LocInfo LocInfo, ISD::ArgFlagsTy Flags, Type *,
                       CCState &State) {
  return !assignValue(ValNo, ValVT, LocVT, LocInfo, Flags, State, false);
}

static void checkCallingConv(CallingConv::ID CC) {
  if (CC != CallingConv::C && CC != CallingConv::Fast)
    aeonFatal("AEON code generator: only the C calling convention is supported");
}

SDValue AeonTargetLowering::LowerFormalArguments(SDValue Chain, CallingConv::ID CallConv, bool IsVarArg,
                                                 const SmallVectorImpl<ISD::InputArg> &Ins, const SDLoc &DL,
                                                 SelectionDAG &DAG, SmallVectorImpl<SDValue> &InVals) const {
  checkCallingConv(CallConv);
  MachineFunction &MF = DAG.getMachineFunction();
  MachineFrameInfo &MFI = MF.getFrameInfo();
  MachineRegisterInfo &MRI = MF.getRegInfo();
  rejectFloats(Ins);
  SmallVector<CCValAssign, 16> ArgLocs;
  CCState CCInfo(CallConv, IsVarArg, MF, ArgLocs, *DAG.getContext());
  CCInfo.AnalyzeFormalArguments(Ins, CC_Aeon);

  for (unsigned ArgNo = 0; ArgNo != ArgLocs.size(); ++ArgNo) {
    CCValAssign &VA = ArgLocs[ArgNo];
    SDValue Val;
    if (VA.isRegLoc()) {
      Register VReg = MRI.createVirtualRegister(&Aeon::GPRRegClass);
      MRI.addLiveIn(VA.getLocReg(), VReg);
      Val = DAG.getCopyFromReg(Chain, DL, VReg, MVT::i32);
      // The hidden result pointer (sret, or the one the generic code makes for a result that does not fit r4:r3) is
      // returned in r3 by the callee, as the stock functions do.
      if (Ins[ArgNo].Flags.isSRet())
        MF.getInfo<AeonMachineFunctionInfo>()->setSRetReg(VReg);
    } else {
      int FI = MFI.CreateFixedObject(4, VA.getLocMemOffset(), /*IsImmutable=*/true);
      SDValue FIN = DAG.getFrameIndex(FI, MVT::i32);
      Val = DAG.getLoad(MVT::i32, DL, Chain, FIN, MachinePointerInfo::getFixedStack(MF, FI));
    }
    if (VA.getLocInfo() == CCValAssign::SExt)
      Val = DAG.getNode(ISD::AssertSext, DL, MVT::i32, Val, DAG.getValueType(VA.getValVT()));
    else if (VA.getLocInfo() == CCValAssign::ZExt)
      Val = DAG.getNode(ISD::AssertZext, DL, MVT::i32, Val, DAG.getValueType(VA.getValVT()));
    if (VA.getLocInfo() != CCValAssign::Full)
      Val = DAG.getNode(ISD::TRUNCATE, DL, VA.getValVT(), Val);
    InVals.push_back(Val);
  }
  if (IsVarArg) {
    // Varargs, laid out like the original compiler does (not checked in stock code): the
    // argument registers that no named argument took are spilled in one block that ends exactly where the caller's
    // stack arguments begin, so va_arg walks one array: spilled registers first, then the stack words. With every
    // register named the array is just the stack words after the named ones.
    const AeonAbi &Abi = aeonAbi();
    SmallVector<MCPhysReg, 8> Regs;
    for (unsigned N : Abi.Args)
      Regs.push_back(MCPhysReg(aeonGpr(N)));
    unsigned First = CCInfo.getFirstUnallocated(Regs);
    int FI;
    if (First == Regs.size()) {
      FI = MFI.CreateFixedObject(4, CCInfo.getStackSize(), /*IsImmutable=*/true);
    } else {
      unsigned Left = Regs.size() - First;
      FI = MFI.CreateFixedObject(4 * Left, -int(4 * Left), /*IsImmutable=*/false);
      SmallVector<SDValue, 8> Stores;
      for (unsigned I = 0; I != Left; ++I) {
        Register VReg = MRI.createVirtualRegister(&Aeon::GPRRegClass);
        MRI.addLiveIn(Regs[First + I], VReg);
        SDValue Val = DAG.getCopyFromReg(Chain, DL, VReg, MVT::i32);
        SDValue Addr = DAG.getNode(ISD::ADD, DL, MVT::i32, DAG.getFrameIndex(FI, MVT::i32), DAG.getConstant(4 * I, DL, MVT::i32));
        Stores.push_back(DAG.getStore(Val.getValue(1), DL, Val, Addr, MachinePointerInfo::getFixedStack(MF, FI, 4 * I)));
      }
      Chain = DAG.getNode(ISD::TokenFactor, DL, MVT::Other, Stores);
    }
    MF.getInfo<AeonMachineFunctionInfo>()->setVarArgsFrameIndex(FI);
  }
  return Chain;
}

SDValue AeonTargetLowering::LowerCall(CallLoweringInfo &CLI, SmallVectorImpl<SDValue> &InVals) const {
  SelectionDAG &DAG = CLI.DAG;
  SDLoc &DL = CLI.DL;
  SDValue Chain = CLI.Chain, Callee = CLI.Callee;
  CLI.IsTailCall = false;
  checkCallingConv(CLI.CallConv);
  MachineFunction &MF = DAG.getMachineFunction();
  const AeonAbi &Abi = aeonAbi();

  rejectFloats(CLI.Outs);
  rejectFloats(CLI.Ins);
  SmallVector<CCValAssign, 16> ArgLocs;
  CCState CCInfo(CLI.CallConv, CLI.IsVarArg, MF, ArgLocs, *DAG.getContext());
  CCInfo.AnalyzeCallOperands(CLI.Outs, CC_Aeon);
  unsigned NumBytes = CCInfo.getStackSize();
  Chain = DAG.getCALLSEQ_START(Chain, NumBytes, 0, DL);

  SmallVector<std::pair<unsigned, SDValue>, 6> RegsToPass;
  SmallVector<SDValue, 8> MemOps;
  SDValue Sp;
  for (unsigned I = 0, E = ArgLocs.size(); I != E; ++I) {
    CCValAssign &VA = ArgLocs[I];
    SDValue Arg = CLI.OutVals[I];
    switch (VA.getLocInfo()) {
    case CCValAssign::Full: break;
    case CCValAssign::SExt: Arg = DAG.getNode(ISD::SIGN_EXTEND, DL, MVT::i32, Arg); break;
    case CCValAssign::ZExt: Arg = DAG.getNode(ISD::ZERO_EXTEND, DL, MVT::i32, Arg); break;
    case CCValAssign::AExt:
      // The caller extends narrow arguments (ABI): with no signext attribute use zero extension.
      Arg = DAG.getNode(Abi.CallerExtendsNarrowArgs ? ISD::ZERO_EXTEND : ISD::ANY_EXTEND, DL, MVT::i32, Arg);
      break;
    default: llvm_unreachable("AEON: unexpected argument location info");
    }
    if (VA.isRegLoc()) {
      RegsToPass.push_back({VA.getLocReg(), Arg});
    } else {
      if (!Sp.getNode())
        Sp = DAG.getCopyFromReg(Chain, DL, aeonGpr(Abi.Sp), MVT::i32);
      SDValue Ptr = DAG.getNode(ISD::ADD, DL, MVT::i32, Sp, DAG.getConstant(VA.getLocMemOffset(), DL, MVT::i32));
      MemOps.push_back(DAG.getStore(Chain, DL, Arg, Ptr, MachinePointerInfo::getStack(MF, VA.getLocMemOffset())));
    }
  }
  if (!MemOps.empty())
    Chain = DAG.getNode(ISD::TokenFactor, DL, MVT::Other, MemOps);

  SDValue InGlue;
  for (auto &[Reg, Val] : RegsToPass) {
    Chain = DAG.getCopyToReg(Chain, DL, Reg, Val, InGlue);
    InGlue = Chain.getValue(1);
  }

  if (auto *G = dyn_cast<GlobalAddressSDNode>(Callee))
    Callee = DAG.getTargetGlobalAddress(G->getGlobal(), DL, MVT::i32, G->getOffset());
  else if (auto *S = dyn_cast<ExternalSymbolSDNode>(Callee))
    Callee = DAG.getTargetExternalSymbol(S->getSymbol(), MVT::i32);

  SmallVector<SDValue, 12> Ops{Chain, Callee};
  for (auto &[Reg, Val] : RegsToPass)
    Ops.push_back(DAG.getRegister(Reg, MVT::i32));
  const AeonRegisterInfo *TRI = static_cast<const AeonRegisterInfo *>(MF.getSubtarget().getRegisterInfo());
  Ops.push_back(DAG.getRegisterMask(TRI->getCallPreservedMask(MF, CLI.CallConv)));
  if (InGlue.getNode())
    Ops.push_back(InGlue);
  Chain = DAG.getNode(AeonISD::CALL, DL, DAG.getVTList(MVT::Other, MVT::Glue), Ops);
  InGlue = Chain.getValue(1);
  Chain = DAG.getCALLSEQ_END(Chain, NumBytes, 0, InGlue, DL);
  InGlue = Chain.getValue(1);

  SmallVector<CCValAssign, 4> RVLocs;
  CCState RetInfo(CLI.CallConv, CLI.IsVarArg, MF, RVLocs, *DAG.getContext());
  RetInfo.AnalyzeCallResult(CLI.Ins, RetCC_Aeon);
  for (unsigned I = 0, E = RVLocs.size(); I != E; ++I) {
    CCValAssign &VA = RVLocs[I];
    Chain = DAG.getCopyFromReg(Chain, DL, VA.getLocReg(), MVT::i32, InGlue).getValue(1);
    InGlue = Chain.getValue(2);
    SDValue Val = Chain.getValue(0);
    // The callee extends narrow results; only an explicit attribute lets the caller rely on which way.
    const ISD::InputArg &In = CLI.Ins[I];
    if (VA.getLocInfo() != CCValAssign::Full) {
      if (In.Flags.isSExt())
        Val = DAG.getNode(ISD::AssertSext, DL, MVT::i32, Val, DAG.getValueType(VA.getValVT()));
      else if (In.Flags.isZExt())
        Val = DAG.getNode(ISD::AssertZext, DL, MVT::i32, Val, DAG.getValueType(VA.getValVT()));
      Val = DAG.getNode(ISD::TRUNCATE, DL, VA.getValVT(), Val);
    }
    InVals.push_back(Val);
  }
  return Chain;
}

bool AeonTargetLowering::CanLowerReturn(CallingConv::ID CallConv, MachineFunction &MF, bool IsVarArg,
                                        const SmallVectorImpl<ISD::OutputArg> &Outs, LLVMContext &Context,
                                        const Type *RetTy) const {
  checkCallingConv(CallConv);
  rejectFloats(Outs);
  SmallVector<CCValAssign, 2> RVLocs;
  CCState CCInfo(CallConv, IsVarArg, MF, RVLocs, Context);
  return CCInfo.CheckReturn(Outs, RetCC_Aeon);
}

SDValue AeonTargetLowering::LowerReturn(SDValue Chain, CallingConv::ID CallConv, bool IsVarArg,
                                        const SmallVectorImpl<ISD::OutputArg> &Outs,
                                        const SmallVectorImpl<SDValue> &OutVals, const SDLoc &DL,
                                        SelectionDAG &DAG) const {
  MachineFunction &MF = DAG.getMachineFunction();
  const AeonAbi &Abi = aeonAbi();
  SmallVector<CCValAssign, 2> RVLocs;
  CCState CCInfo(CallConv, IsVarArg, MF, RVLocs, *DAG.getContext());
  CCInfo.AnalyzeReturn(Outs, RetCC_Aeon);

  SDValue Glue;
  SmallVector<SDValue, 4> RetOps{Chain};
  for (unsigned I = 0, E = RVLocs.size(); I != E; ++I) {
    CCValAssign &VA = RVLocs[I];
    SDValue Val = OutVals[I];
    switch (VA.getLocInfo()) {
    case CCValAssign::Full: break;
    case CCValAssign::SExt: Val = DAG.getNode(ISD::SIGN_EXTEND, DL, MVT::i32, Val); break;
    case CCValAssign::ZExt: Val = DAG.getNode(ISD::ZERO_EXTEND, DL, MVT::i32, Val); break;
    case CCValAssign::AExt:
      Val = DAG.getNode(Abi.CalleeExtendsNarrowResults ? ISD::ZERO_EXTEND : ISD::ANY_EXTEND, DL, MVT::i32, Val);
      break;
    default: llvm_unreachable("AEON: unexpected result location info");
    }
    Chain = DAG.getCopyToReg(Chain, DL, VA.getLocReg(), Val, Glue);
    Glue = Chain.getValue(1);
    RetOps.push_back(DAG.getRegister(VA.getLocReg(), MVT::i32));
  }
  if (Register SRet = MF.getInfo<AeonMachineFunctionInfo>()->getSRetReg()) {
    SDValue Ptr = DAG.getCopyFromReg(Chain, DL, SRet, MVT::i32);
    Chain = DAG.getCopyToReg(Chain, DL, aeonGpr(Abi.Result), Ptr, Glue);
    Glue = Chain.getValue(1);
    RetOps.push_back(DAG.getRegister(aeonGpr(Abi.Result), MVT::i32));
  }
  RetOps[0] = Chain;
  if (Glue.getNode())
    RetOps.push_back(Glue);
  return DAG.getNode(AeonISD::RET_GLUE, DL, MVT::Other, RetOps);
}
