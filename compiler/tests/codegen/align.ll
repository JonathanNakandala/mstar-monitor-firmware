; A local that asks for more than the 4 bytes of the ABI: r1 is rounded down, r22 keeps the stack pointer of the caller, stack
; arguments are read through it, and the epilogue restores r1 from it. Without the attribute nothing is realigned.
; RUN: llc -mtriple=aeon-unknown-elf -aeon-board=%board %s -o - | FileCheck %s
; RUN: llc -mtriple=aeon-unknown-elf -aeon-board=%board -O0 %s -o /dev/null
; RUN: llc -mtriple=aeon-unknown-elf -aeon-board=%board -filetype=obj %s -o %t.o

declare void @use(ptr)

define i32 @asks(i32 %a, i32 %b, i32 %c, i32 %d, i32 %e, i32 %f, i32 %g) nounwind "aeon-align-stack" {
  %p = alloca [4 x i8], align 8
  call void @use(ptr %p)
  ret i32 %g
}
; CHECK-LABEL: asks:
; CHECK: bt.mov r[[OLD:[0-9]+]],r1
; CHECK: bg.addi r[[NEW:[0-9]+]],r1,-0x[[N:[0-9a-f]+]]
; CHECK: bn.srli r[[NEW]],r[[NEW]],0x3
; CHECK: bn.slli r[[NEW]],r[[NEW]],0x3
; CHECK: bt.mov r1,r[[NEW]]
; CHECK: bn.sw {{.*}}(r1),r22
; CHECK: bt.mov r22,r[[OLD]]
; CHECK: bg.jal use
; CHECK: bn.lwz r3,0x0(r22)
; CHECK: bt.mov r[[OLD]],r22
; CHECK: bn.lwz r22,{{.*}}(r1)
; CHECK: bt.mov r1,r[[OLD]]
; CHECK: bt.jr r9

; An alignment above 8 is always a request: no type has it by itself.
define void @large() nounwind {
  %p = alloca [4 x i8], align 64
  call void @use(ptr %p)
  ret void
}
; CHECK-LABEL: large:
; CHECK: bn.srli r[[NEW:[0-9]+]],r[[NEW]],0x6
; CHECK: bn.slli r[[NEW]],r[[NEW]],0x6

; The natural alignment of a long long changes nothing.
define void @natural() nounwind {
  %p = alloca i64, align 8
  call void @use(ptr %p)
  ret void
}
; CHECK-LABEL: natural:
; CHECK-NOT: bn.srli
; CHECK-NOT: r22
; CHECK: bt.jr r9
