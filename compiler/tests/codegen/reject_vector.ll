; Vector values are rejected at the calling convention
; RUN: not llc -mtriple=aeon-unknown-elf -aeon-board=%board %s -o /dev/null 2>&1 | FileCheck %s
; CHECK: AEON code generator: vector values is not supported yet

define <2 x float> @f(<2 x float> %a, <2 x float> %b) {
  %c = fadd <2 x float> %a, %b
  ret <2 x float> %c
}
