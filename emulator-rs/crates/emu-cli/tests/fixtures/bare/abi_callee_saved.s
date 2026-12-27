# ABI monitor fixture: returns with r12 changed (callee-saved r10..r22 must be restored). Our own program, T0 forms only.
        .text
_start:
        bt.movi  r12,5
        bt.jr    r9
