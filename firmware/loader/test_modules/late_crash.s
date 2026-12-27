# Test module for the emulator, never for a monitor. Healthy for 20 calls, then stores to unmapped memory.
.section .text
.global entry
entry:
    bg.ori   r4,r0,20
    bg.bltu  r3,r4,9f
    bg.movhi r4,0xf000
    bn.sw    0(r4),r0
9:
    bg.movhi r3,0x4f4b
    bg.ori   r3,r3,0x4159       # healthy
    bt.jr    r9
