# Part of the start-up loader (loader.s): load and check the module, CRC-32, caches.

# ---- load and check the module, then take an attempt. r3 = 1: ready to run ----
.section .b_load,"ax"
load:
    bn.addi  r1,r1,-4
    bn.sw    0(r1),r9
    bg.jal   module_addr
    bn.addi  r4,r10,0x10
    bn.ori   r5,r0,32
    bg.jal   flash_read
    bg.beqi  r3,0,load_no
    bg.j     load2

.section .b_load2,"ax"
load2:
    bn.lwz   r7,0x10(r10)           # magic
    bg.movhi r6,MAGIC_HI
    bg.ori   r6,r6,MAGIC_LO
    bg.bne   r7,r6,load_no
    bn.lwz   r7,0x18(r10)           # application it was built for
    bg.movhi r6,ABI_HI
    bg.ori   r6,r6,ABI_LO
    bg.bne   r7,r6,load_no
    bn.lwz   r7,0x1c(r10)           # load address
    bn.addi  r6,r10,0x30
    bg.bne   r7,r6,load_no
    bg.j     load3

.section .b_load3,"ax"
load3:
    bn.lwz   r5,0x20(r10)           # length, 1..MAX_BODY
    bg.addi  r7,r5,-1
    bg.ori   r6,r0,MAX_BODY - 1
    bg.bgtu  r7,r6,load_no
    bn.lwz   r7,0x24(r10)           # entry offset < length
    bg.bleu  r5,r7,load_no
    bg.jal   module_addr
    bn.addi  r3,r3,32
    bn.addi  r4,r10,0x30
    bg.jal   flash_read
    bg.beqi  r3,0,load_no
    bg.j     load4

.section .b_load4,"ax"
load4:
    bn.addi  r3,r10,0x18
    bn.lwz   r4,0x20(r10)
    bn.add   r4,r4,r10
    bn.addi  r4,r4,0x30
    bg.jal   crc32
    bn.lwz   r7,0x14(r10)
    bg.bne   r3,r7,load_no
    bg.jal   gate
    bg.beqi  r3,0,load_no
    bg.j     load5

.section .b_load5,"ax"
load5:
    bn.addi  r3,r10,0x10
    bg.ori   r4,r0,0x2000
    bg.jal   dcache_flush
    bg.jal   icache_invalidate
    bg.jal   get_tick
    bg.addi  r8,r10,0x1020
    bn.sw    0(r8),r3
    bn.sw    4(r8),r0
    bn.sw    8(r8),r0               # no result yet: `leaving` must not see the last boot's
    bt.movi  r3,1
    bg.j     load_ret

.section .b_load_no,"ax"
load_no:
    bt.movi  r3,0
    bg.j     load_ret

.section .b_load_ret,"ax"
load_ret:
    bn.lwz   r9,0(r1)
    bn.addi  r1,r1,4
    bt.jr    r9

# ---- CRC-32 as zlib computes it, over [r3, r4). Returns r3. r4 > r3. ----
.section .b_crc,"ax"
crc32:
    bt.movi  r5,-1
    bg.movhi r8,0xedb8
    bg.ori   r8,r8,0x8320
1:  bn.lbz   r6,0(r3)
    bn.xor   r5,r5,r6
    bt.movi  r7,8
2:  bn.andi  r6,r5,1
    bn.srli  r5,r5,1
    bn.sub   r6,r0,r6
    bn.and   r6,r6,r8
    bn.xor   r5,r5,r6
    bn.addi  r7,r7,-1
    bg.bnei  r7,0,2b
    bn.addi  r3,r3,1
    bg.bne   r3,r4,1b
    bt.movi  r6,-1
    bn.xor   r3,r5,r6
    bt.jr    r9

# ---- instruction cache invalidate (module interface, fixed at 0x2003c4) ----
.section .icache,"ax"
icache_invalidate:
    bg.mfspr r7,r0,0x11
    bg.addi  r6,r0,-0x17
    bn.and   r6,r7,r6
    bg.mtspr r0,r6,0x11
    bt.movi  r3,0
    bg.ori   r4,r0,0x2000
    bg.ori   r5,r0,0x2002
1:  bg.mtspr r5,r3,0
    bn.sfne  r3,r4
    bn.addi  r3,r3,0x20
    bn.bf    1b
    bg.mtspr r0,r7,0x11
    bt.jr    r9

.section .b_module_addr,"ax"
module_addr:
    bg.movhi r3,MODULE_FLASH_HI
    bg.ori   r3,r3,MODULE_FLASH_LO
    bt.jr    r9
