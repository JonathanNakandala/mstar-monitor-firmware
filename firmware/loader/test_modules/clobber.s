# Test module for the emulator, never for a monitor. Breaks the register contract: overwrites r10-r22, then returns healthy.
.section .text
.global entry
entry:
    bg.movhi r10,0xdead
    bg.movhi r11,0xdead
    bg.movhi r12,0xdead
    bg.movhi r13,0xdead
    bg.movhi r14,0xdead
    bg.movhi r15,0xdead
    bg.movhi r16,0xdead
    bg.movhi r17,0xdead
    bg.movhi r18,0xdead
    bg.movhi r19,0xdead
    bg.movhi r20,0xdead
    bg.movhi r21,0xdead
    bg.movhi r22,0xdead
    bg.movhi r3,0x4f4b
    bg.ori   r3,r3,0x4159       # healthy
    bt.jr    r9
