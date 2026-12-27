# A word-at-a-time memset and an unrolled 32-byte zero fill, written for this project from the C standard. Programs are linked with
# this memset; memlib.s has a smaller one that fits in place of the firmware's.
#
# Contract: AEON calling convention (arguments r3.., result r3), leaves, no stack; clobber r5-r8 only (caller-saved). Stores are inside
# [dst, dst + n) and every byte of it is written once; word stores are word aligned.

        .text

# void *memset(void *dst, int c, u32 n)                  r3 dst, r4 c (low byte used), r5 n
        .globl  memset
        .type   memset,@function
memset:
        bt.mov    r7,r3                 # r7 = running dst; r3 stays for the result
        bg.bleui  r5,0x7,.Lmf_bytes     # short: bytes only
.Lmf_head:                              # up to three bytes to the next word boundary
        bn.andi   r8,r7,0x3
        bn.beqi   r8,0x0,.Lmf_word
        bn.sb     0x0(r7),r4
        bt.addi   r7,0x1
        bt.addi   r5,-0x1
        bt.j      .Lmf_head
.Lmf_word:                              # r6 = the byte in all four lanes; n >= 5 here
        bn.andi   r6,r4,0xff
        bn.slli   r8,r6,0x8
        bn.or     r6,r6,r8
        bn.slli   r8,r6,0x10
        bn.or     r6,r6,r8
        bg.bleui  r5,0xf,.Lmf_w4
.Lmf_w16:
        bn.sw     0x0(r7),r6
        bn.sw     0x4(r7),r6
        bn.sw     0x8(r7),r6
        bn.sw     0xc(r7),r6
        bn.addi   r7,r7,0x10
        bt.addi   r5,-0x10
        bg.bgtui  r5,0xf,.Lmf_w16
.Lmf_w4:
        bn.bleui  r5,0x3,.Lmf_bytes
        bn.sw     0x0(r7),r6
        bt.addi   r7,0x4
        bt.addi   r5,-0x4
        bt.j      .Lmf_w4
.Lmf_bytes:                             # what is left: r5 = end
        bt.add    r5,r7
        bt.j      .Lmf_chk
.Lmf_b:
        bn.sb     0x0(r7),r4
        bt.addi   r7,0x1
.Lmf_chk:
        bg.bne    r7,r5,.Lmf_b
        bt.jr     r9
        .size   memset, .-memset

# u32 *zero_32_bytes(u32 *p)                             r3 p (word aligned); returns p
        .globl  zero_32_bytes
        .type   zero_32_bytes,@function
zero_32_bytes:
        bn.sw     0x0(r3),r0
        bn.sw     0x4(r3),r0
        bn.sw     0x8(r3),r0
        bn.sw     0xc(r3),r0
        bn.sw     0x10(r3),r0
        bn.sw     0x14(r3),r0
        bn.sw     0x18(r3),r0
        bn.sw     0x1c(r3),r0
        bt.jr     r9
        .size   zero_32_bytes, .-zero_32_bytes
