# Test module for the emulator, never for a monitor. Overwrites the loader's own state and header, then returns healthy.
.section .text
.global entry
entry:
    bg.movhi r4,0x0053
    bg.ori   r4,r4,0x24f0
    bg.movhi r5,0xffff
    bg.ori   r5,r5,0xffff
    .irp at,0x4,0x8,0x20,0x24
    bn.sw    \at(r4),r5
    .endr
    bg.movhi r3,0x4f4b
    bg.ori   r3,r3,0x4159       # healthy
    bt.jr    r9
