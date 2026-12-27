# Test module for the emulator, never for a monitor. Runs but never reports healthy.
.section .text
.global entry
entry:
    bt.movi  r3,0
    bt.jr    r9
