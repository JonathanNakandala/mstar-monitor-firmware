# Developer mode

> **Built, and tried only on a computer and in the emulator. The interpreter has never run on a monitor.** As is, at your own risk:
> [read this first](../../docs/safety.md). What it is for, what was tried and the risks: [Developer mode](../../docs/dell-up2718q/developer-mode.md).

You write a small C function. The computer compiles it for a RISC-V processor, which the monitor does not have, and sends it over
DDC/CI. The menu on the monitor interprets it, one instruction at a time. Nothing is written to flash or to the settings memory, and
no code for the monitor's own processor is ever received.

| File | Content |
|---|---|
| `devload.h` | The limits, the states and the messages |
| `arm.c`, `frame.c` | The button, the time limits and the checks of a message. **The live build of the menu uses these two as well** |
| `proto.c` | The messages of developer mode |
| `vm.c` | The interpreter (RV32IM) |
| `dev_glue.c`, `dev_screen.c`, `dev.h` | Its place in the custom menu, and the screen |
| `guest.h` | What your function may use |
| `devload_ctl.py` | The computer's side |
| `examples/` | Two functions |

## Build

    poetry run python firmware/menu/build_custom.py --developer

This is a menu of its own (`menu_dev.bin`). The plain menu has none of this code. The live build, which is the installed C4, has the
button and the message checks, but no interpreter. The flash tool's no-programmer route refuses the developer build: it is not on
the list of reviewed ones.

## Arm it

1. Custom > **Custom features: On**.
2. Custom > **Developer mode**, and stay on the first row.
3. **Hold SELECT for 3 seconds.** The title becomes **DEVELOPER MODE**.

No message can arm it. It ends when you hold SELECT there again, at power off or standby, 30 minutes after the last message, after 8
hours, after the third faulty function, and with Custom features Off or Back to stock. It does not arm in safe mode.

## Write and send

    poetry run python firmware/devload/devload_ctl.py build firmware/devload/examples/signal_values.c
    poetry run python firmware/devload/devload_ctl.py send firmware/devload/examples/signal_values.c --hook value

The second is a dry run. **Only `--execute` opens the USB connection and talks to a monitor.** It then asks which monitor that is, and
goes on only if it is a UP2718Q with the known firmware, and only if developer mode answers. `status`, `log` and `stop` work the same way.

You need a `clang` that can build for `riscv32`, and `ld.lld`, for example from Homebrew's `llvm` and `lld`.

A function is one `PATCH(a0, a1)` that returns a number: at most 2,048 bytes, 512 bytes of stack, no global variables that change.

| Hook | Called | `a0`, `a1` | The result is | Instructions allowed |
|---|---|---|---|---|
| `value` | Every 500 ms | Time, last result | Shown on the Value row and in `status` | 20,000 |
| `tick` | At most every 10 ms | Time, number of runs | Not used; write to the log | 2,000 |
| `curve` | 33 times for each HDR table | 0 to 32, stock's entry | A gain in thousandths, at most 1000 | 2,000 each |

It can call `host_tick()` for the time, `host_log(v)`, and `host_peek(index, &ok)` for one of 13 values that the menu reads anyway,
such as the HDR state or the source's peak. It gives an index, never an address.

`curve` changes the picture. It acts only in HDR and only while the Developer screen is open; Back takes it off. It can only make
entries lower, and one fault leaves the whole table as it was.

A function that does something wrong (a wrong address or instruction, too many instructions) is removed, and `status` says why.

## Do not mix it up with the live build

Both use the message code `B5`. `devload_ctl.py send` is refused by the live build at its first message, and nothing changes there. But
`devload_ctl.py stop --execute` means "drop the data that was sent" to the live build too.

## Test

    poetry run pytest firmware/devload

This builds the receiver and the interpreter for your computer and sends it damaged messages, wrong and random functions, and lost
replies. Nothing is opened. The tests of the menu builds need the AEON compiler and your own dump, and are skipped without them.

The whole menu with developer mode, in the emulator (build `menu.bin`, `menu_dev.bin` and the images of
[Building the menu](../../docs/dell-up2718q/build-the-menu.md) first), in `emulator-rs/`:

    MENU_IMAGES=FOLDER cargo test --release --locked -p emu-cli \
      --test custom_menu_devload --test custom_menu_devload_sleep -- --include-ignored

`examples/*.rv32.txt` are the compiled examples that these tests send.
