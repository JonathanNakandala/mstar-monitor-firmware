; Compare plus branch, select, setcc and loops: one compare form per condition, the flag never leaves the sequence.
; CHECK lines: compare plus bf (-aeon-fuse-branches=0); FUSED lines: the default, one fused compare-and-branch
; RUN: llc -mtriple=aeon-unknown-elf -aeon-board=%board -aeon-fuse-branches=0 %s -o - | FileCheck %s
; RUN: llc -mtriple=aeon-unknown-elf -aeon-board=%board %s -o - | FileCheck --check-prefix=FUSED %s
; RUN: llc -mtriple=aeon-unknown-elf -aeon-board=%board %s -o %t.s
; RUN: llvm-mc -triple=aeon-unknown-elf -aeon-board=%board -filetype=obj %t.s -o %t.o
; RUN: llc -mtriple=aeon-unknown-elf -aeon-board=%board -filetype=obj %s -o %t2.o

define i32 @cmp(i32 %a, i32 %b) nounwind {
entry:
  %c = icmp slt i32 %a, %b
  br i1 %c, label %t, label %f
t:
  ret i32 1
f:
  %d = icmp ugt i32 %a, 10
  %s = select i1 %d, i32 %a, i32 %b
  ret i32 %s
}
@g = global i32 5
declare i32 @ext(i32, i32, i32, i32, i32, i32, i32, i32)
declare void @use(i32, i32, i32, i32, i32, i32, i32)
define i32 @loop(ptr %p, i32 %n) nounwind {
entry:
  br label %l
l:
  %i = phi i32 [0, %entry], [%i2, %l]
  %acc = phi i32 [0, %entry], [%a2, %l]
  %q = getelementptr i8, ptr %p, i32 %i
  %v = load i8, ptr %q
  %w = zext i8 %v to i32
  %a2 = add i32 %acc, %w
  %i2 = add i32 %i, 1
  %c = icmp ult i32 %i2, %n
  br i1 %c, label %l, label %x
x:
  ret i32 %a2
}
define i32 @setcc(i32 %a, i32 %b) nounwind {
  %c = icmp sge i32 %a, %b
  %z = zext i1 %c to i32
  %d = icmp eq i32 %a, 7
  %y = zext i1 %d to i32
  %s = add i32 %z, %y
  ret i32 %s
}

; CHECK-LABEL: cmp:
; CHECK: bn.sfles r4,r3
; CHECK: bn.bf .LBB0_2
; CHECK: bt.movi r3,0x1
; CHECK: bt.jr r9
; CHECK: .LBB0_2:
; CHECK: bn.sfgtui r3,0xa
; CHECK: bn.cmov r3,r3,r4
; CHECK: bt.jr r9
; CHECK: .Lfunc_end0:
; CHECK-LABEL: loop:
; CHECK: bt.mov r5,r3
; CHECK: bt.movi r3,0x0
; CHECK: bt.movi r6,0x0
; CHECK: .LBB1_1:
; CHECK: bn.add r7,r5,r6
; CHECK: bn.lbz r7,0x0(r7)
; CHECK: bt.add r3,r7
; CHECK: bt.addi r6,0x1
; CHECK: bn.sfleu r4,r6
; CHECK: bn.bnf .LBB1_1
; CHECK: bt.jr r9
; CHECK: .Lfunc_end1:
; CHECK-LABEL: setcc:
; CHECK: bn.sfles r4,r3
; CHECK: bn.cmovii r4,0x1,0x0
; CHECK: bn.sfeqi r3,0x7
; CHECK: bn.cmovii r3,0x1,0x0
; CHECK: bt.add r3,r4
; CHECK: bt.jr r9
; CHECK: .Lfunc_end2:
; CHECK-LABEL: g:
; CHECK: .long	5

; FUSED-LABEL: cmp:
; FUSED: bg.bles r4,r3,.LBB0_2
; FUSED-NOT: bn.sfles
; FUSED: .LBB0_2:
; FUSED: bn.sfgtui r3,0xa
; FUSED-LABEL: loop:
; FUSED: .LBB1_1:
; FUSED: bt.addi r6,0x1
; FUSED-NEXT: l.bgtu r4,r6,.LBB1_1
; FUSED-NOT: bn.bnf
; FUSED-LABEL: setcc:
; FUSED: bn.sfles r4,r3
