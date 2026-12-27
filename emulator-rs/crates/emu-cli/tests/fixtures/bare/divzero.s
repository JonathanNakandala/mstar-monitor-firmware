# Divide by zero for `emu bare`. Installs a vector 2 handler at 0x200200 (bn.ori r20,r0,2; mfspr1 r21,0x20;
# addi r21,r21,3; mtspr1 r21,0x20; rfe; the 16 handler bytes were assembled with aeon-mc --allow-banned/--allow-unconfirmed),
# divides 100 by r10 (`--arg r10=N`, 0 by default) into r6 = 0x1234 and writes r6 to the exit port. A zero divisor
# takes the exception, the handler resumes after the divide and r6 stays 0x1234 [I: vendor simulator, silicon unconfirmed].
# Our own program; T0 forms only. Not real hardware ports (harness devices).
        .text
_start:
        bg.movhi r4,0x20
        bg.ori   r4,r4,0x200
        bg.ori   r3,r0,82
        bg.sb    0(r4),r3
        bg.ori   r3,r0,128
        bg.sb    1(r4),r3
        bg.ori   r3,r0,2
        bg.sb    2(r4),r3
        bg.ori   r3,r0,194
        bg.sb    3(r4),r3
        bg.ori   r3,r0,160
        bg.sb    4(r4),r3
        bg.ori   r3,r0,4
        bg.sb    5(r4),r3
        bg.ori   r3,r0,7
        bg.sb    6(r4),r3
        bg.ori   r3,r0,30
        bg.sb    7(r4),r3
        bg.ori   r3,r0,181
        bg.sb    8(r4),r3
        bg.ori   r3,r0,3
        bg.sb    9(r4),r3
        bg.ori   r3,r0,194
        bg.sb    10(r4),r3
        bg.ori   r3,r0,160
        bg.sb    11(r4),r3
        bg.ori   r3,r0,4
        bg.sb    12(r4),r3
        bg.ori   r3,r0,5
        bg.sb    13(r4),r3
        bg.ori   r3,r0,132
        bg.sb    14(r4),r3
        bg.ori   r3,r0,0
        bg.sb    15(r4),r3
        bg.ori   r6,r0,0x1234
        bg.ori   r7,r0,100
        bn.div   r6,r7,r10
        bg.movhi r5,0xa0ff
        bg.ori   r5,r5,4
        bg.sw    0(r5),r6
.Lhang: bt.j     .Lhang
