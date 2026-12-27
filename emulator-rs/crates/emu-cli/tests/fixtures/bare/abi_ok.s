# ABI monitor fixture, conforming (`emu bare --abi-check`). Our own program, T0 forms only.
# A non-leaf function: r3 = (r3 + r4 + stack word 0) + 1 + ... It saves r9 and r10, reads its stack argument at 0(sp) of the
# caller, calls a leaf helper and restores everything. Reads before writing: r3, r4 and stack word 0. Uses r2 only after writing it.
        .text
_start:
        bn.addi  r1,r1,-8
        bg.sw    0(r1),r9
        bg.sw    4(r1),r10
        bg.lwz   r5,8(r1)
        bn.add   r10,r3,r4
        bn.add   r10,r10,r5
        bt.movi  r2,7
        bn.add   r10,r10,r2
        bt.mov   r3,r10
        bg.jal   .Lhelper
        bn.add   r3,r3,r10
        bg.lwz   r9,0(r1)
        bg.lwz   r10,4(r1)
        bn.addi  r1,r1,8
        bt.jr    r9
.Lhelper:
        bn.addi  r3,r3,1
        bt.jr    r9
