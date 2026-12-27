# ABI monitor fixture: calls a helper (which sets r9) and returns through a copy in r23, so r9 is not restored. Our own
# program, T0 forms only.
        .text
_start:
        bt.mov   r23,r9
        bg.jal   .Lhelper
        bt.jr    r23
.Lhelper:
        bn.addi  r3,r3,1
        bt.jr    r9
