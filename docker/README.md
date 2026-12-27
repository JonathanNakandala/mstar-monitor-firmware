# Linux container

For building and testing on Linux without installing the tools yourself.

> **Run once**, on an Apple silicon Mac with Colima, so on 64-bit ARM Linux: the image builds, and `setup` and `check.sh` for `python` and `emulator` pass, without a
> firmware file. `check.sh compiler` was never run, and nothing was tried on an x86 computer. Keep the repository outside `/tmp`: one emulator test fails there.

You need Docker with Compose. Run everything from the top of the repository. If your user id is not 1000, set it first:

```sh
export DEV_UID=$(id -u) DEV_GID=$(id -g)
```

```sh
docker compose build dev
docker compose run --rm setup                     # downloads; the only step after the build that uses the network
docker compose run --rm dev docker/check.sh       # builds and tests
docker compose run --rm dev bash                  # or work in it yourself
```

| Part | `check.sh` | What it does |
|---|---|---|
| `mstarfw/`, `mstar-py/`, `tests/` | `python` | Loads the Rust module that `setup` built, runs ruff and the Python tests |
| `emulator-rs/` | `emulator` | Builds `emu`, runs the Rust tests |
| `compiler/` | `compiler`, only when named | Builds LLVM and runs the compiler's tests |

Tests that need a firmware file are skipped when you have none. A file in `firmware-library/` is seen inside the container too.

## The compiler

It needs LLVM's source, about 3 GiB, and another 2 GiB for the result. Download it with the service that has a network:

```sh
docker compose run --rm setup git clone --depth 1 --branch llvmorg-23.1.7 https://github.com/llvm/llvm-project toolchain-work/llvm-project
docker compose run --rm dev docker/check.sh compiler
```

The result goes to `toolchain-work/` in the repository. If you have built the compiler there on a Mac, use a second copy of the repository for the container: one
folder cannot hold both.

## Versions

| Tool | Version |
|---|---|
| Python | 3.15 |
| Rust | 1.98.1 |
| Poetry | 2.5.1 |
| CMake, Ninja, GCC | Those of Debian 13. The project uses CMake 4.5.2 and Ninja 1.13.2 on the Mac |

Downloads and builds are kept in the volume `home`. `docker compose down --volumes` deletes it.

## Not in the container

* Anything that reaches a monitor: no USB device is passed in.
* Ghidra, SDCC, the emulator's graphical window, and the colour measurement tools.
