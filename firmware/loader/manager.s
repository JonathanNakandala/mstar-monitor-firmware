# The manager: the module that the start-up loader runs from flash 0x374000. It loads one of two copies of code (the
# Custom menu) from above 8 MiB, in pieces across main loop passes, checks it, and calls it on every pass after that.
# As is, at your own risk. It ran on one monitor. How it works: firmware/loader/README.md.
# The format of a copy and the constants: fwtool/slot.py, put in front of this file by build_manager.py.
# Set VCP EA = FE40: do not load, or stop calling, until the next start.
# entry(r3 = calls so far, from the loader). Keeps r1 and r10-r22. It writes no RAM of Dell's program.
# manager_safety.s follows this file: the answer to the loader, safe mode, and setting a failed copy aside.
# state, at the start of the body; the entry point is STATE_SIZE
.equ PHASE, 0
.equ WHICH, 1
.equ TRIED, 2
.equ ERR, 3                       # two bytes, slot A and B
.equ START, 8
.equ OFFSET, 12
.equ CALLS, 16
# used by manager_safety.s
.equ DECIDED, 6                      # u8: this start's failed-start judgement is made
.equ SUSPECT, 7                      # u8: TRIED bit of a good copy that is set aside if the other one loads
.equ SUSPECT_CRC, 24
.equ ANSWER, 28                      # what the code returned last
.equ EEBUF, 32                       # 8 bytes
.equ FLAGS, 40                       # u8, F_*
.equ TRIES, 41                       # u8: attempts left as the loader took this one; 0xff = not readable
.equ BAN_STATE, 42                   # u8: 0 none (writable), 1 BAN_CRC holds, 2 not ours (never written)
.equ BAN_CRC, 44                     # ends at STATE_SIZE 48
.equ F_SAFE, 1                       # the last start did not become healthy, or that is not known
.equ F_ASIDE, 2                      # a copy in a slot is set aside
.equ F_NOSTORE, 4                    # it could not be recorded: this start never answers HEALTHY_WORD

# relative to r11 = FEATURE, where the code of a copy runs
.equ HDR, -32                     # copy of the chosen header, contiguous with the body
.equ SCRATCH, -96                 # the two headers as read

.section .text
    .space STATE_SIZE
.global entry
entry:
    bn.addi  r1,r1,-28
    bn.sw    24(r1),r9
    bn.sw    20(r1),r10
    bn.sw    16(r1),r11
    bn.sw    12(r1),r12
    bn.sw    8(r1),r13
    bn.sw    4(r1),r14
    bg.movhi r10,BASE_HI
    bg.ori   r10,r10,BASE_LO
    bg.movhi r11,FEATURE_HI
    bg.ori   r11,r11,FEATURE_LO
    bg.bnei  r3,0,1f
    bg.jal   get_tick
    bg.sw    START(r10),r3
    bg.jal   boot_facts
1:  bg.lbz   r12,PHASE(r10)          # the phase before this pass

    # ---- the last DDC set: code 0x46a470, value hi 0x46a485, lo 0x46a484 ----
    bg.movhi r3,0x47
    bg.lbz   r4,-0x5b90(r3)
    bg.sfnei r4,0xea
    bn.bf    autoload
    bg.lbz   r4,-0x5b7b(r3)
    bg.ori   r5,r0,0xfe
    bn.sfne  r4,r5
    bn.bf    autoload
    bg.lbz   r4,-0x5b7c(r3)
    bg.ori   r5,r0,CMD_SKIP
    bn.sfne  r4,r5
    bn.bf    2f
    bn.ori   r4,r0,SKIPPED
    bg.sb    PHASE(r10),r4
    bg.j     autoload               # nothing leaves "skipped" before the next start
2:

autoload:
    bg.lbz   r4,PHASE(r10)
    bg.bnei  r4,IDLE,dispatch
    bg.jal   get_tick
    bg.lwz   r4,START(r10)
    bn.sub   r3,r3,r4
    bg.ori   r4,r0,DELAY
    bg.bltu  r3,r4,dispatch
    bn.ori   r4,r0,CHOOSE
    bg.sb    PHASE(r10),r4

dispatch:
    bg.lbz   r4,PHASE(r10)
    bg.beqi  r4,ACTIVE,active
    bg.movhi r3,0x47
    bg.lbz   r3,0x24c6(r3)           # the gate flash_read honours
    bg.bnei  r3,0,status
    bg.beqi  r4,CHOOSE,choose
    bg.beqi  r4,LOADING,load
    bg.j     status
active:                              # only reached through a pass that started active
    bg.bnei  r12,ACTIVE,status
    bg.lwz   r3,CALLS(r10)
    bn.addi  r4,r3,1
    bg.sw    CALLS(r10),r4
    bg.lwz   r7,HDR+20(r11)          # entry offset
    bn.add   r7,r7,r11
    bg.lbz   r4,FLAGS(r10)           # to the code: r3 = calls, r4 = flags, r5 = manager interface
    bn.ori   r5,r0,MANAGER_IF
    bt.jalr  r7
    bg.sw    ANSWER(r10),r3
    bg.j     out

# ---- read both headers, pick the highest sequence that passes (a tie: A) ----
choose:
    bt.movi  r12,-1                  # best slot
    bt.movi  r13,0                   # its sequence
    bt.movi  r14,0                   # slot being looked at
each:
    bg.lbz   r3,TRIED(r10)
    bn.srl   r3,r3,r14
    bn.andi  r3,r3,1
    bg.bnei  r3,0,next
    bg.ori   r3,r0,SLOT_A_HI
    bn.add   r3,r3,r14
    bn.slli  r3,r3,16
    bn.ori   r4,r0,32
    bn.slli  r5,r14,5
    bn.add   r5,r5,r11
    bn.addi  r5,r5,SCRATCH
    bg.jal   flash
    bn.ori   r4,r0,E_READ
    bg.beqi  r3,0,bad
    bn.slli  r6,r14,5
    bn.add   r6,r6,r11
    bn.addi  r6,r6,SCRATCH
    bn.lwz   r7,0(r6)
    bg.movhi r8,MAGIC_HI
    bg.ori   r8,r8,MAGIC_LO
    bn.ori   r4,r0,E_MAGIC
    bg.bne   r7,r8,bad
    bn.lwz   r7,8(r6)
    bg.movhi r8,APP_HI
    bg.ori   r8,r8,APP_LO
    bn.ori   r4,r0,E_APP
    bg.bne   r7,r8,bad
    bn.lwz   r7,12(r6)
    bn.ori   r4,r0,E_LOAD
    bg.bne   r7,r11,bad
    bn.lwz   r5,16(r6)               # length, 1..FEATURE_MAX
    bg.addi  r7,r5,-1
    bg.ori   r8,r0,FEATURE_MAX - 1
    bn.ori   r4,r0,E_LENGTH
    bg.bgtu  r7,r8,bad
    bn.lwz   r7,20(r6)               # entry < length
    bn.ori   r4,r0,E_ENTRY
    bg.bleu  r5,r7,bad
    bn.lbz   r7,28(r6)               # home block, low byte
    bg.ori   r8,r0,SLOT_A_HI
    bn.add   r8,r8,r14
    bn.ori   r4,r0,E_HOME
    bg.bne   r7,r8,bad
    bn.lbz   r7,29(r6)               # the manager interface the code needs, 1..MANAGER_IF
    bn.addi  r7,r7,-1
    bn.ori   r4,r0,E_VERSION
    bg.bgtui r7,MANAGER_IF - 1,bad
    bg.lhz   r7,30(r6)               # RAM needed, in 16-byte units
    bg.ori   r8,r0,RAM_MAX
    bn.ori   r4,r0,E_RAM
    bg.bgtu  r7,r8,bad
    bn.slli  r7,r7,4
    bg.bgtu  r5,r7,bad
    bg.lbz   r7,BAN_STATE(r10)       # a copy that a start failed on is not loaded again
    bg.bnei  r7,1,1f
    bn.lwz   r7,4(r6)
    bg.lwz   r8,BAN_CRC(r10)
    bg.bne   r7,r8,1f
    bg.lbz   r7,FLAGS(r10)
    bn.ori   r7,r7,F_ASIDE
    bg.sb    FLAGS(r10),r7
    bn.ori   r4,r0,E_BANNED
    bg.j     bad
1:
    bn.lwz   r7,24(r6)               # sequence
    bg.beqi  r12,-1,take
    bg.bleu  r7,r13,next
take:
    bt.mov   r12,r14
    bt.mov   r13,r7
    bg.j     next
bad:                                 # r4 = why
    bn.add   r5,r10,r14
    bn.sb    ERR(r5),r4
    bt.movi  r6,1
    bn.sll   r6,r6,r14
    bg.lbz   r7,TRIED(r10)
    bn.or    r7,r7,r6
    bg.sb    TRIED(r10),r7
next:
    bn.addi  r14,r14,1
    bg.bnei  r14,2,each
    bg.bnei  r12,-1,chosen
    bg.lbz   r4,SUSPECT(r10)         # nothing to replace the suspect with: take it back
    bg.beqi  r4,0,1f
    bg.lbz   r5,TRIED(r10)
    bn.xor   r5,r5,r4
    bg.sb    TRIED(r10),r5
    bg.sb    SUSPECT(r10),r0
    bg.j     status
1:
    bn.ori   r4,r0,FAILED
    bg.sb    PHASE(r10),r4
    bg.j     status
chosen:
    bn.slli  r6,r12,5
    bn.add   r6,r6,r11
    bn.addi  r6,r6,SCRATCH
    .irp i,0,4,8,12,16,20,24,28
    bn.lwz   r7,\i(r6)
    bg.sw    HDR+\i(r11),r7
    .endr
    bg.sb    WHICH(r10),r12
    bg.sw    OFFSET(r10),r0
    bn.ori   r4,r0,LOADING
    bg.sb    PHASE(r10),r4
    bg.j     status

# ---- one chunk of the body per pass; after the last, the CRC ----
load:
    bg.lwz   r12,HDR+16(r11)         # length
    bg.lwz   r13,OFFSET(r10)
    bn.sub   r14,r12,r13
    bg.ori   r3,r0,CHUNK
    bg.bleu  r14,r3,1f
    bt.mov   r14,r3
1:  bg.lbz   r3,WHICH(r10)
    bg.ori   r4,r0,SLOT_A_HI
    bn.add   r3,r3,r4
    bn.slli  r3,r3,16
    bn.add   r3,r3,r13
    bn.addi  r3,r3,32
    bt.mov   r4,r14
    bn.add   r5,r11,r13
    bg.jal   flash
    bn.ori   r14,r14,0               # (r14 is kept across the call)
    bn.ori   r4,r0,E_READ
    bg.beqi  r3,0,reject
    bn.add   r13,r13,r14
    bg.sw    OFFSET(r10),r13
    bg.bltu  r13,r12,status
    bn.addi  r3,r11,HDR+8            # CRC of header+8 .. end of body, the loader's routine
    bn.add   r4,r11,r12
    bg.jal   crc32
    bg.lwz   r5,HDR+4(r11)
    bn.ori   r4,r0,E_CRC
    bg.bne   r3,r5,reject
    bg.jal   judge                   # r3 = 0: set this copy aside, look for the other
    bg.beqi  r3,0,status
    bt.mov   r3,r11
    bg.ori   r4,r0,0x2000            # the stock routine flushes every set
    bg.jal   dcache_flush
    bg.jal   icache_invalidate
    bg.sw    CALLS(r10),r0
    bn.ori   r4,r0,ACTIVE
    bg.sb    PHASE(r10),r4
    bg.j     status
reject:                              # r4 = why; try the other slot next pass
    bg.lbz   r14,WHICH(r10)
    bn.add   r5,r10,r14
    bn.sb    ERR(r5),r4
    bt.movi  r6,1
    bn.sll   r6,r6,r14
    bg.lbz   r7,TRIED(r10)
    bn.or    r7,r7,r6
    bg.sb    TRIED(r10),r7
    bn.ori   r4,r0,CHOOSE
    bg.sb    PHASE(r10),r4

status:
# Nothing is reported over DDC/CI: the RAM that Dell's read-back command (F1 9B) sends also belongs to the calibration
# record, which Dell's program saves to the settings memory.

out:
    bg.jal   answer                  # r3 = what the loader gets
    bn.lwz   r14,4(r1)
    bn.lwz   r13,8(r1)
    bn.lwz   r12,12(r1)
    bn.lwz   r11,16(r1)
    bn.lwz   r10,20(r1)
    bn.lwz   r9,24(r1)
    bn.addi  r1,r1,28
    bt.jr    r9

# ---- flash(r3 = offset, r4 = length >= 1, r5 = destination) -> r3 = 1 if done ----
# The destination is filled with 0x5a first, so that a short read cannot leave an old good copy.
flash:
    bn.addi  r1,r1,-4
    bn.sw    0(r1),r9
    bt.mov   r6,r5
    bn.add   r7,r5,r4
    bn.ori   r8,r0,0x5a
1:  bn.sb    0(r6),r8
    bn.addi  r6,r6,1
    bg.bne   r6,r7,1b
    bg.jal   flash_wrapper
    bn.lwz   r9,0(r1)
    bn.addi  r1,r1,4
    bt.jr    r9
