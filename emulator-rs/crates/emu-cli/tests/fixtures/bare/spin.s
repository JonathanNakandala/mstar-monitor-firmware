# An endless loop, for the `emu bare` max-instructions test. Our own program.
        .text
_start:
.Lspin: bt.j     .Lspin
