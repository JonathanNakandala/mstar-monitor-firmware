# Loop, branch and call/return for `emu bare` (board bare-aeon). T0 forms only. Our own program.
# Sums 10+9+...+1 with a called helper; returns 55 in r11 to the park address held in r9 (kept in r10 across the call).
        .text
_start:
        bt.mov   r10,r9
        bt.movi  r3,0
        bt.movi  r4,10
.Lagain:
        bg.jal   .Ladd
        bn.addi  r4,r4,-1
        bg.bnei  r4,0,.Lagain
        bt.mov   r11,r3
        bt.jr    r10
.Ladd:
        bn.add   r3,r3,r4
        bt.jr    r9
