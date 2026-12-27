; The AsmPrinter tier check: a board whose tiers do not admit the T0 forms makes the printer refuse (bare-aeon has no tiers of its own)
; RUN: not llc -mtriple=aeon-unknown-elf -aeon-board=bare-aeon %s -o /dev/null 2>&1 | FileCheck %s
; CHECK: error: {{.*}}board 'bare-aeon': the code needs an instruction that is not confirmed for it: bt.add

define i32 @f(i32 %a, i32 %b) nounwind {
  %c = add i32 %a, %b
  ret i32 %c
}
