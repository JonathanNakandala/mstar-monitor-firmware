; Dynamic stack allocation is rejected (static frame objects are fine, see frame.ll)
; RUN: not llc -mtriple=aeon-unknown-elf -aeon-board=%board %s -o /dev/null 2>&1 | FileCheck %s
; CHECK: AEON: dynamic stack allocation (alloca) is not supported yet

define i32 @f(i32 %n) nounwind {
  %p = alloca i32, i32 %n
  store volatile i32 1, ptr %p
  ret i32 0
}
