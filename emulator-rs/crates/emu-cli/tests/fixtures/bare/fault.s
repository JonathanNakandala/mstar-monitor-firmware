# Store to an address that no region covers (0x30000000), for the `emu bare` fault test. Our own program.
        .text
_start:
        bg.movhi r4,0x3000
        bt.movi  r3,1
        bg.sw    0(r4),r3
.Lhang: bt.j     .Lhang
