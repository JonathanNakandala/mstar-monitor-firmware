/* Start of every program: set the registers the compiler relies on, clear .bss, call main, exit with its result. */
#include "board.h"

        .section .text._start,"ax",@progbits
        .globl  _start
        .type   _start,@function
_start:
        bg.movhi  r0,0                          /* compiled code reads r0 as zero */
        bg.movhi  r1,hi(__stack_top)
        bg.ori    r1,r1,lo(__stack_top)
        bg.movhi  r3,hi(__bss_start)
        bg.ori    r3,r3,lo(__bss_start)
        bg.movhi  r4,hi(__bss_end)
        bg.ori    r4,r4,lo(__bss_end)
        bt.j      .Lbss_check
.Lbss_word:
        bn.sw     0x0(r3),r0
        bt.addi   r3,0x4
.Lbss_check:
        bg.bne    r3,r4,.Lbss_word
        bg.jal    main
        bg.jal    exit                          /* r3 holds the result of main; exit does not return */
        .size   _start, .-_start

/* Names the board, so that the emulator can choose it and other tools can refuse the file. */
        .section .note.aeon.board,"a",@note
        .p2align 2
        .long   .Lname_end - .Lname
        .long   .Ldesc_end - .Ldesc
        .long   1
.Lname: .asciz  "AEON"
.Lname_end:
        .p2align 2
.Ldesc: .asciz  AEON_BOARD
        .asciz  "emulator only"
.Ldesc_end:
        .p2align 2
