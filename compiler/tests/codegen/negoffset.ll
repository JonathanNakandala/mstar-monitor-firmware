; A negative displacement (an unrolled loop addresses base+i-1) used to abort instruction selection (APInt: not an N-bit
; unsigned value) because the offset constant was created unsigned. Narrow form while it fits, wide form beyond.
; RUN: llc -mtriple=aeon-unknown-elf -aeon-board=%board %s -o - | FileCheck %s
; RUN: llc -mtriple=aeon-unknown-elf -aeon-board=%board -filetype=obj %s -o %t.o

; CHECK-LABEL: neg:
; CHECK: bn.lwz {{r[0-9]+}},-0x4(
; CHECK: bn.sw -0x8(
; CHECK: bn.lbz {{r[0-9]+}},-0x1(
; CHECK: bn.sh -0x2(
define i32 @neg(ptr %p, ptr %q, ptr %r) nounwind {
  %a = getelementptr i8, ptr %p, i32 -4
  %v = load i32, ptr %a
  %b = getelementptr i8, ptr %q, i32 -8
  store i32 %v, ptr %b
  %c = getelementptr i8, ptr %r, i32 -1
  %w = load i8, ptr %c
  %z = zext i8 %w to i16
  %d = getelementptr i8, ptr %r, i32 -2
  store i16 %z, ptr %d
  ret i32 %v
}

; CHECK-LABEL: negwide:
; CHECK: bg.lwz {{r[0-9]+}},-0x2000(
define i32 @negwide(ptr %p) nounwind {
  %a = getelementptr i8, ptr %p, i32 -8192
  %v = load i32, ptr %a
  ret i32 %v
}
