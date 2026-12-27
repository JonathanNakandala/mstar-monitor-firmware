# Writes 3 to the exit port, for the `emu run program.elf` exit-status test. Our own program.
        .text
_start:
        bg.movhi r5,0xa0ff
        bt.movi  r3,3
        bg.sw    4(r5),r3
.Lhang: bt.j     .Lhang
