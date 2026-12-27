# ABI monitor fixture: writes r2, calls a helper, then reads r2 (a call clobbers r2, so the read is a violation).
# Our own program, T0 forms only.
        .text
_start:
        bt.mov   r23,r9
        bt.movi  r2,1
        bg.jal   .Lhelper
        bn.add   r3,r3,r2
        bt.mov   r9,r23
        bt.jr    r9
.Lhelper:
        bt.jr    r9
