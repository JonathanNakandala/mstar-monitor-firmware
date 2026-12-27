# ABI monitor fixture: reads r2 (clobber-scratch) before anything wrote it. Our own program, T0 forms only.
        .text
_start:
        bn.add   r3,r3,r2
        bt.jr    r9
