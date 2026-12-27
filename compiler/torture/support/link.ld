ENTRY(_start)
SECTIONS {
  . = 0x534000;
  .text : { *(.text .text.*) }
  .rodata : { *(.rodata .rodata.*) }
  .data : { *(.data .data.*) }
  .bss : { *(.bss .bss.* COMMON) }
  /DISCARD/ : { *(.note.GNU-stack) *(.comment) }
  ASSERT(. <= 0x04000000, "the program does not fit below the stack")
}
