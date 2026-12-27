# Which instructions are used

The [main processor](processors.md#the-main-processor-aeon-r2) belongs to a family with many instructions. Not all are known to be
used by any monitor, and the [emulator](../tools/emulator.md) and the [compiler](../tools/compiler.md) handle only some of them.

**In short:** 508 forms are known. Of these, 108 occur in the 20 application programs counted; the Dell UP2718Q's program uses 106 of
them, and 104 were executed when that program ran in the emulator.

## By group

<!-- begin generated: instruction-groups -->

| Group | Known | In 20 application programs | In the Dell's program | Run by the Dell's program in the emulator | The emulator can run | Kept out of the compiler |
| --- | --- | --- | --- | --- | --- | --- |
| Core | 213 | 108 | 106 | 104 | 131 | 18 |
| Vector | 69 | 0 | 0 | 0 | 0 | 0 |
| Multiply and accumulate | 154 | 0 | 0 | 0 | 0 | 0 |
| Signal processing | 36 | 0 | 0 | 0 | 0 | 0 |
| Floating point | 26 | 0 | 0 | 0 | 0 | 26 |
| Quad-word load | 10 | 0 | 0 | 0 | 0 | 0 |
| **All** | **508** | **108** | **106** | **104** | **131** | **44** |

<!-- end generated: instruction-groups -->

| Column | Meaning |
|---|---|
| Known | The name and the bit pattern are known. All of them can be assembled and read back |
| In 20 application programs | Found inside the functions recovered from the programs of seven monitors, several versions for some |
| Run by the Dell's program | Executed at least once while the monitor's own program ran in the emulator |
| The emulator can run | It has a meaning for the instruction. That is not proof that the meaning is right: [what was compared](../how/emulator-trust.md#the-processor) |
| Kept out of the compiler | It must not produce them, because this chip may not have them or their meaning is in doubt |

* **All others can be read, not run.** The emulator shows their names in a listing. If a program reaches one, the run stops there
  with `unknown instruction` and the address. It never guesses or skips.
* **Nine more run with a switch on** (`bn.fl1`, `bt.push`, `bt.pop`, `bn.msw`, `bn.mlwz` and four `bg.divl` forms). Their meaning
  comes from the vendor's simulator. The switch is off, as no firmware here needs them.
* **Whether the chip has the unused groups is not known.** Nobody has tried them on a monitor.
* **On a real chip** no list was kept. The custom menu runs on one Dell, so the instructions it uses work there, but which ones
  those are was not recorded.

What each instruction does: [Instruction reference](instruction-reference.md).

Where the names and patterns come from: [Reading the firmware](../how/reading.md#where-the-instruction-table-comes-from).

## The ones firmware uses

Counted in the functions that were recovered, so rare ones may be missing. An instruction that appears once may be data that was
mistaken for code.

<!-- begin generated: instructions-used -->

| Instruction | Times in the Dell's program | Programs that have it |
| --- | --- | --- |
| `bg.jal` | 24,227 | 20 of 20 |
| `bt.movi` | 23,038 | 20 of 20 |
| `bn.lwz` | 20,099 | 20 of 20 |
| `bt.mov` | 17,336 | 20 of 20 |
| `bn.sw` | 14,592 | 20 of 20 |
| `bg.movhi` | 14,151 | 20 of 20 |
| `bn.ori` | 13,521 | 20 of 20 |
| `bg.ori` | 11,988 | 20 of 20 |
| `bg.lbz` | 8,967 | 20 of 20 |
| `bt.add` | 8,678 | 20 of 20 |
| `bg.addi` | 7,918 | 20 of 20 |
| `bt.addi` | 6,663 | 20 of 20 |
| `bn.lbz` | 6,243 | 20 of 20 |
| `bn.sb` | 6,147 | 20 of 20 |
| `bn.addi` | 6,091 | 20 of 20 |
| `bg.lwz` | 5,948 | 20 of 20 |
| `bt.j` | 5,429 | 20 of 20 |
| `bn.mul` | 4,716 | 20 of 20 |
| `bg.beqi` | 4,536 | 20 of 20 |
| `bn.j` | 4,338 | 20 of 20 |
| `bn.add` | 4,245 | 20 of 20 |
| `bt.jr` | 4,200 | 20 of 20 |
| `bn.beqi` | 4,143 | 20 of 20 |
| `bn.slli` | 4,016 | 20 of 20 |
| `bn.sh` | 3,875 | 20 of 20 |
| `bn.lhz` | 3,776 | 20 of 20 |
| `bn.andi` | 3,454 | 20 of 20 |
| `bg.sb` | 3,225 | 20 of 20 |
| `bn.bf` | 3,168 | 20 of 20 |
| `bg.bnei` | 2,728 | 20 of 20 |
| `bn.exthz` | 2,428 | 20 of 20 |
| `bn.srli` | 2,290 | 20 of 20 |
| `bn.extbz` | 2,243 | 20 of 20 |
| `bn.sub` | 2,128 | 20 of 20 |
| `bn.bnei` | 2,078 | 20 of 20 |
| `bn.and` | 1,859 | 20 of 20 |
| `bg.sw` | 1,819 | 20 of 20 |
| `bn.or` | 1,808 | 20 of 20 |
| `bt.movhi` | 1,727 | 20 of 20 |
| `bn.bnf` | 1,659 | 20 of 20 |
| `bg.j` | 1,554 | 20 of 20 |
| `bn.sfnei` | 1,354 | 20 of 20 |
| `bn.movhi` | 1,331 | 20 of 20 |
| `bn.sfeqi` | 1,095 | 20 of 20 |
| `bn.cmov` | 1,093 | 20 of 20 |
| `bg.lhz` | 934 | 20 of 20 |
| `bg.sfeqi` | 859 | 20 of 20 |
| `bg.sfnei` | 827 | 20 of 20 |
| `bg.sh` | 760 | 20 of 20 |
| `bg.beq` | 590 | 20 of 20 |
| `bg.bne` | 569 | 20 of 20 |
| `bg.bleu` | 562 | 20 of 20 |
| `bn.sll` | 551 | 20 of 20 |
| `bn.srai` | 520 | 20 of 20 |
| `bn.divu` | 483 | 20 of 20 |
| `bg.bgtu` | 474 | 20 of 20 |
| `bg.sfgtui` | 389 | 20 of 20 |
| `bg.bgtui` | 378 | 20 of 20 |
| `bg.bleui` | 344 | 20 of 20 |
| `bn.lhs` | 340 | 20 of 20 |
| `bn.bleui` | 299 | 20 of 20 |
| `bn.cmovri` | 299 | 20 of 20 |
| `bn.sfgtui` | 289 | 20 of 20 |
| `bn.sfleui` | 287 | 20 of 20 |
| `bn.exths` | 280 | 20 of 20 |
| `bg.sfleui` | 278 | 20 of 20 |
| `bn.div` | 251 | 20 of 20 |
| `bn.xor` | 236 | 20 of 20 |
| `bn.blesi` | 224 | 20 of 20 |
| `bg.blesi` | 193 | 20 of 20 |
| `bn.extbs` | 187 | 20 of 20 |
| `bn.sfgtu` | 173 | 20 of 20 |
| `bn.ff1` | 167 | 20 of 20 |
| `bn.sfleu` | 161 | 20 of 20 |
| `bn.sflesi` | 159 | 20 of 20 |
| `bg.bles` | 139 | 20 of 20 |
| `bg.bgts` | 137 | 20 of 20 |
| `bn.bgtui` | 137 | 20 of 20 |
| `bn.srl` | 129 | 20 of 20 |
| `bn.sfne` | 127 | 20 of 20 |
| `bn.sfeq` | 126 | 20 of 20 |
| `bn.lbs` | 123 | 20 of 20 |
| `bn.addc` | 120 | 20 of 20 |
| `bn.sra` | 119 | 20 of 20 |
| `bt.jalr` | 100 | 20 of 20 |
| `bn.nand` | 90 | 20 of 20 |
| `bn.sfgtsi` | 90 | 20 of 20 |
| `bn.cmovii` | 75 | 20 of 20 |
| `bn.bgtsi` | 47 | 20 of 20 |
| `bn.subb` | 46 | 20 of 20 |
| `bg.bgtsi` | 41 | 20 of 20 |
| `bn.sfles` | 41 | 20 of 20 |
| `bn.cmovir` | 25 | 20 of 20 |
| `bn.sfgts` | 24 | 20 of 20 |
| `bg.sfgtsi` | 23 | 20 of 20 |
| `bg.sflesi` | 23 | 20 of 20 |
| `bg.lhs` | 19 | 20 of 20 |
| `bg.mtspr` | 15 | 20 of 20 |
| `bg.mfspr` | 11 | 20 of 20 |
| `bg.lbs` | 10 | 20 of 20 |
| `bg.addic` | 5 | 20 of 20 |
| `bg.syncwritebuffer` | 5 | 20 of 20 |
| `bg.flush_line` | 4 | 20 of 20 |
| `bg.invalidate_line` | 4 | 20 of 20 |
| `bn.jal` | 4 | 20 of 20 |
| `bt.nop` | 2 | 20 of 20 |
| `bn.nop` | 0 | 3 of 20 |
| `bn.rori` | 0 | 1 of 20 |

<!-- end generated: instructions-used -->

## Counting again

```sh
poetry run python scripts/gen_support_tables.py --check
```

The counts come from three files in the repository: `compiler/isa/isa_facts.json` (names and patterns),
`compiler/isa/stock_census.tsv` (how often each program has them) and `emulator-rs/data/isa/aeon_r2_confidence.json` (how sure each one
is). "The emulator can run" was measured by running each instruction once; `--help` says how to repeat it.
