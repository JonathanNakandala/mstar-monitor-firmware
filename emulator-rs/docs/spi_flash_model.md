# The flash chip model

Normally the emulated flash is read only. Tests of loaders and flash writers can attach a model of the Dell UP2718Q's flash
chip (MX25L12835F) that accepts writes. There is no command-line option for it; it is used from Rust:

```rust
let flash = machine.attach_spi_nor()?;                                 // remove with remove_caller_ports()
let calls = machine.call_logging_flash(&flash, entry, &args, limit)?;  // erases and writes with their callers
flash.log();                                                           // every erase, program and status write
```

* **Chip** (`crates/emu-devices/src/spi_nor.rs`): write enable, page program, erases of 4, 32 and 64 KB and of the whole chip,
  the status register, block protection and the write-protect pin. Every operation finishes at once.
* **Registers** (`crates/emu-machine/src/spi_nor/port.rs`): the chip's command engine and the DMA start of a page program, as the
  firmware's own driver uses them.
* **Power loss**: `cut_power_after` stops the machine part-way through a write. The machine can then be started again from what
  was in the flash at that moment.
* **Safety**: writes change only the copy in memory, never your file. The spans the board profile withholds are blank in
  that copy and refuse erase and write.

Not modelled: a second chip, the four-wire modes, how long operations take, deep power-down and the chip's security registers.
The write log is not part of a snapshot, and restoring a snapshot does not undo writes to the flash.
Only the Dell UP2718Q's driver was run against it.
