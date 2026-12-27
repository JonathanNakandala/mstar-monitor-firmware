# Writes r3 (the first argument, `--arg r3=N`) to the exit port, for the `emu bare` argument and exit-status tests.
# Our own program, T0 forms only.
        .text
_start:
        bg.movhi r5,0xa0ff
        bg.ori   r5,r5,4
        bg.sw    0(r5),r3
.Lhang: bt.j     .Lhang
