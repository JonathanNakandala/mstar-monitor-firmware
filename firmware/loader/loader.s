# The start-up loader for the Dell UP2718Q: it starts a module from free flash, and gives up on one that does not work.
# As is, at your own risk. It ran on one monitor. How it works: firmware/loader/README.md.
# All addresses are addresses in RAM while the monitor runs.
#
# The module is loaded only if ALL of these hold, else the monitor runs as stock:
#   the skip button was not seen since the first main loop pass; 30 s have passed; header and CRC-32 are good;
#   the attempt record in the settings memory (EEPROM) grants an attempt (and reads back after the attempt was marked).
# The record is refilled only after the module has returned HEALTHY_WORD at least HEALTHY_TICKS after loading.
# This file never programs or erases the SPI flash.
#
# State block at r10 = STATE:
#   +0x00 start tick  +0x04 phase (0 new, 1 waiting, 2 off, 3 run, 4 inside the module)  +0x08 call count
#   +0x10 module header (32)  +0x30 module body (up to MAX_BODY)
# Second block at STATE + 0x1020:
#   +0x00 load tick  +0x04 record refilled  +0x08 module result  +0x10 record buffer (8)  +0x18 read-back (8)
#
# Each .b_* section is one block that ends in a jump: build_loader.py packs them into the unused zeros of the start-up part.

# ---- the one redirected instruction of the prefix (was: bg.movhi r7,0xa020) ----
.section .entry,"ax"
    bg.j patch

# ---- once per boot, before the caches are on. Inputs: the heap break word and the 4 bytes of the main loop call ----
.section .patch,"ax"
patch:
    bg.movhi r3,STATE_HI
    bg.ori   r3,r3,STATE_LO
    bn.sw    0(r3),r0
    bn.sw    4(r3),r0
    bn.sw    8(r3),r0
    bg.movhi r3,HEAPW_HI
    bg.ori   r3,r3,HEAPW_LO
    bn.lwz   r4,0(r3)
    bg.movhi r5,OLDBRK_HI
    bg.ori   r5,r5,OLDBRK_LO
    bg.beq   r4,r5,8f               # stock
    bg.movhi r5,NEWBRK_HI           # or already raised to the same value by a patch that keeps RAM in the reservation
    bg.ori   r5,r5,NEWBRK_LO
    bn.sfne  r4,r5
    bn.bf    9f
8:
    bg.movhi r6,SITE_HI
    bg.ori   r6,r6,SITE_LO
    .irp i,0,1,2,3
    bn.lbz   r4,\i(r6)
    bg.sfnei r4,OLD\i
    bn.bf    9f
    .endr
    bg.movhi r4,NEWBRK_HI           # break word first: a module area is reserved before anything can use it
    bg.ori   r4,r4,NEWBRK_LO
    bn.sw    0(r3),r4
    .irp i,0,1,2,3
    bn.ori   r4,r0,NEW\i
    bn.sb    \i(r6),r4
    .endr
9:  bg.syncwritebuffer
    bg.movhi r7,0xa020              # the replaced instruction
    bg.j     entry_resume

# ---- in place of the main loop's last call, the standby sender ----
.section .b_tick,"ax"
tick:
    bn.addi  r1,r1,-12
    bn.sw    8(r1),r9
    bn.sw    4(r1),r10
    bg.jal   leaving                # before the stock call: from a pending power-down it does not return
    bg.jal   standby_sender        # the hooked stock call, first, unconditionally
    bn.sw    0(r1),r3
    bg.movhi r10,STATE_HI
    bg.ori   r10,r10,STATE_LO
    bn.lwz   r7,4(r10)
    bg.beqi  r7,3,run
    bg.beqi  r7,1,waiting
    bg.beqi  r7,0,first
    bg.j     out                    # off, inside the module, or a value this code never writes

.section .b_first,"ax"
first:
    bg.jal   get_tick
    bn.sw    0(r10),r3
    bt.movi  r7,1
    bn.sw    4(r10),r7
    bg.j     waiting

.section .b_wait,"ax"
waiting:
    bg.ori   r3,r0,KEY_XDATA
    bg.jal   pm_read                # the button byte the standby CPU publishes
    bn.andi  r7,r3,SKIP_KEY
    bg.bnei  r7,0,skip
    bg.jal   get_tick
    bn.lwz   r7,0(r10)
    bn.sub   r3,r3,r7
    bg.ori   r7,r0,DELAY_TICKS
    bg.bltu  r3,r7,out
    bt.movi  r7,2                   # one attempt per boot, set before anything can fail
    bn.sw    4(r10),r7
    bg.j     start

.section .b_start,"ax"
start:
    bg.jal   load
    bg.beqi  r3,0,out
    bt.movi  r7,3
    bn.sw    4(r10),r7
    bg.j     out

.section .b_skip,"ax"
skip:
    bt.movi  r7,2
    bn.sw    4(r10),r7
    bg.j     out

.section .b_out,"ax"
out:
    bn.lwz   r3,0(r1)
    bn.lwz   r10,4(r1)
    bn.lwz   r9,8(r1)
    bn.addi  r1,r1,12
    bt.jr    r9

# ---- call the module. Registers are not saved for it: a module that breaks the contract (r1, r10-r22) crashes in
#      its first calls, inside the trial, where the attempt record already counts it ----
.section .b_run,"ax"
run:
    bn.lwz   r7,0x24(r10)           # a module may have overwritten its own header
    bg.ori   r6,r0,MAX_BODY - 1
    bg.bgtu  r7,r6,skip
    bt.movi  r7,4                   # not re-entered if the module never comes back through here
    bn.sw    4(r10),r7
    bg.j     run2

.section .b_run2,"ax"
run2:
    bn.lwz   r3,8(r10)              # argument: calls so far
    bn.addi  r7,r3,1
    bn.sw    8(r10),r7
    bn.lwz   r7,0x24(r10)
    bn.add   r7,r7,r10
    bn.addi  r7,r7,0x30
    bt.jalr  r7
    bg.j     back

.section .b_back,"ax"
back:
    bg.movhi r10,STATE_HI
    bg.ori   r10,r10,STATE_LO
    bn.lwz   r7,4(r10)
    bg.bnei  r7,4,out               # something else changed the phase: leave it
    bt.movi  r7,3
    bn.sw    4(r10),r7
    bg.j     health

# ---- r3 = what the module returned ----
.section .b_health,"ax"
health:
    bg.addi  r8,r10,0x1020
    bn.sw    8(r8),r3
    bg.jal   get_tick
    bg.addi  r8,r10,0x1020
    bn.lwz   r7,0(r8)
    bn.sub   r3,r3,r7
    bg.ori   r7,r0,HEALTHY_TICKS
    bg.bltu  r3,r7,out
    bg.j     health2

.section .b_health2,"ax"
health2:
    bn.lwz   r3,8(r8)
    bg.movhi r6,HEALTHY_WORD_HI
    bg.ori   r6,r6,HEALTHY_WORD_LO
    bg.bne   r3,r6,out
    bn.lwz   r7,4(r8)
    bg.bnei  r7,0,out
    bg.j     health3

.section .b_health3,"ax"
health3:
    bt.movi  r7,1                   # once per boot, whether or not the write takes
    bn.sw    4(r8),r7
    bg.jal   refill
    bg.j     out

# ---- The hooked call is the loop's standby sender. With a power-down pending and a module
#      that has returned and last answered HEALTHY_WORD, the attempt is given back: the application chose to stop ----
.section .b_leaving,"ax"
leaving:
    bg.movhi r7,REQ_HI
    bg.lwz   r7,REQ_LO(r7)
    bn.addi  r7,r7,-1
    bn.bgtui r7,1,1f                # the request word is 1 (standby) or 2 (off)
    bg.movhi r10,STATE_HI
    bg.ori   r10,r10,STATE_LO
    bn.lwz   r7,4(r10)
    bg.beqi  r7,3,leaving2          # loaded, not dropped
1:  bt.jr    r9

.section .b_leaving2,"ax"
leaving2:
    bg.addi  r8,r10,0x1020
    bn.lwz   r7,4(r8)
    bg.bnei  r7,0,1f                # refilled already
    bn.lwz   r3,8(r8)
    bg.movhi r6,HEALTHY_WORD_HI
    bg.ori   r6,r6,HEALTHY_WORD_LO
    bg.bne   r3,r6,1f
    bt.movi  r7,1
    bn.sw    4(r8),r7
    bg.j     refill                 # returns to the tick
1:  bt.jr    r9
