# ABI monitor fixture: the stack pointer is 2 lower (not 4-aligned) between two instructions and restored. Our own program, T0 forms only.
        .text
_start:
        bn.addi  r1,r1,-2
        bn.addi  r1,r1,2
        bt.jr    r9
