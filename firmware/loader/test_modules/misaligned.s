# Test module for the emulator, never for a monitor. Word load from an odd address on its first call.
.section .text
.global entry
entry:
    bg.movhi r4,0x0053
    bg.ori   r4,r4,0x3001
    bn.lwz   r5,0(r4)
    bg.movhi r3,0x4f4b
    bg.ori   r3,r3,0x4159       # healthy
    bt.jr    r9
