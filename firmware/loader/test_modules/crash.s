# Test module for the emulator, never for a monitor. Stores to unmapped memory on its first call.
.section .text
.global entry
entry:
    bg.movhi r4,0xf000
    bn.sw    0(r4),r0
    bg.movhi r3,0x4f4b
    bg.ori   r3,r3,0x4159       # healthy
    bt.jr    r9
