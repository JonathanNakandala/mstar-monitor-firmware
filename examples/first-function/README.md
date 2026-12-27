# Compile a function

`average.c` returns the average of a list of numbers. This compiles it for **AEON R2**, the monitor's main processor, and shows
the machine code. It needs the [compiler](../../docs/setup.md#the-aeon-compiler) and no firmware.

```sh
B=${AEON_LLVM_BIN:-toolchain-work/llvm-build/bin}
mkdir -p out
$B/clang --target=aeon-unknown-elf -maeon-board=dell-up2718q -Os -Wall -c examples/first-function/average.c -o out/average.o
$B/llvm-objdump -d out/average.o
```

You should see 12 instructions, ending in `bt.jr r9`, which returns to the caller. The [tutorial](../../docs/examples/first-function.md)
explains them line by line and goes on from here to a function inside the firmware.
