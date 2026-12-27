# Test module for the emulator, never for a monitor. Breaks the register contract: returns with r1 moved.
.section .text
.global entry
entry:
    bn.addi  r1,r1,-64
    bg.movhi r3,0x4f4b
    bg.ori   r3,r3,0x4159       # healthy
    bt.jr    r9
