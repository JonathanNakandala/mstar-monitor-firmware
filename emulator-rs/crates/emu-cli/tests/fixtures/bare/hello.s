# Hello world for `emu bare` (board bare-aeon). T0 forms only (dell-up2718q tiers). Our own program.
# Console port 0xa0ff0000 (write a byte), exit port 0xa0ff0004 (write the exit code). Not real hardware.
        .text
_start:
        bg.movhi r4,0xa0ff
        bg.ori   r3,r0,72
        bg.sb    0(r4),r3
        bg.ori   r3,r0,101
        bg.sb    0(r4),r3
        bg.ori   r3,r0,108
        bg.sb    0(r4),r3
        bg.ori   r3,r0,108
        bg.sb    0(r4),r3
        bg.ori   r3,r0,111
        bg.sb    0(r4),r3
        bg.ori   r3,r0,44
        bg.sb    0(r4),r3
        bg.ori   r3,r0,32
        bg.sb    0(r4),r3
        bg.ori   r3,r0,119
        bg.sb    0(r4),r3
        bg.ori   r3,r0,111
        bg.sb    0(r4),r3
        bg.ori   r3,r0,114
        bg.sb    0(r4),r3
        bg.ori   r3,r0,108
        bg.sb    0(r4),r3
        bg.ori   r3,r0,100
        bg.sb    0(r4),r3
        bg.ori   r3,r0,10
        bg.sb    0(r4),r3
        bg.movhi r5,0xa0ff
        bg.ori   r5,r5,4
        bt.movi  r3,0
        bg.sw    0(r5),r3
.Lhang: bt.j     .Lhang
