; The board is required and unknown boards are refused (tiers and the ABI are data of the board)
; RUN: not llc -mtriple=aeon-unknown-elf %s -o /dev/null 2>&1 | FileCheck %s --check-prefix=NONE
; RUN: not llc -mtriple=aeon-unknown-elf -aeon-board=nope %s -o /dev/null 2>&1 | FileCheck %s --check-prefix=BAD
; NONE: -aeon-board=ID is required
; BAD: unknown board 'nope'

define i32 @f() nounwind {
  ret i32 0
}
