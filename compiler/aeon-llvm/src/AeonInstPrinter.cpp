//===----------------------------------------------------------------------===//
//
// Part of the LLVM Project, under the Apache License v2.0 with LLVM Exceptions.
// See https://llvm.org/LICENSE.txt for license information.
// SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception
//
//===----------------------------------------------------------------------===//

// Printer: mnemonic, registers as rN/vN, accumulator and queue operands as aN/qN (the original assembler spelling),
// immediates as signed hex (-0x10, 0x4), branch targets as absolute hex addresses.
#include "AeonMC.h"
#include "llvm/ADT/SmallString.h"
#include "llvm/Support/raw_ostream.h"

using namespace llvm;

#define PRINT_ALIAS_INSTR
#include "AeonGenAsmWriter.inc"

void AeonInstPrinter::printRegName(raw_ostream &OS, MCRegister Reg) { OS << getRegisterName(Reg); }

void AeonInstPrinter::printInst(const MCInst *MI, uint64_t Address, StringRef Annot, const MCSubtargetInfo &STI,
                                raw_ostream &O) {
  CurAddress = Address;
  // a relaxable compare-and-branch (the code generator's fused form, marker operand last) is written as the original assembler's
  // `l.X` pseudo so that text output assembles with the same widening as the object path; l.bles/l.bleu do not exist.
  unsigned N = MI->getNumOperands();
  if (N >= 2 && MI->getOperand(N - 1).isImm() && MI->getOperand(N - 1).getImm() == AEON_RELAXABLE_MARK &&
      MI->getOperand(N - 2).isExpr()) { // a decoded word has an immediate target: never rewritten
    SmallString<64> Buf;
    raw_svector_ostream B(Buf);
    printInstruction(MI, Address, STI, B);
    StringRef T = Buf.str();
    size_t At = T.find_first_not_of(" \t");
    StringRef Mn = T.drop_front(At).take_until([](char C) { return C == ' ' || C == '\t'; });
    if (At != StringRef::npos && Mn == "bt.j") {
      // an explicit bt.j is not widened by either assembler; the original assembler's `b.j` starts as bt and widens.
      O << T.take_front(At) << "b." << T.drop_front(At + 3);
    } else if (At != StringRef::npos && Mn.size() > 3 && (Mn.starts_with("bn.") || Mn.starts_with("bg.")) && Mn != "bg.bles" &&
        Mn != "bg.bleu") {
      O << T.take_front(At) << "l." << T.drop_front(At + 3);
    } else {
      O << T;
    }
    printAnnotation(O, Annot);
    return;
  }
  printInstruction(MI, Address, STI, O);
  printAnnotation(O, Annot);
}

void AeonInstPrinter::printOperand(const MCInst *MI, unsigned OpNo, const MCSubtargetInfo &STI, raw_ostream &O) {
  const MCOperand &Op = MI->getOperand(OpNo);
  if (Op.isReg())
    printRegName(O, Op.getReg());
  else if (Op.isImm())
    printImm(MI, OpNo, STI, O);
  else
    MAI.printExpr(O, *Op.getExpr());
}

static void hex(raw_ostream &O, int64_t V) {
  if (V < 0)
    O << "-0x" << Twine::utohexstr(static_cast<uint64_t>(-V));
  else
    O << "0x" << Twine::utohexstr(static_cast<uint64_t>(V));
}

void AeonInstPrinter::printImm(const MCInst *MI, unsigned OpNo, const MCSubtargetInfo &STI, raw_ostream &O) {
  const MCOperand &Op = MI->getOperand(OpNo);
  if (Op.isImm())
    hex(O, Op.getImm());
  else
    printOperand(MI, OpNo, STI, O);
}

void AeonInstPrinter::printTarget(const MCInst *MI, unsigned OpNo, const MCSubtargetInfo &STI, raw_ostream &O) {
  const MCOperand &Op = MI->getOperand(OpNo);
  if (Op.isImm())
    hex(O, static_cast<uint32_t>(CurAddress + Op.getImm())); // 32-bit addresses, as the Rust decoder prints
  else
    printOperand(MI, OpNo, STI, O);
}

void AeonInstPrinter::printAcc(const MCInst *MI, unsigned OpNo, const MCSubtargetInfo &, raw_ostream &O) {
  O << "a" << MI->getOperand(OpNo).getImm();
}

void AeonInstPrinter::printQueue(const MCInst *MI, unsigned OpNo, const MCSubtargetInfo &, raw_ostream &O) {
  O << "q" << MI->getOperand(OpNo).getImm();
}
