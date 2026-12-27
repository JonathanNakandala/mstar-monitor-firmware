# Test module for the emulator, never for a monitor. Healthy for 20 calls, then never returns.
.section .text
.global entry
entry:
    bg.ori   r4,r0,20
    bg.bltu  r3,r4,9f
1:  bg.j     1b
9:
    bg.movhi r3,0x4f4b
    bg.ori   r3,r3,0x4159       # healthy
    bt.jr    r9
