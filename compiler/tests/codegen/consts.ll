; Constants: simm8 bn.addi, 16-bit bg.movhi + bg.ori, full 32-bit movhi + ori
; RUN: llc -mtriple=aeon-unknown-elf -aeon-board=%board %s -o - | FileCheck %s
; RUN: llc -mtriple=aeon-unknown-elf -aeon-board=%board %s -o %t.s
; RUN: llvm-mc -triple=aeon-unknown-elf -aeon-board=%board -filetype=obj %t.s -o %t.o
; RUN: llc -mtriple=aeon-unknown-elf -aeon-board=%board -filetype=obj %s -o %t2.o

define i32 @consts(i32 %x) nounwind {
  %1 = add i32 %x, 3
  %2 = add i32 %1, 100
  %3 = add i32 %2, 70000
  %4 = xor i32 %3, 305419896
  %5 = add i32 %4, 65536
  ret i32 %5
}
@g = global i32 5
declare i32 @ext(i32, i32, i32, i32, i32, i32, i32, i32)

; CHECK-LABEL: consts:
; CHECK: bt.movhi r4,0x1
; CHECK: bg.ori r4,r4,0x11d7
; CHECK: bt.add r3,r4
; CHECK: bg.movhi r4,0x1234
; CHECK: bg.ori r4,r4,0x5678
; CHECK: bn.xor r3,r3,r4
; CHECK: bt.movhi r4,0x1
; CHECK: bt.add r3,r4
; CHECK: bt.jr r9
; CHECK: .Lfunc_end0:
; CHECK-LABEL: g:
; CHECK: .long	5
