# Test module for the emulator, never for a monitor. Does nothing and reports healthy.
.section .text
.global entry
entry:
    bg.movhi r3,0x4f4b
    bg.ori   r3,r3,0x4159       # healthy
    bt.jr    r9
