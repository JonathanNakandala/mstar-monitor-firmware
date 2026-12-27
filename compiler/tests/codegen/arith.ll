; Integer arithmetic, logic and shifts select the T0 forms; small constants use bt.movi / bn.addi
; RUN: llc -mtriple=aeon-unknown-elf -aeon-board=%board %s -o - | FileCheck %s
; RUN: llc -mtriple=aeon-unknown-elf -aeon-board=%board %s -o %t.s
; RUN: llvm-mc -triple=aeon-unknown-elf -aeon-board=%board -filetype=obj %t.s -o %t.o
; RUN: llc -mtriple=aeon-unknown-elf -aeon-board=%board -filetype=obj %s -o %t2.o

define i32 @arith(i32 %a, i32 %b) nounwind {
  %1 = sub i32 %a, %b
  %2 = and i32 %1, %a
  %3 = or i32 %2, %b
  %4 = xor i32 %3, 255
  %5 = shl i32 %4, 3
  %6 = lshr i32 %5, %b
  %7 = ashr i32 %6, 2
  %8 = mul i32 %7, %a
  %9 = add i32 %8, 100
  ret i32 %9
}
@g = global i32 5
declare i32 @ext(i32, i32, i32, i32, i32, i32, i32, i32)

; CHECK-LABEL: arith:
; CHECK: bn.sub r5,r3,r4
; CHECK: bn.and r5,r5,r3
; CHECK: bn.or r5,r5,r4
; CHECK: bn.ori r6,r0,0xff
; CHECK: bn.xor r5,r5,r6
; CHECK: bn.slli r5,r5,0x3
; CHECK: bn.srl r4,r5,r4
; CHECK: bn.srai r4,r4,0x2
; CHECK: bn.mul r3,r4,r3
; CHECK: bn.addi r3,r3,0x64
; CHECK: bt.jr r9
; CHECK: .Lfunc_end0:
; CHECK-LABEL: g:
; CHECK: .long	5
