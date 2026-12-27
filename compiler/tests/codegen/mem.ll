; Loads and stores: narrow form when the displacement fits, symbols through _hi/lo, MMIO constants through movhi
; RUN: llc -mtriple=aeon-unknown-elf -aeon-board=%board %s -o - | FileCheck %s
; RUN: llc -mtriple=aeon-unknown-elf -aeon-board=%board %s -o %t.s
; RUN: llvm-mc -triple=aeon-unknown-elf -aeon-board=%board -filetype=obj %t.s -o %t.o
; RUN: llc -mtriple=aeon-unknown-elf -aeon-board=%board -filetype=obj %s -o %t2.o

@g = global i32 5
define i32 @mem(ptr %p, i8 %v) nounwind {
  %1 = load i32, ptr %p
  %q = getelementptr i32, ptr %p, i32 4
  store i32 %1, ptr %q
  %2 = load i8, ptr %p
  %3 = zext i8 %2 to i32
  %4 = load i16, ptr %p
  %5 = sext i16 %4 to i32
  %6 = add i32 %3, %5
  store i8 %v, ptr %p
  %7 = load i32, ptr @g
  %8 = add i32 %6, %7
  store i32 0, ptr @g
  ret i32 %8
}
define void @mmio(i32 %v) nounwind {
  store volatile i32 %v, ptr inttoptr (i32 4026531840 to ptr)
  ret void
}
declare i32 @ext(i32, i32, i32, i32, i32, i32, i32, i32)

; CHECK-LABEL: mem:
; CHECK: bn.lwz r5,0x0(r3)
; CHECK: bn.sw 0x10(r3),r5
; CHECK: bn.lbz r5,0x0(r3)
; CHECK: bn.lhs r6,0x0(r3)
; CHECK: bn.sb 0x0(r3),r4
; CHECK: bg.movhi r3,_hi(g)
; CHECK: bg.lwz r4,lo(g)(r3)
; CHECK: bg.sw lo(g)(r3),r0
; CHECK: bn.add r3,r5,r6
; CHECK: bt.add r3,r4
; CHECK: bt.jr r9
; CHECK: .Lfunc_end0:
; CHECK-LABEL: mmio:
; CHECK: bg.movhi r4,0xf000
; CHECK: bg.sw 0x0(r4),r3
; CHECK: bt.jr r9
; CHECK: .Lfunc_end1:
; CHECK-LABEL: g:
; CHECK: .long	5
