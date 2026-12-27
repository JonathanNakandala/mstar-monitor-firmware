# The routines of memlib.c in assembly, written for this project. They are small enough to take the place of the firmware's own.
#
# Why assembly: our code generator has no fused compare-and-branch (every branch is a flag compare plus a flag branch, 6 bytes
# and 2 instructions) and copies pointers between registers in loops, so the same algorithm compiled from C is 40 to 100 percent
# larger and cannot replace a stock function in place. Here the fused forms are used directly.
#
# Contract: AEON calling convention (arguments r3.., result r3), a leaf; clobbers only r3-r8 and r23, r24 (caller-saved);
# never r2 or any callee-saved register. No function aligns itself (no .align): in the firmware they can be at odd addresses.
#
# Shape (all of them): an aligned fast path that moves whole 32-bit words, a byte loop for what is left or for pointers that are
# not word aligned. The string fast paths read whole aligned words, so they may read up to three bytes beyond the terminator
# inside the aligned word that holds it (a read; never a write), as the byte loop would not; aligned words never cross a region
# edge. memcpy is not defined for overlapping buffers; its word loop moves each word before it reads the next, so a copy to a
# LOWER address of an overlapping area still gives the memmove result (an accident of the loop order, tested as a guard only).
#
# Zero-byte test used by the string routines: with w a word, ((w - 0x01010101) & ~w & 0x80808080) is nonzero iff some byte of w is
# zero (it can flag bytes above the first zero, never misses one); the byte loop after it then finds the exact byte.

        .text

# void *memcpy(void *dst, const void *src, u32 n)       r3 dst, r4 src, r5 n
        .globl  memcpy
        .type   memcpy,@function
memcpy:
        bt.mov    r6,r3                 # r6 = running dst; r3 stays for the result
        bg.bleui  r5,0xf,.Lmc_bytes     # fewer than 16 bytes: bytes
        bn.or     r7,r4,r3
        bn.andi   r7,r7,0x3
        bn.bnei   r7,0x0,.Lmc_bytes     # not both word aligned: bytes
.Lmc_w16:                               # 16 bytes per turn; each word is moved before the next is read
        bn.lwz    r7,0x0(r4)
        bn.sw     0x0(r6),r7
        bn.lwz    r7,0x4(r4)
        bn.sw     0x4(r6),r7
        bn.lwz    r7,0x8(r4)
        bn.sw     0x8(r6),r7
        bn.lwz    r7,0xc(r4)
        bn.sw     0xc(r6),r7
        bn.addi   r6,r6,0x10
        bn.addi   r4,r4,0x10
        bt.addi   r5,-0x10
        bg.bgtui  r5,0xf,.Lmc_w16
        bn.bleui  r5,0x3,.Lmc_bytes
.Lmc_w4:                                # then single words
        bn.lwz    r7,0x0(r4)
        bn.sw     0x0(r6),r7
        bt.addi   r6,0x4
        bt.addi   r4,0x4
        bt.addi   r5,-0x4
        bn.bgtui  r5,0x3,.Lmc_w4
.Lmc_bytes:                             # 0..15 left, or the unaligned case
        bt.add    r5,r6                 # r5 = end of the destination
        bt.j      .Lmc_chk
.Lmc_b:
        bn.lbz    r7,0x0(r4)
        bn.sb     0x0(r6),r7
        bt.addi   r6,0x1
        bt.addi   r4,0x1
.Lmc_chk:
        bg.bne    r5,r6,.Lmc_b
        bt.jr     r9
        .size   memcpy, .-memcpy

# void *memcpy_fast(void *dst, const void *src, u32 n)   r3 dst, r4 src, r5 n. NOT size-capped (about 130 bytes): the routine a build would
# put in free space or use as the runtime's memcpy. As memcpy, plus: when dst and src have the SAME misalignment (dst xor src is a multiple
# of 4) and n >= 16, the one to three bytes up to the next word boundary are copied first and the rest goes by words. (Pointers with
# different misalignments stay on the byte loop: every word access would be unaligned.)
        .globl  memcpy_fast
        .type   memcpy_fast,@function
memcpy_fast:
        bt.mov    r6,r3                 # r6 = running dst
        bg.bleui  r5,0xf,.Lmf_bytes
        bn.xor    r7,r4,r3
        bn.andi   r7,r7,0x3
        bn.bnei   r7,0x0,.Lmf_bytes     # different misalignments: bytes
        bn.andi   r7,r3,0x3
        bn.beqi   r7,0x0,.Lmf_w16       # both aligned already
        bt.movi   r8,0x4
        bn.sub    r7,r8,r7              # r7 = bytes to the next word boundary (1..3)
        bn.sub    r5,r5,r7
        bt.add    r7,r6                 # r7 = end of the head
.Lmf_h:
        bn.lbz    r8,0x0(r4)
        bn.sb     0x0(r6),r8
        bt.addi   r6,0x1
        bt.addi   r4,0x1
        bg.bne    r7,r6,.Lmf_h
.Lmf_w16:                               # n >= 13 here, so at least three words; 16 bytes per turn when n >= 16
        bn.bleui  r5,0x3,.Lmf_bytes
        bg.bleui  r5,0xf,.Lmf_w4
.Lmf_t16:
        bn.lwz    r7,0x0(r4)
        bn.sw     0x0(r6),r7
        bn.lwz    r7,0x4(r4)
        bn.sw     0x4(r6),r7
        bn.lwz    r7,0x8(r4)
        bn.sw     0x8(r6),r7
        bn.lwz    r7,0xc(r4)
        bn.sw     0xc(r6),r7
        bn.addi   r6,r6,0x10
        bn.addi   r4,r4,0x10
        bt.addi   r5,-0x10
        bg.bgtui  r5,0xf,.Lmf_t16
        bn.bleui  r5,0x3,.Lmf_bytes
.Lmf_w4:
        bn.lwz    r7,0x0(r4)
        bn.sw     0x0(r6),r7
        bt.addi   r6,0x4
        bt.addi   r4,0x4
        bt.addi   r5,-0x4
        bn.bgtui  r5,0x3,.Lmf_w4
.Lmf_bytes:
        bt.add    r5,r6
        bt.j      .Lmf_chk
.Lmf_b:
        bn.lbz    r7,0x0(r4)
        bn.sb     0x0(r6),r7
        bt.addi   r6,0x1
        bt.addi   r4,0x1
.Lmf_chk:
        bg.bne    r5,r6,.Lmf_b
        bt.jr     r9
        .size   memcpy_fast, .-memcpy_fast

# u32 strlen(const char *s)                              r3 s
        .globl  strlen
        .type   strlen,@function
strlen:
        bt.mov    r5,r3                 # r5 = s
        bn.andi   r7,r3,0x3
        bn.bnei   r7,0x0,.Lsl_b         # not word aligned: bytes all the way
        bn.movhi  r4,0x101
        bg.ori    r4,r4,0x101           # r4 = 0x01010101
        bg.movhi  r6,0x8080
        bg.ori    r6,r6,0x8080          # r6 = 0x80808080
.Lsl_w:
        bn.lwz    r7,0x0(r3)
        bn.nand   r8,r7,r7              # r8 = ~w
        bn.sub    r7,r7,r4              # w - 0x01010101
        bn.and    r7,r7,r8
        bn.and    r7,r7,r6
        bn.bnei   r7,0x0,.Lsl_b         # a zero byte is in this word: find it by bytes
        bt.addi   r3,0x4
        bt.j      .Lsl_w
.Lsl_b:
        bn.lbz    r7,0x0(r3)
        bn.beqi   r7,0x0,.Lsl_d
.Lsl_n:                                 # three instructions per byte after the first
        bt.addi   r3,0x1
        bn.lbz    r7,0x0(r3)
        bn.bnei   r7,0x0,.Lsl_n
.Lsl_d:
        bn.sub    r3,r3,r5
        bt.jr     r9
        .size   strlen, .-strlen

# char *strcpy(char *dst, const char *src)               r3 dst, r4 src
        .globl  strcpy
        .type   strcpy,@function
strcpy:
        bt.mov    r6,r3                 # r6 = running dst
        bn.or     r7,r4,r3
        bn.andi   r7,r7,0x3
        bn.bnei   r7,0x0,.Lsc_b         # not both word aligned: bytes
        bn.movhi  r8,0x101
        bg.ori    r8,r8,0x101           # r8 = 0x01010101
        bg.movhi  r5,0x8080
        bg.ori    r5,r5,0x8080          # r5 = 0x80808080
.Lsc_w:
        bn.lwz    r7,0x0(r4)
        bn.nand   r23,r7,r7             # ~w
        bn.sub    r24,r7,r8             # w - 0x01010101
        bn.and    r23,r23,r24
        bn.and    r23,r23,r5
        bn.bnei   r23,0x0,.Lsc_b        # the terminator is in this word (nothing of it stored yet): finish by bytes
        bn.sw     0x0(r6),r7
        bt.addi   r6,0x4
        bt.addi   r4,0x4
        bt.j      .Lsc_w
.Lsc_b:
        bn.lbz    r7,0x0(r4)
        bn.sb     0x0(r6),r7
        bt.addi   r6,0x1
        bt.addi   r4,0x1
        bn.bnei   r7,0x0,.Lsc_b
        bt.jr     r9
        .size   strcpy, .-strcpy

# int memcmp(const void *a, const void *b, u32 n)         r3 a, r4 b, r5 n; result = first differing byte of a minus that of b
        .globl  memcmp
        .type   memcmp,@function
memcmp:
        bt.mov    r6,r3
        bn.bleui  r5,0x3,.Lmm_b
        bn.or     r7,r6,r4
        bn.andi   r7,r7,0x3
        bn.bnei   r7,0x0,.Lmm_b         # not both word aligned: bytes
.Lmm_w:
        bn.lwz    r7,0x0(r6)
        bn.lwz    r8,0x0(r4)
        bg.bne    r7,r8,.Lmm_b          # the words differ: the byte loop below finds the byte (at most 4 turns)
        bt.addi   r6,0x4
        bt.addi   r4,0x4
        bt.addi   r5,-0x4
        bn.bgtui  r5,0x3,.Lmm_w
.Lmm_b:                                 # bytes: r5 = end of the first buffer, six instructions per byte
        bt.add    r5,r6
        bt.j      .Lmm_chk
.Lmm_l:
        bn.lbz    r7,0x0(r6)
        bn.lbz    r8,0x0(r4)
        bg.bne    r7,r8,.Lmm_d
        bt.addi   r6,0x1
        bt.addi   r4,0x1
.Lmm_chk:
        bg.bne    r5,r6,.Lmm_l
        bt.movi   r3,0x0
        bt.jr     r9
.Lmm_d:
        bn.sub    r3,r7,r8
        bt.jr     r9
        .size   memcmp, .-memcmp

# void *memset(void *dst, int c, u32 n)                  r3 dst, r4 c (low byte used), r5 n; a byte loop (as small as it gets)
        .globl  memset
        .type   memset,@function
memset:
        bt.mov    r7,r3
        bt.add    r5,r3                 # r5 = end
        bt.j      .Lms_chk
.Lms_l:
        bn.sb     0x0(r7),r4
        bt.addi   r7,0x1
.Lms_chk:
        bg.bne    r7,r5,.Lms_l
        bt.jr     r9
        .size   memset, .-memset

# u16 u16_strlen(const u16 *s)                  r3 s; length in halfwords, at most 1000; 0 for a null pointer
        .globl  u16_strlen
        .type   u16_strlen,@function
u16_strlen:
        bn.beqi   r3,0x0,.Lu_ret        # null: r3 is already 0
        bt.mov    r5,r3                 # r5 = s
        bg.addi   r7,r3,0x7d0           # r7 = s + 2000: no more than 1000 halfwords are looked at
.Lu_l:
        bn.lhz    r6,0x0(r3)
        bn.beqi   r6,0x0,.Lu_d
        bt.addi   r3,0x2
        bg.bne    r3,r7,.Lu_l
.Lu_d:
        bn.sub    r3,r3,r5
        bn.srli   r3,r3,0x1
.Lu_ret:
        bt.jr     r9
        .size   u16_strlen, .-u16_strlen
