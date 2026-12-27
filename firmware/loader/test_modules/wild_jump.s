# Test module for the emulator, never for a monitor. Jumps to unmapped memory.
.section .text
.global entry
entry:
    bg.movhi r4,0xf000
    bt.jr    r4
