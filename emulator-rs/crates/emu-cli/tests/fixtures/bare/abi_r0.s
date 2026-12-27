# ABI monitor fixture: writes a nonzero value into r0, then puts zero back. Our own program, T0 forms only.
        .text
_start:
        bt.movi  r0,3
        bt.movi  r0,0
        bt.jr    r9
