# Test module for the emulator, never for a monitor. Never returns.
.section .text
.global entry
entry:
1:  bg.j     1b
