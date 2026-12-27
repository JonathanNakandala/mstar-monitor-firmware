# A weak definition may be replaced by the linker, so the relocation must name the symbol. It named the section, and the call
# went to this file's definition whatever else was linked. The same holds for a global symbol in a COMDAT group. A branch to
# such a symbol gets its wide form, also in the same section. Other defined symbols stay section + offset.
# RUN: llvm-mc -triple=aeon-unknown-elf -aeon-board=%board -aeon-allow-unconfirmed=T3 -filetype=obj %s -o %t.o
# RUN: llvm-objdump -d -r %t.o | FileCheck %s
# RUN: llvm-readobj -r %t.o | FileCheck --check-prefix=DATA %s

	.text
	.weak f
f:	bt.jr r9
	.globl strong
strong:	bt.jr r9

# CHECK-LABEL: <far>:
far:
# CHECK-NEXT: bg.jal
# CHECK-NEXT: R_AEON_PCREL24 f{{$}}
	bg.jal f
# CHECK-NEXT: bg.j
# CHECK-NEXT: R_AEON_PCREL24 f+0x4{{$}}
	bg.j f+4
# CHECK-NEXT: bn.jal
# CHECK-NEXT: R_AEON_PCREL17 f{{$}}
	bn.jal f
# CHECK-NEXT: bt.j
# CHECK-NEXT: R_AEON_PCREL9 f{{$}}
	bt.j f
# CHECK-NEXT: bn.bf
# CHECK-NEXT: R_AEON_PCREL15 f{{$}}
	bn.bf f
# CHECK-NEXT: bn.beqi
# CHECK-NEXT: R_AEON_PCREL7 f+0x1{{$}}
	bn.beqi r3,1,f
# CHECK-NEXT: bg.beqi
# CHECK-NEXT: R_AEON_PCREL12 f+0x2{{$}}
	bg.beqi r3,1,f

# The assembler picks the size.
# CHECK-LABEL: <relaxed>:
relaxed:
# CHECK-NEXT: bg.jal
# CHECK-NEXT: R_AEON_PCREL24 f{{$}}
	l.jal f
# CHECK-NEXT: bg.j
# CHECK-NEXT: R_AEON_PCREL24 f{{$}}
	l.j f
# CHECK-NEXT: bg.bf
# CHECK-NEXT: R_AEON_PCREL22 f{{$}}
	l.bf f
# CHECK-NEXT: bn.jal
# CHECK-NEXT: R_AEON_PCREL17 .text+0x2{{$}}
	l.jal strong
# Made weak after its use.
# CHECK-NEXT: bg.jal
# CHECK-NEXT: R_AEON_PCREL24 late{{$}}
	l.jal late
# An alias counts by its own binding.
# CHECK-NEXT: bg.jal
# CHECK-NEXT: R_AEON_PCREL24 weakalias{{$}}
	l.jal weakalias
# CHECK-NEXT: bn.jal
# CHECK-NEXT: R_AEON_PCREL17 .text{{$}}
	l.jal strongalias
# CHECK-NEXT: bg.jal
# CHECK-NEXT: R_AEON_PCREL24 nowhere{{$}}
	l.jal nowhere
# CHECK-NEXT: bg.jal
# CHECK-NEXT: R_AEON_PCREL24 grouped{{$}}
	l.jal grouped

# CHECK-LABEL: <data>:
data:
# CHECK-NEXT: bg.movhi
# CHECK-NEXT: R_AEON_UHI16_MOVHI w{{$}}
	bg.movhi r4,_hi(w)
# CHECK-NEXT: bg.addi
# CHECK-NEXT: R_AEON_LO16 w{{$}}
	bg.addi r4,r4,lo(w)
# CHECK-NEXT: bg.movhi
# CHECK-NEXT: R_AEON_HI16_MOVHI w+0x8{{$}}
	bg.movhi r4,hi(w+8)
# CHECK-NEXT: bg.lwz
# CHECK-NEXT: R_AEON_OFF14S2 w+0x8{{$}}
	bg.lwz r4,lo(w+8)(r4)
# CHECK-NEXT: bg.lhz
# CHECK-NEXT: R_AEON_OFF15S1 w{{$}}
	bg.lhz r4,lo(w)(r4)
late:	bt.jr r9

	.weak late
	.weak nowhere
	.weak weakalias
	.set weakalias, strong
	.globl strongalias
	.set strongalias, f

	.section .text.grouped,"axG",@progbits,grouped,comdat
	.globl grouped
grouped: bt.jr r9

	.data
	.p2align 2
	.weak w
w:	.long 1,2,3
	.long w, w+4, f, weakalias, strong
# DATA:      .rela.data {
# DATA-NEXT: R_AEON_DATA32 w 0x0
# DATA-NEXT: R_AEON_DATA32 w 0x4
# DATA-NEXT: R_AEON_DATA32 f 0x0
# DATA-NEXT: R_AEON_DATA32 weakalias 0x0
# DATA-NEXT: R_AEON_DATA32 .text 0x2
# DATA-NEXT: }
