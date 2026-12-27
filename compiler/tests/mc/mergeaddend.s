# `symbol + addend` in a mergeable section keeps the symbol in the relocation: as section + offset the linker would take
# the piece the offset falls in (here past the end of the section) and resolve it to other data or to nothing.
# A symbol with no addend is still section + offset.
# RUN: llvm-mc -triple=aeon-unknown-elf -aeon-board=%board -filetype=obj %s -o %t.o
# RUN: llvm-objdump -r %t.o | FileCheck %s

	.text
	bg.movhi r4,_hi(.Ltable+12)
	bg.addi r4,r4,lo(.Ltable+12)
	bg.movhi r5,_hi(.Lsecond)
	bg.addi r5,r5,lo(.Lsecond)
# CHECK: R_AEON_{{UHI16_MOVHI|149}} .Ltable+0xc
# CHECK-NEXT: R_AEON_{{LO16|4}} .Ltable+0xc
# CHECK-NEXT: R_AEON_{{UHI16_MOVHI|149}} .rodata.str4.4+0x4
# CHECK-NEXT: R_AEON_{{LO16|4}} .rodata.str4.4+0x4

	.section .rodata.str4.4,"aMS",@progbits,4
	.p2align 2
.Ltable:
	.long 0
.Lsecond:
	.long 2, 0
