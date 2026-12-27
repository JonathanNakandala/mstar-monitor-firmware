# ABI monitor fixture: the stack pointer is 4 lower at return than at entry (4-aligned throughout). Our own program, T0 forms only.
        .text
_start:
        bn.addi  r1,r1,-4
        bt.jr    r9
