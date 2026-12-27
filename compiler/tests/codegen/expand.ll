; Operations without a T0 form are expanded (div, rotate) or become a helper call (64-bit multiply high word)
; RUN: llc -mtriple=aeon-unknown-elf -aeon-board=%board %s -o - | FileCheck %s
; RUN: llc -mtriple=aeon-unknown-elf -aeon-board=%board %s -o %t.s
; RUN: llvm-mc -triple=aeon-unknown-elf -aeon-board=%board -filetype=obj %t.s -o %t.o
; RUN: llc -mtriple=aeon-unknown-elf -aeon-board=%board -filetype=obj %s -o %t2.o

declare void @use(i32, i32, i32, i32, i32, i32, i32)
define i32 @big(i32 %x) nounwind {
  %a = sdiv i32 %x, 7
  %b = urem i32 %x, 9
  %c = add i32 %a, %b
  ret i32 %c
}
define i32 @f(i32 %a, i32 %b) nounwind { %x = zext i32 %a to i64
 %y = zext i32 %b to i64
 %m = mul i64 %x, %y
 %h = lshr i64 %m, 32
 %t = trunc i64 %h to i32
 ret i32 %t }
define i32 @g(i32 %a) nounwind {  %r = call i32 @llvm.fshl.i32(i32 %a, i32 %a, i32 5)
 ret i32 %r }
declare i32 @llvm.fshl.i32(i32,i32,i32)

; CHECK-LABEL: big:
; CHECK: bt.movi r4,0x7
; CHECK: bn.div r4,r3,r4
; CHECK: bt.movi r5,0x9
; CHECK: bn.divu r6,r3,r5
; CHECK: bn.mul r5,r6,r5
; CHECK: bn.sub r3,r3,r5
; CHECK: bt.add r3,r4
; CHECK: bt.jr r9
; CHECK: .Lfunc_end0:
; CHECK-LABEL: f:
; the 64-bit multiply high word is a helper call, never bn.mulu or an inline sequence
; CHECK: bg.jal __umulhisi3
; CHECK-NOT: bn.mulu
; CHECK: bt.jr r9
; CHECK: .Lfunc_end1:
; CHECK-LABEL: g:
; CHECK: bn.srli r4,r3,0x1b
; CHECK: bn.slli r3,r3,0x5
; CHECK: bn.or r3,r3,r4
; CHECK: bt.jr r9
; CHECK: .Lfunc_end2:
