# `emu bare --vectors` fixture: r4 = address, r3 = value. Returns in r3 the word at r4, then stores r3 there if r3 is not
# zero. A vector that stores must not be visible to the next vector (state is reset between vectors). Our own program, T0 forms only.
        .text
_start:
        bg.lwz   r6,0(r4)
        bg.beqi  r3,0,.Lskip
        bg.sw    0(r4),r3
.Lskip:
        bt.mov   r3,r6
        bt.jr    r9
