# The second half of the manager (manager.s): what it does about a start that failed. Added by build_manager.py.
#
# Loader layout used (fixed with the loader):
#   LOADER_CRC  the low half of this module's CRC-32, as the loader's header copy holds it
#   LOADER_REC  the record as the loader read it back after taking this start's attempt: "LS", CRC, left, 0xff - left
# Its own record in the settings memory (EEPROM) at EE_BAN, 8 bytes: "LB", u16 check, u32 header CRC of the copy that is set aside.
#
# Answer to the loader: HEALTHY_WORD if the running code's last call answered it, or if there is no code to run
# (both copies missing, damaged or set aside; or FE40 before the first call), and for a short time while loading.

# ---- first call: the loader's try count and our record. Clobbers r3-r8 ----
boot_facts:
    bn.addi  r1,r1,-4
    bn.sw    0(r1),r9
    bg.ori   r3,r0,0xff
    bg.sb    TRIES(r10),r3
    bg.movhi r3,LOADER_REC_HI
    bg.ori   r3,r3,LOADER_REC_LO
    bg.movhi r4,LOADER_CRC_HI
    bg.ori   r4,r4,LOADER_CRC_LO
    bn.lhz   r5,0(r3)
    bg.ori   r6,r0,LOADER_MAGIC
    bg.bne   r5,r6,1f
    bn.lhz   r5,2(r3)
    bn.lhz   r6,0(r4)
    bg.bne   r5,r6,1f
    bn.lbz   r5,4(r3)
    bn.lbz   r6,5(r3)
    bn.add   r6,r6,r5
    bg.ori   r7,r0,0xff
    bg.bne   r6,r7,1f
    bg.bgtui r5,2,1f
    bg.sb    TRIES(r10),r5
    bg.beqi  r5,2,2f                 # the start before this one was healthy
1:  bn.ori   r5,r0,F_SAFE
    bg.sb    FLAGS(r10),r5
2:  bg.jal   ee_get
    bt.movi  r6,0                    # state
    bg.addi  r3,r10,EEBUF
    bn.lhz   r4,0(r3)
    bg.ori   r5,r0,0xffff
    bg.beq   r4,r5,4f                # erased: may be claimed
    bt.movi  r6,2
    bg.ori   r5,r0,BAN_MAGIC
    bg.bne   r4,r5,4f
    bt.movi  r6,0                    # ours but torn: may be rewritten
    bn.lwz   r4,4(r3)
    bn.srli  r5,r4,16
    bn.xor   r5,r5,r4
    bt.movi  r7,-1
    bn.xor   r5,r5,r7
    bg.ori   r7,r0,0xffff
    bn.and   r5,r5,r7
    bn.lhz   r7,2(r3)
    bg.bne   r5,r7,4f
    bg.sw    BAN_CRC(r10),r4
    bt.movi  r6,1
4:  bg.sb    BAN_STATE(r10),r6
    bn.lwz   r9,0(r1)
    bn.addi  r1,r1,4
    bt.jr    r9

# ---- EEBUF <- the record (zeros if the driver does nothing) ----
ee_get:
    bg.sw    EEBUF(r10),r0
    bg.sw    EEBUF+4(r10),r0
    bg.movhi r3,EE_BAN_HI
    bg.ori   r3,r3,EE_BAN_LO
    bg.addi  r4,r10,EEBUF
    bn.ori   r5,r0,8
    bg.j     eeprom_read

# ---- the copy in FEATURE passed its CRC. r3 = 1: run it; 0: set aside for now, choose again ----
judge:
    bn.addi  r1,r1,-4
    bn.sw    0(r1),r9
    bg.lbz   r3,SUSPECT(r10)
    bg.beqi  r3,0,judge_first
    bg.jal   ban_write               # its replacement is good: record the suspect
    bg.lbz   r4,FLAGS(r10)
    bn.ori   r4,r4,F_ASIDE
    bg.bnei  r3,0,1f
    bn.ori   r4,r4,F_NOSTORE
1:  bg.sb    FLAGS(r10),r4
    bg.sb    SUSPECT(r10),r0
    bg.j     judge_run
judge_first:
    bg.lbz   r3,DECIDED(r10)
    bg.bnei  r3,0,judge_run
    bg.lbz   r3,TRIES(r10)
    bg.bgtui r3,1,judge_run          # a healthy start before this one, or unknown
    bt.movi  r3,1
    bg.sb    DECIDED(r10),r3
    bg.lbz   r3,FLAGS(r10)
    bn.andi  r3,r3,F_ASIDE
    bg.bnei  r3,0,judge_run          # one is aside already: the record holds only one
    bg.lbz   r4,WHICH(r10)
    bt.movi  r3,1
    bn.sll   r3,r3,r4                # this slot's bit
    bn.ori   r4,r0,3
    bn.xor   r4,r4,r3                # the other's
    bg.lbz   r5,TRIED(r10)
    bn.and   r4,r4,r5
    bg.bnei  r4,0,judge_run          # the other is already known to be no use
    bg.sb    SUSPECT(r10),r3
    bn.or    r5,r5,r3
    bg.sb    TRIED(r10),r5
    bg.lwz   r3,HDR+4(r11)
    bg.sw    SUSPECT_CRC(r10),r3
    bn.ori   r3,r0,CHOOSE
    bg.sb    PHASE(r10),r3
    bt.movi  r3,0
    bg.j     judge_ret
judge_run:
    bt.movi  r3,1
judge_ret:
    bn.lwz   r9,0(r1)
    bn.addi  r1,r1,4
    bt.jr    r9

# ---- record SUSPECT_CRC. r3 = 1 if it reads back ----
ban_write:
    bn.addi  r1,r1,-4
    bn.sw    0(r1),r9
    bg.lbz   r3,BAN_STATE(r10)
    bg.beqi  r3,2,ban_no
    bg.addi  r3,r10,EEBUF
    bg.ori   r4,r0,BAN_MAGIC
    bn.sh    0(r3),r4
    bg.lwz   r4,SUSPECT_CRC(r10)
    bn.sw    4(r3),r4
    bn.srli  r5,r4,16
    bn.xor   r5,r5,r4
    bt.movi  r6,-1
    bn.xor   r5,r5,r6
    bn.sh    2(r3),r5
    bg.movhi r3,EE_BAN_HI
    bg.ori   r3,r3,EE_BAN_LO
    bg.addi  r4,r10,EEBUF
    bn.ori   r5,r0,8
    bg.jal   eeprom_write
    bg.jal   ee_get
    bg.addi  r3,r10,EEBUF
    bn.lhz   r4,0(r3)
    bg.ori   r5,r0,BAN_MAGIC
    bg.bne   r4,r5,ban_no
    bn.lwz   r4,4(r3)
    bg.lwz   r5,SUSPECT_CRC(r10)
    bg.bne   r4,r5,ban_no
    bn.srli  r5,r4,16
    bn.xor   r5,r5,r4
    bt.movi  r6,-1
    bn.xor   r5,r5,r6
    bg.ori   r6,r0,0xffff
    bn.and   r5,r5,r6
    bn.lhz   r4,2(r3)
    bg.bne   r4,r5,ban_no
    bg.lwz   r4,SUSPECT_CRC(r10)
    bg.sw    BAN_CRC(r10),r4
    bt.movi  r3,1
    bg.sb    BAN_STATE(r10),r3
    bg.j     ban_ret
ban_no:
    bt.movi  r3,0
ban_ret:
    bn.lwz   r9,0(r1)
    bn.addi  r1,r1,4
    bt.jr    r9

# ---- r3 = what the loader gets ----
# While loading, HEALTHY_WORD for the first VOUCH_TICKS only: a sleep then is not a failed start, and the loader's
# own refill (at 60 s or later) can never come from a start whose code did not run.
answer:
    bn.addi  r1,r1,-4
    bn.sw    0(r1),r9
    bt.movi  r3,0
    bg.lbz   r4,FLAGS(r10)
    bn.andi  r4,r4,F_NOSTORE
    bg.bnei  r4,0,9f
    bg.lbz   r4,PHASE(r10)
    bg.beqi  r4,FAILED,1f
    bg.lwz   r5,CALLS(r10)
    bg.bnei  r5,0,2f                 # the code has run: its own last answer (also after FE40)
    bg.beqi  r4,SKIPPED,1f
    bg.jal   get_tick
    bg.lwz   r4,START(r10)
    bn.sub   r4,r3,r4
    bt.movi  r3,0
    bg.ori   r5,r0,VOUCH_TICKS
    bg.bgeu  r4,r5,9f
1:  bg.movhi r3,HEALTHY_WORD_HI
    bg.ori   r3,r3,HEALTHY_WORD_LO
    bg.j     9f
2:  bg.lwz   r3,ANSWER(r10)
9:  bn.lwz   r9,0(r1)
    bn.addi  r1,r1,4
    bt.jr    r9
