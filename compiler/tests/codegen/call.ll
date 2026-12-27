; Calls: r3-r8 then the stack at 0(sp), r9 saved at N-4, narrow results extended by the callee
; RUN: llc -mtriple=aeon-unknown-elf -aeon-board=%board %s -o - | FileCheck %s
; RUN: llc -mtriple=aeon-unknown-elf -aeon-board=%board %s -o %t.s
; RUN: llvm-mc -triple=aeon-unknown-elf -aeon-board=%board -filetype=obj %t.s -o %t.o
; RUN: llc -mtriple=aeon-unknown-elf -aeon-board=%board -filetype=obj %s -o %t2.o

@g = global i32 5
declare i32 @ext(i32, i32, i32, i32, i32, i32, i32, i32)
define i32 @call(i32 %a) nounwind {
  %r = call i32 @ext(i32 %a, i32 1, i32 2, i32 3, i32 4, i32 5, i32 6, i32 7)
  %s = add i32 %r, 1
  ret i32 %s
}
declare void @use(i32, i32, i32, i32, i32, i32, i32)
define i32 @pressure(i32 %a, i32 %b, i32 %c, i32 %d, i32 %e, i32 %f, i32 %g) nounwind {
  %a1 = mul i32 %a, 3
  %b1 = mul i32 %b, 5
  call void @use(i32 %a, i32 %b, i32 %c, i32 %d, i32 %e, i32 %f, i32 %g)
  %s = add i32 %a1, %b1
  %t = add i32 %s, %c
  %u = add i32 %t, %g
  ret i32 %u
}
define zeroext i8 @narrow(i8 %x, i16 signext %y) nounwind {
  %a = add i8 %x, 1
  ret i8 %a
}
define i32 @callnarrow(i8 %x) nounwind {
  %r = call zeroext i8 @narrow(i8 %x, i16 5)
  %z = zext i8 %r to i32
  ret i32 %z
}
define i32 @indirect(ptr %f, i32 %x) nounwind {
  %r = call i32 %f(i32 %x)
  ret i32 %r
}

; CHECK-LABEL: call:
; CHECK: bn.addi r1,r1,-0xc
; CHECK: bn.sw 0x8(r1),r9
; CHECK: bt.movi r4,0x7
; CHECK: bn.sw 0x4(r1),r4
; CHECK: bt.movi r4,0x6
; CHECK: bn.sw 0x0(r1),r4
; CHECK: bt.movi r4,0x1
; CHECK: bt.movi r5,0x2
; CHECK: bt.movi r6,0x3
; CHECK: bt.movi r7,0x4
; CHECK: bt.movi r8,0x5
; CHECK: bg.jal ext
; CHECK: bt.addi r3,0x1
; CHECK: bn.lwz r9,0x8(r1)
; CHECK: bn.addi r1,r1,0xc
; CHECK: bt.jr r9
; CHECK: .Lfunc_end0:
; CHECK-LABEL: pressure:
; CHECK: bn.addi r1,r1,-0x18
; CHECK: bn.sw 0x14(r1),r9
; CHECK: bn.sw 0x10(r1),r10
; CHECK: bn.sw 0xc(r1),r11
; CHECK: bn.sw 0x8(r1),r12
; CHECK: bn.sw 0x4(r1),r13
; CHECK: bt.mov r10,r5
; CHECK: bt.mov r11,r4
; CHECK: bt.mov r12,r3
; CHECK: bn.lwz r13,0x18(r1)
; CHECK: bn.sw 0x0(r1),r13
; CHECK: bg.jal use
; CHECK: bt.movi r3,0x5
; CHECK: bn.mul r3,r11,r3
; CHECK: bt.movi r4,0x3
; CHECK: bn.mul r4,r12,r4
; CHECK: bt.add r3,r4
; CHECK: bt.add r3,r10
; CHECK: bt.add r3,r13
; CHECK: bn.lwz r13,0x4(r1)
; CHECK: bn.lwz r12,0x8(r1)
; CHECK: bn.lwz r11,0xc(r1)
; CHECK: bn.lwz r10,0x10(r1)
; CHECK: bn.lwz r9,0x14(r1)
; CHECK: bn.addi r1,r1,0x18
; CHECK: bt.jr r9
; CHECK: .Lfunc_end1:
; CHECK-LABEL: narrow:
; CHECK: bt.addi r3,0x1
; CHECK: bn.andi r3,r3,0xff
; CHECK: bt.jr r9
; CHECK: .Lfunc_end2:
; CHECK-LABEL: callnarrow:
; CHECK: bn.addi r1,r1,-0x4
; CHECK: bn.sw 0x0(r1),r9
; CHECK: bt.movi r4,0x5
; CHECK: bg.jal narrow
; CHECK: bn.lwz r9,0x0(r1)
; CHECK: bn.addi r1,r1,0x4
; CHECK: bt.jr r9
; CHECK: .Lfunc_end3:
; CHECK-LABEL: indirect:
; CHECK: bn.addi r1,r1,-0x4
; CHECK: bn.sw 0x0(r1),r9
; CHECK: bt.mov r5,r3
; CHECK: bt.mov r3,r4
; CHECK: bt.jalr r5
; CHECK: bn.lwz r9,0x0(r1)
; CHECK: bn.addi r1,r1,0x4
; CHECK: bt.jr r9
; CHECK: .Lfunc_end4:
; CHECK-LABEL: g:
; CHECK: .long	5
