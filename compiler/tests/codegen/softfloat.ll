; Soft float: float is one word, double two words (low word first, like an i64); every operation is a runtime call, constants are
; integer immediates, neg and abs are bit operations. Argument registers r3-r8 then the stack, result r3 (r4:r3).
; RUN: llc -mtriple=aeon-unknown-elf -aeon-board=%board %s -o - | FileCheck %s
; RUN: llc -mtriple=aeon-unknown-elf -aeon-board=%board %s -o %t.s
; RUN: llvm-mc -triple=aeon-unknown-elf -aeon-board=%board -filetype=obj %t.s -o %t.o
; RUN: llc -mtriple=aeon-unknown-elf -aeon-board=%board -filetype=obj %s -o %t2.o

; CHECK-LABEL: addf:
; CHECK: bg.jal __addsf3
define float @addf(float %a, float %b) nounwind {
  %c = fadd float %a, %b
  ret float %c
}

; CHECK-LABEL: muld:
; CHECK: bg.jal __muldf3
define double @muld(double %a, double %b) nounwind {
  %c = fmul double %a, %b
  ret double %c
}

; an f32 constant is an integer immediate (1.5 = 0x3fc00000); -a + 1.5 is folded to the subtract 1.5 - a
; CHECK-LABEL: negconst:
; CHECK: bg.movhi r3,0x3fc0
; CHECK: bg.jal __subsf3
define float @negconst(float %a) nounwind {
  %c = fneg float %a
  %d = fadd float %c, 1.5
  ret float %d
}

; neg and abs are bit operations: no call
; CHECK-LABEL: negabs:
; CHECK-NOT: bg.jal
; CHECK: bn.xor
; CHECK-NOT: bg.jal
; CHECK: bt.jr
define float @negabs(float %a) nounwind {
  %c = fneg float %a
  ret float %c
}

; CHECK-LABEL: cmplt:
; CHECK: bg.jal __ltsf2
define i32 @cmplt(float %a, float %b) nounwind {
  %c = fcmp olt float %a, %b
  %r = zext i1 %c to i32
  ret i32 %r
}

; unordered compare is a call of __unorddf2
; CHECK-LABEL: cmpuno:
; CHECK: bg.jal __unorddf2
define i32 @cmpuno(double %a, double %b) nounwind {
  %c = fcmp uno double %a, %b
  %r = zext i1 %c to i32
  ret i32 %r
}

; CHECK-LABEL: conv:
; CHECK: bg.jal __floatsidf
; CHECK: bg.jal __truncdfsf2
; CHECK: bg.jal __fixsfsi
define i32 @conv(i32 %a) nounwind {
  %d = sitofp i32 %a to double
  %f = fptrunc double %d to float
  %i = fptosi float %f to i32
  ret i32 %i
}

; CHECK-LABEL: unsigned:
; CHECK: bg.jal __fixunssfsi
; CHECK: bg.jal __floatunsidf
define double @unsigned(float %a, i32 %b) nounwind {
  %i = fptoui float %a to i32
  %j = add i32 %i, %b
  %d = uitofp i32 %j to double
  ret double %d
}

; a double split between r8 and the stack (no pair alignment): the fifth argument is the float in r7, the double takes r8 and 0(sp)
; CHECK-LABEL: split:
; CHECK: bn.lwz r{{[0-9]+}},0x{{[0-9a-f]+}}(r1)
define double @split(float %a, double %b, double %c, double %d) nounwind {
  %x = fpext float %a to double
  %s = fadd double %x, %d
  ret double %s
}

; a float load and store are word accesses
; CHECK-LABEL: ldst:
; CHECK: bn.lwz
; CHECK: bn.sw
define void @ldst(ptr %p, ptr %q) nounwind {
  %v = load float, ptr %p
  store float %v, ptr %q
  ret void
}
