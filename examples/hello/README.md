# Hello world

A C program for the generic AEON R2 board. It needs the [compiler](../../docs/setup.md#the-aeon-compiler) and the
[emulator](../../docs/setup.md#required), and no firmware file.

```sh
mkdir -p out
compiler/cc/aeon-cc -Os examples/hello/hello.c -o out/hello.elf
emulator-rs/target/release/emu run out/hello.elf
```

```text
emu: board aeon-r2-generic (exists only in the emulator, not a monitor)
Hello from AEON, 42
```

The first line goes to stderr. The exit status of `emu run` is what `main` returned, here 0.

With explanations and things to try: [Hello world](../../docs/examples/hello.md).
[What the board and the library have](../../compiler/cc/README.md). The program runs in the emulator only: it prints through a port that no
monitor has. Never write it to a monitor.
