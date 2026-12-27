# Data about processors, chips and boards

What the compiler, assembler and linker need to know about a monitor is data, in three layers. A new monitor with a known chip needs one new
file and no change of code.

| Layer | Folder | Holds |
|---|---|---|
| Core | `cores/` | The processor: lengths of instructions, byte order, registers, optional groups of instructions, how functions call each other |
| Chip | `socs/` | Which core, and which optional parts it has: `present`, `absent` or `unknown` |
| Board | `boards/` | Memory map, where new code goes, calling convention, which instructions are known. Points to `emulator-rs/data/boards/ID.json` and repeats nothing from it |

`schema/aeon_target.schema.json` describes all three. More about the idea: [Board files](../../docs/tools/boards.md).

```sh
poetry run python compiler/targets/targets_cli.py --list
poetry run python compiler/targets/targets_cli.py --validate-all
poetry run python compiler/targets/targets_cli.py --target aeon-r2 --board ktc-m27p20p
```

**Unknown is a value.** `null` or `{"status": "unknown"}` is loaded as `UNKNOWN`. It never turns into a default: a tool that needs the value
stops. "No evidence" is `unknown`, not `absent`.

## Which instructions a board may use

Each instruction has a tier, from how it was confirmed (`emulator-rs/data/isa/aeon_r2_confidence.json`):

| Tier | The instruction |
|---|---|
| T0 | was run by this board's own firmware in the emulator |
| T1 | is in this board's firmware, but was not run |
| T2 | is accepted by the vendor's assembler, and the vendor's simulator and this emulator agree on what it does |
| T3 | is known from the opcode table only |
| T4 | has a name but no known encoding. Never accepted |

A **banned** instruction is one whose behaviour is in doubt, whatever its tier.

The compiler uses T0 only. Tiers are worked out per board, and so far only the Dell UP2718Q has its own. The firmware of the KTC, GP27U,
Dough, HP, LG 28MQ780 and Samsung G5 was searched too, and the instructions that occur in **all** of these images (the *common* ones) may be used on those
boards. The generic board asks for them with `"instructions": "common"`. None of them becomes T0 through this.

`confidence.evidence` in a board file:

| Value | Meaning |
|---|---|
| `own` | The tiers come from this board's firmware |
| `inherited` | Borrowed from another board, at most T1. The tools print a warning |
| `none` | Nothing is known |

`confidence/gen_tiers.py --check` tests that the lists follow from the counts and `confidence_overrides.toml`.

## Calling conventions

Defined in the core file, chosen by `abi` in the board file.

| Id | Where it was seen |
|---|---|
| `aeon-r2-stock` | Dell UP2718Q: arguments in r3 to r8, result in r3 (64 bits: r4 high, r3 low), return address r9, stack pointer r1 aligned to 4. r9 to r22 are kept, r2 is never used |
| `aeon-r2-align8` | What a newer version of the vendor's compiler does: the same registers, but frames aligned to 8 and no `_` before names. No board here uses it, and the compiler does not support it |

A board without a known convention (`"abi": null`) can be described, but not compiled for. For `lg-27gl850` and `dell-s718ql` the convention rests on
other owners' assembly that ran on a real one. It shows only part of it: `notes` in their files says which.

## Linking

`memory_map.regions` lists the areas of memory, and `link.load_region` names the one for new code.
`examples/dell-up2718q.link_input.json` is what `targets_cli.py --link-input` prints for that board.

A board whose link template is `freestanding-elf/1` is for programs without firmware. It has three generated files in
`generated/ID/`: `link.ld`, `board.h` and `flags` (use it as `clang @flags`). `targets_cli.py --generate` writes them.
[aeon-cc](../cc/README.md) uses them.

Two keys only matter there: `compile_as` names the board whose tiers the compiler takes, and `"soft_float": "ieee"` links a correctly rounded
conversion from `unsigned int` to `float`.

## Adding something

| New | Do |
|---|---|
| Board with a known chip | The emulator's board file first ([Adding a monitor](../../docs/tools/add-monitor.md)), then `boards/ID.json` here. Then `llvm_build.py build`, because the compiler has the list of boards built in |
| Chip with a known core | `socs/ID.json`. Every optional part starts as `unknown` |
| Core | A project: a decoder, tier data and a back end |

Tests: `poetry run pytest compiler/targets`
