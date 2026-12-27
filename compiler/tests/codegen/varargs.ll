; Varargs: the argument registers no named argument took are spilled in one block that ends where the caller's stack
; arguments start; va_start points at the block
; RUN: llc -mtriple=aeon-unknown-elf -aeon-board=%board %s -o - | FileCheck %s
; RUN: llc -mtriple=aeon-unknown-elf -aeon-board=%board %s -o %t.s
; RUN: llvm-mc -triple=aeon-unknown-elf -aeon-board=%board -filetype=obj %t.s -o %t.o
; RUN: llc -mtriple=aeon-unknown-elf -aeon-board=%board -filetype=obj %s -o %t2.o

declare void @llvm.va_start.p0(ptr)

; one named argument: r4..r8 are spilled (20 bytes) below the stack arguments and va_start stores the address of the block
define i32 @first(i32 %n, ...) nounwind {
  %ap = alloca ptr
  call void @llvm.va_start.p0(ptr %ap)
  %v = va_arg ptr %ap, i32
  ret i32 %v
}
; CHECK-LABEL: first:
; CHECK: bn.addi r1,r1,-0x18
; the block (4 + 20 = 24 bytes of frame, block at 4..24) is written from r4..r8 in order: r4 through a copy
; CHECK-DAG: bn.sw 0x8(r1),r5
; CHECK-DAG: bn.sw 0xc(r1),r6
; CHECK-DAG: bn.sw 0x10(r1),r7
; CHECK-DAG: bn.sw 0x14(r1),r8
; CHECK-DAG: bn.addi {{r[0-9]+}},r1,0x4

; three named arguments: only r6..r8
define i32 @third(i32 %a, i32 %b, i32 %c, ...) nounwind {
  %ap = alloca ptr
  call void @llvm.va_start.p0(ptr %ap)
  %v = va_arg ptr %ap, i32
  ret i32 %v
}
; CHECK-LABEL: third:
; CHECK: bn.addi r1,r1,-0x10
; CHECK-DAG: bn.sw 0x8(r1),r7
; CHECK-DAG: bn.sw 0xc(r1),r8
; CHECK-DAG: bn.addi {{r[0-9]+}},r1,0x4
; CHECK-NOT: bn.sw 0x10(r1)
