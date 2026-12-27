# Debugger

`emulator-rs/gdb_server` connects a debugger to a firmware that runs in the [emulator](emulator.md). You can stop it at an address, go on one
instruction at a time, stop when a memory address is used, and look at or change registers and memory. Nothing is sent to a real monitor, and
the file is not changed.

For one quick question the emulator's own `watch`, `trace` and `call` [commands](emulator.md#what-you-can-do) need no debugger.

## Start it

Build the emulator's library once, then start the server from the repository root:

```sh
(cd emulator-rs && cargo build --release --locked -p emu-ffi)
PYTHONPATH=emulator-rs poetry run python -m gdb_server up2718q.dat
```

```text
board dell-up2718q-update, stopped at 0x100 after 0 instructions
waiting for a debugger on 127.0.0.1:1234
```

Only programs on your own computer can connect. `--port` picks another port. `--run-to ADDRESS` first runs to an address, `--trace` shows the
packets.

## Connect

LLDB comes with Xcode's command line tools. This session starts at the first instruction after a reset, stops at the first write to
`0xB0000008`, then runs to the top of the Dell's main loop:

```text
$ lldb
(lldb) gdb-remote 1234
(lldb) thread step-inst
* thread #1, stop reason = instruction step into
       frame #0: 0x00000103
(lldb) register read pc r3
      pc = 0x00000103
      r3 = 0x00000001
(lldb) watchpoint set expression -w write -s 4 -- 0xB0000008
(lldb) c
* thread #1, stop reason = watchpoint 1
       frame #0: 0x0000015a
(lldb) watchpoint delete 1
(lldb) breakpoint set -a 0x264bc1
(lldb) c
* thread #1, stop reason = breakpoint 1.1
       frame #0: 0x00264bc1
(lldb) register read pc sp r9
      pc = 0x00264bc1
      r1 = 0x005524e4
      r9 = 0x00264ba2
(lldb) process plugin packet monitor count
274176393
(lldb) process detach
```

Some lines are left out. The last run took about 6 seconds. Ctrl-C stops a run. `r1` is the stack and `r9` the return address
([the processor](../chip/processors.md)). What an instruction does: [Instruction reference](../chip/instruction-reference.md). The addresses are those of Dell's update file M2T102. For another firmware, see
[Finding code](finding-code.md).

`monitor count` gives the instructions run so far, `monitor special` the special registers, `monitor places` the places to stop.

## What works

| Works | Does not |
|---|---|
| LLDB 2103 on a Mac: registers, memory, breakpoints, watchpoints, single steps | **Instructions as text.** LLDB does not know this processor. The server gives the name of another one (Hexagon) so that LLDB shows the registers; do not use LLDB commands that depend on the processor, such as `disassemble`, `finish`, `next` or calling a function |
| A stop at an access the emulator refuses, at the exact instruction | Reading or writing the chip's hardware registers (`0xA0000000` up, 16 MiB): on the real chip a read can change something |
| Firmware of the Dell UP2718Q, and of the KTC M27P20P and Cooler Master GP27U (steps and running tried there) | A breakpoint where the emulator replaces a firmware routine, such as the program's first instruction. The server answers with an error, and LLDB with "failed to set breakpoint site" |
| Any other firmware the emulator [starts](emulator-coverage.md#which-monitors) (expected, not tried) | The small standby processor |

It speaks the protocol of **gdb** too, but gdb was not tried. A gdb that does not know this processor may not accept the registers.
