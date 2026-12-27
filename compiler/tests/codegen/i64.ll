; 64-bit integers: two words, low word first, no pair alignment; results r4:r3
; RUN: llc -mtriple=aeon-unknown-elf -aeon-board=%board %s -o - | FileCheck %s
; RUN: llc -mtriple=aeon-unknown-elf -aeon-board=%board %s -o %t.s
; RUN: llvm-mc -triple=aeon-unknown-elf -aeon-board=%board -filetype=obj %t.s -o %t.o
; RUN: llc -mtriple=aeon-unknown-elf -aeon-board=%board -filetype=obj %s -o %t2.o

; (i32, i64, i32, i64): r3, r4:r5, r6, r7:r8 -- no even/odd pair alignment; the sum comes back in r4:r3
define i64 @mix(i32 %a, i64 %b, i32 %c, i64 %d) nounwind {
  %x = add i64 %b, %d
  ret i64 %x
}
; CHECK-LABEL: mix:
; CHECK: bt.add r5,r8
; CHECK: bn.add r3,r4,r7
; CHECK: bt.add r4,r5
; CHECK: bt.jr r9

; the sixth argument register and the first stack word hold one i64: r8 low, 0(sp) high
define i64 @split(i32 %a, i32 %b, i32 %c, i32 %d, i32 %e, i64 %g) nounwind {
  ret i64 %g
}
; CHECK-LABEL: split:
; CHECK: bt.mov r3,r8
; CHECK: bn.lwz r4,0x0(r1)

define i64 @callit() nounwind {
  %r = call i64 @split(i32 1, i32 2, i32 3, i32 4, i32 5, i64 81985529216486895)
  ret i64 %r
}
; CHECK-LABEL: callit:
; CHECK: bn.sw 0x0(r1),r3
; CHECK: bg.jal split

; helper calls: 64-bit multiply, divide, remainder (shifts are expanded inline; the runtime still provides the shift helpers)
define i64 @helpers(i64 %a, i64 %b, i32 %n) nounwind {
  %m = mul i64 %a, %b
  %d = udiv i64 %m, %b
  %e = sdiv i64 %d, %a
  %f = srem i64 %e, %b
  %g = urem i64 %f, %a
  ret i64 %g
}
; CHECK-LABEL: helpers:
; CHECK: bg.jal __muldi3
; CHECK: bg.jal __udivdi3
; CHECK: bg.jal __divdi3
; CHECK: bg.jal __moddi3
; CHECK: bg.jal __umoddi3
; CHECK-NOT: bn.mulu

; a result of more than two words is returned through a hidden pointer in the first argument register
define { i32, i32, i32 } @three(i32 %a, i32 %b) nounwind {
  %x = insertvalue { i32, i32, i32 } undef, i32 %b, 0
  %y = insertvalue { i32, i32, i32 } %x, i32 %a, 1
  %z = insertvalue { i32, i32, i32 } %y, i32 7, 2
  ret { i32, i32, i32 } %z
}
; CHECK-LABEL: three:
; CHECK: bn.sw 0x8(r3),r6
; CHECK: bn.sw 0x4(r3),r4
; CHECK: bn.sw 0x0(r3),r5

; a two-word aggregate result is r3 then r4
define { i32, i32 } @pair(i32 %a, i32 %b) nounwind {
  %x = insertvalue { i32, i32 } undef, i32 %b, 0
  %y = insertvalue { i32, i32 } %x, i32 %a, 1
  ret { i32, i32 } %y
}
; CHECK-LABEL: pair:
; CHECK: bt.mov r3,r4
; CHECK: bt.mov r4,r5
