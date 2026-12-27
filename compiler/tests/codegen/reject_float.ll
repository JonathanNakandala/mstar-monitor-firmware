; Floating point other than float and double (here fp128) is rejected at the calling convention; float and double are soft float (softfloat.ll)
; RUN: not llc -mtriple=aeon-unknown-elf -aeon-board=%board %s -o /dev/null 2>&1 | FileCheck %s
; CHECK: AEON code generator: floating point values other than float and double is not supported yet

define fp128 @f(fp128 %a, fp128 %b) {
  ret fp128 %a
}
