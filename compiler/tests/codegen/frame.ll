; Frame: static frame objects, large outgoing argument area, memcpy past the inline limit is a call
; RUN: llc -mtriple=aeon-unknown-elf -aeon-board=%board %s -o - | FileCheck %s
; RUN: llc -mtriple=aeon-unknown-elf -aeon-board=%board %s -o %t.s
; RUN: llvm-mc -triple=aeon-unknown-elf -aeon-board=%board -filetype=obj %t.s -o %t.o
; RUN: llc -mtriple=aeon-unknown-elf -aeon-board=%board -filetype=obj %s -o %t2.o

declare void @llvm.memcpy.p0.p0.i32(ptr, ptr, i32, i1)
define void @copy100(ptr %a, ptr %b) nounwind { call void @llvm.memcpy.p0.p0.i32(ptr %a, ptr %b, i32 100, i1 false)
 ret void }
declare void @use(i32,i32,i32,i32,i32,i32,i32,i32,i32,i32)
define void @many() nounwind { call void @use(i32 1,i32 2,i32 3,i32 4,i32 5,i32 6,i32 7,i32 8,i32 9,i32 10)
 ret void }

; CHECK-LABEL: copy100:
; CHECK: bn.addi r5,r0,0x64
; CHECK: bg.jal memcpy
; CHECK: bt.jr r9
; CHECK: .Lfunc_end0:
; CHECK-LABEL: many:
; CHECK: bn.addi r1,r1,-0x14
; CHECK: bn.sw 0x10(r1),r9
; CHECK: bt.movi r3,0xa
; CHECK: bn.sw 0xc(r1),r3
; CHECK: bt.movi r3,0x9
; CHECK: bn.sw 0x8(r1),r3
; CHECK: bt.movi r3,0x8
; CHECK: bn.sw 0x4(r1),r3
; CHECK: bt.movi r3,0x7
; CHECK: bn.sw 0x0(r1),r3
; CHECK: bt.movi r3,0x1
; CHECK: bt.movi r4,0x2
; CHECK: bt.movi r5,0x3
; CHECK: bt.movi r6,0x4
; CHECK: bt.movi r7,0x5
; CHECK: bt.movi r8,0x6
; CHECK: bg.jal use
; CHECK: bn.lwz r9,0x10(r1)
; CHECK: bn.addi r1,r1,0x14
; CHECK: bt.jr r9
; CHECK: .Lfunc_end1:
