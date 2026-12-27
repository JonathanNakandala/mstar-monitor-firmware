# gdb_server

Lets a debugger stop, step and look into a firmware that runs in the emulator. How to use it:
[docs/tools/debugger.md](../../docs/tools/debugger.md).

| File | What is in it |
|---|---|
| `library.py` | The calls into the emulator's C library |
| `target.py` | Registers, memory, breakpoints, watchpoints, step and run |
| `framing.py`, `server.py` | The gdb remote protocol |

Tests: `poetry run pytest emulator-rs/gdb_server`. They need no firmware. Those in `test_machine.py` run a made-up program and skip if
the emulator's library is not built.
