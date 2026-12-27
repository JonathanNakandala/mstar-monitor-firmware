# How the emulator is built

The emulator is a Rust workspace of small crates. It runs the original firmware instruction by instruction and answers its register
reads from tables and small device models.

```text
image + board profile
        |
   emu-machine        starts the firmware, delivers time and events, takes snapshots
    |      |     \
emu-aeon-exec  emu-devices  emu-i8051
 (main CPU)    (hardware)   (standby CPU)
    |      |
emu-aeon-decode  emu-bus     instructions; memory and register tables
```

| Crates | What they do |
|---|---|
| `emu-core` | Shared types, errors, and the guarded reader for dumps |
| `emu-aeon-decode`, `emu-aeon-exec` | The AEON R2 processor |
| `emu-i8051` | The 8051 standby processor |
| `emu-bus`, `emu-devices` | Memory, register tables, device models |
| `emu-machine` | A whole monitor, board profiles, the checkers |
| `emu-source` | Video sources and made-up EDIDs |
| `emu-osd`, `emu-keys`, `emu-window` | Menu pictures, key scripts, the window's logic |
| `emu-session`, `emu-cli`, `emu-ffi` | `emu serve`, the `emu` command, a C interface |
| `emu-discover`, `emu-osd-discover`, `guess-probe`, `hw-census` | Finding out about unknown firmware |
| `emu-fuzz`, `emu-smt` | Random testing, and proofs about single instructions |
| `mstar-*`, `fw-image`, `fw-layout`, `edid-modes`, `ddc-validate`, `boot-logo` | File formats and checks, also used by `mstarfw` through `mstar-py/` |
| `aeon-*`, `binlint`, `patchcore`, `calplan` | Checks for compiled code, patches and calibration |
| `fald-core`, `fald-sim`, `vpanel`, `emu-od` | Backlight zones, a virtual panel, overdrive |

The live window, `emu-window-winit/`, is a workspace of its own because of its many dependencies.

## Rules

* **Nothing reaches a device.** No crate opens USB, a serial port or the network.
* **Unknown means stop.** A register without a table row ends the run. Assumed answers are marked and can be
  [listed](docs/trust_report.md).
* **Protected data stays closed.** Dumps are read through `emu_core::dump`, which blanks the ranges that hold keys and the security
  processor's program. A test checks that no other code opens files directly.
* **Runs repeat exactly.** Time is counted in instructions, never taken from the computer's clock.
* **Facts about a board are data**, in `data/boards/`, not code. There is no fallback to another board.
* **Errors are values.** Library code does not panic. `unsafe` is allowed only in `emu-ffi`.
* **Shared code lives here.** The Python tool uses these crates, so an image is parsed and checked by the same code everywhere.

## Evidence

Comments use three tags: [C] confirmed by code or a run, [I] inferred, [U] unknown.

Many comments mention "the reference emulator" or "Python". An earlier emulator in Python came first. This one was checked
against it step by step, and recorded results from that time are still in some tests. The Python program is not part of this
repository.

## Tests

```sh
cd emulator-rs
cargo nextest run --cargo-profile ci --locked
```

These need no firmware. Tests that do are marked `ignored`; `--run-ignored all` runs them too. They look for images in
`firmware-library/` and skip those that are missing.
