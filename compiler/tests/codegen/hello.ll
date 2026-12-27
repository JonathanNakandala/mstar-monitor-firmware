; Hello world: bytes of a string constant stored to an MMIO port in a loop (links and runs under emu bare in test_codegen_hello.py)
; RUN: llc -mtriple=aeon-unknown-elf -aeon-board=%board -aeon-fuse-branches=0 %s -o - | FileCheck %s
; RUN: llc -mtriple=aeon-unknown-elf -aeon-board=%board %s -o %t.s
; RUN: llvm-mc -triple=aeon-unknown-elf -aeon-board=%board -filetype=obj %t.s -o %t.o
; RUN: llc -mtriple=aeon-unknown-elf -aeon-board=%board -filetype=obj %s -o %t2.o

@msg = private unnamed_addr constant [14 x i8] c"Hello, world\0A\00"

define void @puts_port(ptr %s) nounwind {
entry:
  br label %loop
loop:
  %p = phi ptr [ %s, %entry ], [ %next, %body ]
  %c = load i8, ptr %p
  %done = icmp eq i8 %c, 0
  br i1 %done, label %out, label %body
body:
  %w = zext i8 %c to i32
  store volatile i32 %w, ptr inttoptr (i32 2701066240 to ptr)
  %next = getelementptr i8, ptr %p, i32 1
  br label %loop
out:
  ret void
}

define i32 @main() nounwind {
  call void @puts_port(ptr @msg)
  ret i32 0
}

define void @_start() nounwind {
  %r = call i32 @main()
  store volatile i32 %r, ptr inttoptr (i32 2701066244 to ptr)
  ret void
}

; CHECK-LABEL: puts_port:
; CHECK: bg.movhi r4,0xa0ff
; CHECK: bn.lbz r5,0x0(r3)
; CHECK: bn.sfeqi r5,0x0
; CHECK: bn.bf .LBB0_3
; CHECK: .LBB0_2:
; CHECK: bg.sw 0x0(r4),r5
; CHECK: bt.addi r3,0x1
; CHECK: bn.lbz r5,0x0(r3)
; CHECK: bn.sfnei r5,0x0
; CHECK: bn.bf .LBB0_2
; CHECK: .LBB0_3:
; CHECK: bt.jr r9
; CHECK: .Lfunc_end0:
; CHECK-LABEL: main:
; CHECK: bn.addi r1,r1,-0x4
; CHECK: bn.sw 0x0(r1),r9
; CHECK: bg.movhi r3,_hi(.Lmsg)
; CHECK: bg.addi r3,r3,lo(.Lmsg)
; CHECK: bg.jal puts_port
; CHECK: bt.movi r3,0x0
; CHECK: bn.lwz r9,0x0(r1)
; CHECK: bn.addi r1,r1,0x4
; CHECK: bt.jr r9
; CHECK: .Lfunc_end1:
; CHECK-LABEL: _start:
; CHECK: bn.addi r1,r1,-0x4
; CHECK: bn.sw 0x0(r1),r9
; CHECK: bg.jal main
; CHECK: bg.movhi r4,0xa0ff
; CHECK: bg.sw 0x4(r4),r3
; CHECK: bn.lwz r9,0x0(r1)
; CHECK: bn.addi r1,r1,0x4
; CHECK: bt.jr r9
; CHECK: .Lfunc_end2:
; CHECK: .Lmsg:
; CHECK: .asciz	"Hello, world\n"
