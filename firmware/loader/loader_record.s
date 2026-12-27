# Part of the start-up loader (loader.s): the attempt record in the EEPROM.

# ---- the attempt record, 6 bytes of EEPROM: magic(2), module CRC low half(2), attempts left(1), its complement(1) ----
# r3 = 1: an attempt was taken and the record reads back.
.section .b_gate,"ax"
gate:
    bn.addi  r1,r1,-4
    bn.sw    0(r1),r9
    bg.jal   ee_load
    bg.addi  r8,r10,0x1030
    bn.lhz   r7,0(r8)
    bg.movhi r6,0
    bg.ori   r6,r6,0xffff
    bt.movi  r3,2                   # a blank area or another module: 3 attempts, one taken now
    bg.beq   r7,r6,take             # erased: may be claimed
    bg.ori   r6,r0,EE_MAGIC
    bg.bne   r7,r6,gate_no          # not our bytes: hands off
    bg.j     gate2

.section .b_gate2,"ax"
gate2:
    bn.lhz   r7,2(r8)
    bn.lhz   r6,0x14(r10)
    bg.bne   r7,r6,take             # r3 = 2: another module gets a fresh set
    bn.lbz   r7,4(r8)
    bn.lbz   r6,5(r8)
    bn.add   r6,r6,r7
    bg.ori   r5,r0,0xff
    bg.bne   r6,r5,gate_no          # torn record
    bn.addi  r3,r7,-1               # none left (-1) is above 2 unsigned
    bg.bgtui r3,2,gate_no
    bg.j     take

.section .b_take,"ax"
take:                               # r3 = attempts left after this one
    bg.jal   mark
    bg.addi  r4,r10,0x1038
    bn.sw    0(r4),r0
    bn.sw    4(r4),r0
    bg.jal   ee_read6
    bg.j     verify

.section .b_verify,"ax"
verify:                             # the attempt counts only if the record now reads back as written
    bg.addi  r8,r10,0x1030
    bn.lwz   r7,0(r8)
    bn.lwz   r6,8(r8)
    bg.bne   r7,r6,gate_no
    bn.lhz   r7,4(r8)
    bn.lhz   r6,12(r8)
    bg.bne   r7,r6,gate_no
    bt.movi  r3,1
    bg.j     gate_ret

.section .b_gate_no,"ax"
gate_no:
    bt.movi  r3,0
    bg.j     gate_ret

.section .b_gate_ret,"ax"
gate_ret:
    bn.lwz   r9,0(r1)
    bn.addi  r1,r1,4
    bt.jr    r9

# ---- write the record with r3 attempts left: the last four bytes, then the magic only where it is missing ----
.section .b_mark,"ax"
mark:
    bn.addi  r1,r1,-4
    bn.sw    0(r1),r9
    bg.addi  r4,r10,0x1034
    bn.lhz   r7,0x14(r10)
    bn.sh    -2(r4),r7
    bn.sb    0(r4),r3
    bg.ori   r7,r0,0xff
    bn.sub   r7,r7,r3
    bn.sb    1(r4),r7
    bg.j     mark2

.section .b_mark2,"ax"
mark2:
    bg.movhi r3,EE_HI
    bg.ori   r3,r3,EE_LO + 2
    bn.addi  r4,r4,-2
    bt.movi  r5,4
    bg.jal   eeprom_write
    bg.addi  r4,r10,0x1030
    bn.lhz   r7,0(r4)
    bg.ori   r6,r0,EE_MAGIC
    bg.beq   r7,r6,gate_ret
    bg.j     mark3

.section .b_mark3,"ax"
mark3:
    bn.sh    0(r4),r6
    bg.movhi r3,EE_HI
    bg.ori   r3,r3,EE_LO
    bt.movi  r5,2
    bg.jal   eeprom_write
    bg.j     gate_ret

# ---- zero the record buffer (a failed read then grants nothing) and fill it ----
.section .b_ee_load,"ax"
ee_load:
    bg.addi  r4,r10,0x1030
    bn.sw    0(r4),r0
    bn.sw    4(r4),r0
    bg.j     ee_read6

.section .b_ee_read,"ax"
ee_read6:                           # r4 = destination
    bg.movhi r3,EE_HI
    bg.ori   r3,r3,EE_LO
    bt.movi  r5,6
    bg.j     eeprom_read

# ---- after a healthy run: all three attempts again. One write; a cut leaves the record torn, so stock ----
.section .b_refill,"ax"
refill:
    bn.addi  r1,r1,-4
    bn.sw    0(r1),r9
    bg.jal   ee_load
    bg.addi  r8,r10,0x1030
    bn.lhz   r7,0(r8)
    bg.ori   r6,r0,EE_MAGIC
    bg.bne   r7,r6,gate_ret
    bg.j     refill2

.section .b_refill2,"ax"
refill2:
    bt.movi  r3,3
    bg.jal   mark
    bg.j     gate_ret
